"""Discover local providers by registry identity, never by translated names."""

import asyncio
import logging

from homeassistant.helpers import entity_registry as er

from .electricity import GRID_KEYS, METER_KEYS
from .ledger import gas_records

POWER = "state_grid"
GAS = "hangzhou_ranqi"
GAS_HISTORY_UPDATED = GAS + "_history_updated"
_LOGGER = logging.getLogger(__name__)
REFRESH_TIMEOUT = 60


def _grid_target(fields):
    """Prefer a graph sensor, falling back to another enabled meter sensor."""
    return fields.get("recent_30_daily_ele_list") or next(iter(fields.values()), None)


def _gas_sensors(hass, entry_id):
    """Only expose enabled sensors on the selected gas entry."""
    registry = er.async_get(hass)
    return [
        entity
        for entity in er.async_entries_for_config_entry(registry, entry_id)
        if not entity.disabled_by
        and entity.platform == GAS
        and entity.entity_id.startswith("sensor.")
    ]


async def _refresh_sensors(hass, entities):
    """Ask HA to refresh entities. Their integrations control polling and caching."""
    try:
        async with asyncio.timeout(REFRESH_TIMEOUT):
            await hass.services.async_call(
                "homeassistant", "update_entity", {"entity_id": sorted(entities)}, blocking=True
            )
    except TimeoutError:
        return "timeout"
    except Exception as err:  # noqa: BLE001 - provider errors can contain account data
        _LOGGER.debug("Entity refresh failed (%s)", type(err).__name__)
        return "failed"
    return "entity"


async def refresh_sources(hass, data, gas_id, meters, selected, *, gas_browser=False):
    """Use one public sensor per selected provider entry and never force a network poll."""
    status = {kind: "manual" for kind in (*GRID_KEYS, "gas", "water")}
    if data.get("accounts", {}).get("water"):
        status["water"] = "registered"
    jobs = {}
    registry = er.async_get(hass)
    targets = {}
    for kind, meter in selected.items():
        if not meter:
            continue
        sensor = _grid_target(meters.get(meter, {}))
        if not sensor:
            status[kind] = "unavailable"
            continue
        # Meters on the same account share one update request.
        entry = registry.async_get(sensor)
        key = (entry.config_entry_id if entry else None) or sensor
        _, kinds = targets.setdefault(key, (sensor, []))
        kinds.append(kind)
    for sensor, kinds in targets.values():
        jobs[tuple(kinds)] = _refresh_sensors(hass, {sensor})
    if gas_id:
        # The optional history action can report browser-only delivery.
        # Re-read that history locally instead of initiating a direct query.
        if gas_browser:
            status["gas"] = "cached"
        elif sensors := _gas_sensors(hass, gas_id):
            target = next((e for e in sensors if e.unique_id.endswith("_daily_usage")), sensors[0])
            jobs[("gas",)] = _refresh_sensors(hass, {target.entity_id})
        else:
            status["gas"] = "unavailable"
    for kind, fields in data["bindings"].items():
        sensors = {key for key in fields.values() if key.startswith("sensor.")}
        if sensors:
            jobs[(kind,)] = _refresh_sensors(hass, sensors)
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
    return {e.entry_id: masked(e.unique_id) for e in hass.config_entries.async_entries(GAS)}


def daily_gas(hass, entry_id):
    """Read the daily sensor provided by the unmodified Hangzhou Ranqi integration."""
    for entity in _gas_sensors(hass, entry_id):
        if not entity.unique_id.endswith("_daily_usage"):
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


def grid_values(hass, fields):
    """Read only published sensor states and graph attributes."""
    values = {}
    for key, entity_id in fields.items():
        state = hass.states.get(entity_id)
        if not state or state.state in ("unknown", "unavailable"):
            continue
        if key.endswith("_list"):
            graph = state.attributes.get("graph")
            if isinstance(graph, list):
                values[key] = graph
        else:
            values[key] = state.state
    return values


def grid_meters(hass):
    meters = {}
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries(POWER):
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if (
                entity.disabled_by
                or entity.platform != POWER
                or not entity.entity_id.startswith("sensor.")
            ):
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
