"""Discover local providers by registry identity, never by translated names."""

import asyncio
import logging

from homeassistant.helpers import entity_registry as er

from .electricity import GRID_KEYS, METER_KEYS
from .ledger import gas_records
from .towngas import project_towngas

POWER = "state_grid"
GAS = "hangzhou_ranqi"
TOWNGAS = "hztowngas"
GAS_HISTORY_UPDATED = GAS + "_history_updated"
_LOGGER = logging.getLogger(__name__)
REFRESH_TIMEOUT = 60


async def _refresh_grid(hass):
    """Refresh both meters in one state_grid transaction."""
    client = hass.data.get(POWER)
    coordinator = getattr(client, "coordinator", None)
    if coordinator is None:
        return "unavailable"
    # state_grid 0.9.16's ordinary coordinator tick can use a 12-hour
    # cache. Serialize the explicit refresh with that tick and push updates.
    lock = getattr(getattr(coordinator, "_debounced_refresh", None), "async_lock", None)
    if not (
        getattr(client, "web_channel", False)
        and callable(lock)
        and callable(getattr(client, "refresh_data", None))
        and callable(getattr(client, "get_door_account", None))
        and callable(getattr(coordinator, "async_set_updated_data", None))
    ):
        return "cached"
    async with lock():
        if hass.data.get(POWER) is not client or client.coordinator is not coordinator:
            return "unavailable"
        result = await client.refresh_data(force_refresh=True)
        if result == 0 or not getattr(client, "fetch_ok", 0):
            return "failed"
        coordinator.async_set_updated_data(client.get_door_account())
        return "checked"


async def _refresh_gas(hass, entry_id):
    """Use the selected account's regular query, without forcing a full backfill."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry and entry.domain == TOWNGAS:
        # Read the local history entities. The provider schedules its own cloud refresh.
        return "local"
    coordinator = hass.data.get(GAS, {}).get(entry_id)
    # The independent browser pushes its own readings. Querying the offline
    # direct endpoint cannot make the browser sync, and may prompt for login.
    if (
        getattr(coordinator, "browser_received", None)
        and getattr(coordinator, "browser_latest", None)
        and not getattr(coordinator, "direct_online", False)
    ):
        return "cached"  # Upgraded to "browser" only after reading valid history.
    if not callable(getattr(coordinator, "async_refresh", None)):
        return "unavailable"
    await coordinator.async_refresh()
    return "checked" if coordinator.last_update_success else "failed"


async def _refresh_sensors(hass, entities):
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": sorted(entities)}, blocking=True
    )
    return "entity"


async def _query(provider, *args):
    try:
        async with asyncio.timeout(REFRESH_TIMEOUT):
            return await provider(*args)
    except TimeoutError:
        return "timeout"
    except Exception as err:  # noqa: BLE001 - provider errors can contain account data
        _LOGGER.debug("Refresh failed for %s (%s)", provider.__name__, type(err).__name__)
        return "failed"


async def refresh_sources(hass, data, gas_id, meters, selected):
    """Only query sources selected on the server, never client-supplied identifiers."""
    status = {kind: "manual" for kind in (*GRID_KEYS, "gas", "water")}
    if data.get("accounts", {}).get("water"):
        status["water"] = "registered"
    jobs = {}
    grid = []
    for kind, meter in selected.items():
        if meter and meter in meters:
            grid.append(kind)
        elif meter:
            status[kind] = "unavailable"
    if grid:
        jobs[tuple(grid)] = _query(_refresh_grid, hass)
    if gas_id:
        jobs[("gas",)] = _query(_refresh_gas, hass, gas_id)
    for kind, fields in data["bindings"].items():
        sensors = {key for key in fields.values() if key.startswith("sensor.")}
        if sensors:
            jobs[(kind,)] = _query(_refresh_sensors, hass, sensors)
        else:
            status[kind] = "local"
    results = await asyncio.gather(*jobs.values())
    for kinds, result in zip(jobs, results, strict=True):
        for kind in kinds:
            status[kind] = result
    return status


def masked(value):
    s = str(value or "")
    return "尾号 " + s[-4:] if len(s) > 4 else "已登记"


def gas_entries(hass):
    return {
        e.entry_id: masked(e.data.get("user_number"))
        for e in hass.config_entries.async_entries(GAS)
        if e.data.get("user_number")
    } | {
        e.entry_id: "港华燃气 · " + masked(e.data.get("subs_code"))
        for e in hass.config_entries.async_entries(TOWNGAS)
    }


def towngas_history(hass, data, entry_id, today, warnings):
    registry = er.async_get(hass)
    history = bills = None
    for entity in er.async_entries_for_config_entry(registry, entry_id):
        if entity.disabled_by or entity.platform != TOWNGAS:
            continue
        state = hass.states.get(entity.entity_id)
        if not state or state.state in ("unavailable", "unknown"):
            continue
        if entity.unique_id.endswith("_nb_daily_usage"):
            history = state.attributes.get("historyDailyUsage")
        elif entity.unique_id.endswith("_bill_history"):
            bills = state.attributes.get("bills")
    cache = data.setdefault("towngas_cache", {}).setdefault(entry_id, {})
    return project_towngas(cache, history, bills, today, warnings)


def daily_gas(hass, entry_id):
    """Read the daily sensor provided by the unmodified Hangzhou Ranqi integration."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry_id):
        if (
            entity.disabled_by
            or entity.platform != GAS
            or not entity.unique_id.endswith("_daily_usage")
        ):
            continue
        state = hass.states.get(entity.entity_id)
        if state and state.state not in ("unavailable", "unknown"):
            return [
                {
                    "date": state.attributes.get("use_time"),
                    "usage": state.state,
                    "reading": state.attributes.get("reading"),
                }
            ]
    return []


async def gas_history(hass, data, entry_id, today, warnings):
    """Merge optional history and daily snapshots without crossing account boundaries."""
    if not entry_id:
        return [], False
    cache = data.setdefault("gas_cache", {}).setdefault(entry_id, {})
    readings = {}
    browser = False
    if hass.services.has_service(GAS, "get_history"):
        try:
            async with asyncio.timeout(5):
                result = await hass.services.async_call(
                    GAS,
                    "get_history",
                    {"config_entry_id": entry_id},
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # noqa: BLE001 - optional third-party service boundary
            # Third-party providers can raise arbitrary errors containing account data.
            _LOGGER.debug("Gas history unavailable (%s)", type(err).__name__)
        else:
            if isinstance(result, dict):
                readings = gas_records(result.get("records"), today)
                # Yesterday may still be pending. Freshness of the direct
                # endpoint is independent of the last usable daily reading.
                latest = result.get("browser_latest")
                browser = bool(
                    result.get("browser_received")
                    and not result.get("direct_online")
                    and isinstance(latest, str)
                    and latest in readings
                )
                if readings and not browser and result.get("last_update_success") is False:
                    warnings.append("燃气直连暂不可用，已保留现有读数")
    if not readings:
        readings = gas_records(daily_gas(hass, entry_id), today)
    if readings:
        cache.update(readings)
    else:
        warnings.append("杭州燃气暂不可用" + ("，显示缓存" if cache else ""))
    return [dict(date=day, **values) for day, values in cache.items()], browser


GRID_FIELDS = {
    "esti_amt",
    "month_ele_num",
    "month_p_ele_num",
    "month_v_ele_num",
    "year_ele_num",
    "recent_30_daily_ele_list",
    "recent_12_monthly_ele_list",
    "daily_lasted_date",
    "balance",
    "history_owe",
}


def grid_values(hass, fields, meter):
    values = {}
    for key, entity_id in fields.items():
        state = hass.states.get(entity_id)
        if state and state.state not in ("unknown", "unavailable"):
            values[key] = state.attributes.get("graph") if key.endswith("_list") else state.state
    # state_grid v0.9.16 exposes only the last 30 days in the graph. Its
    # in-memory coordinator also keeps the readings behind each monthly bill.
    # Other versions may only expose the sensors, which remain sufficient.
    coordinator = getattr(hass.data.get(POWER), "coordinator", None)
    data = getattr(coordinator, "data", None)
    selected = data.get(meter) if isinstance(data, dict) else None
    if isinstance(selected, dict):
        for key in ("daily_bill_list", "month_bill_list"):
            if isinstance(selected.get(key), list):
                values[key] = selected[key]
    return values


def grid_meters(hass):
    meters = {}
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries(POWER):
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.disabled_by or entity.platform != POWER:
                continue
            prefix = entry.entry_id + "-"
            if not entity.unique_id.startswith(prefix):
                continue
            meter, _, key = entity.unique_id[len(prefix) :].rpartition("-")
            if meter and key in GRID_FIELDS:
                fields = meters.setdefault(meter, {})
                fields[key] = entity.entity_id
    return meters


def meter_entity_ids(data, meters, kind, meter):
    """Keep the identity of cached readings when only some sensors are available."""
    if not meter:
        return set()
    ids = set(meters.get(meter, {}).values())
    if data.get(METER_KEYS[kind]) == meter:
        ids.update(data.get(GRID_KEYS[kind], {}).get("entity_ids", ()))
    return ids


def current_meters(data, meters):
    choices = data.get("accounts", {})
    charger = choices.get("charger")
    home = choices.get("power")
    if "power" not in choices and not charger:
        home = data.get("auto_meter")
        if not home and len(meters) == 1:
            home = next(iter(meters))
        # A charger sensor can predate the grid account that owns it.
        charger_fields = data["bindings"].get("charger", {})
        identifiers = meter_entity_ids(data, meters, "power", home)
        if any(
            entity in identifiers
            for key, entity in charger_fields.items()
            if key not in ("daily_date", "period")
        ):
            home = None
    return {
        k: None if k in data["bindings"] else value
        for k, value in (("power", home), ("charger", charger))
    }


def selected_gas(hass, data, gas=None):
    if gas is None:
        gas = gas_entries(hass)
    return data.get("accounts", {}).get("gas") or (next(iter(gas)) if len(gas) == 1 else None)


def describe(hass, data):
    choices = data.get("accounts", {})
    gas = gas_entries(hass)
    gas_id = selected_gas(hass, data, gas)
    meters = grid_meters(hass)
    selected = current_meters(data, meters)
    water = choices.get("water")
    labels = {
        "gas": ("已选择 · " + gas[gas_id])
        if gas_id in gas
        else ("请选择户号" if gas else "未绑定"),
        "water": ("已登记 · " + masked(water)) if water else "未登记",
    }
    for kind, key in selected.items():
        if kind in data["bindings"]:
            labels[kind] = "使用自选实体"
        elif key in meters:
            labels[kind] = "已选择 · " + masked(key)
        elif key:
            labels[kind] = "暂不可用 · " + masked(key)
        elif meters:
            labels[kind] = "选择电表"
        else:
            labels[kind] = "等待同步" if hass.config_entries.async_entries(POWER) else "未登录"
    return labels, gas_id, meters, selected
