"""Discover local providers by registry identity, never by translated names."""

import asyncio
import logging

from homeassistant.helpers import entity_registry as er

from .electricity import GRID_KEYS, METER_KEYS
from .ledger import gas_records

POWER = "state_grid"
GAS = "hangzhou_ranqi"
_LOGGER = logging.getLogger(__name__)


def masked(value):
    s = str(value or "")
    return "尾号 " + s[-4:] if len(s) > 4 else "已登记"


def gas_entries(hass):
    return {
        e.entry_id: masked(e.data.get("user_number"))
        for e in hass.config_entries.async_entries(GAS)
        if e.data.get("user_number")
    }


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
        return []
    cache = data.setdefault("gas_cache", {}).setdefault(entry_id, {})
    readings = {}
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
                if readings and not (
                    result.get("last_update_success") and result.get("history_synced")
                ):
                    warnings.append("燃气同步未完成，显示已有抄表记录")
    if not readings:
        readings = gas_records(daily_gas(hass, entry_id), today)
    if readings:
        cache.update(readings)
    else:
        warnings.append("杭州燃气暂不可用" + ("，显示缓存" if cache else ""))
    return [dict(date=day, **values) for day, values in cache.items()]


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


def describe(hass, data):
    choices = data.get("accounts", {})
    gas = gas_entries(hass)
    gas_id = choices.get("gas") or (next(iter(gas)) if len(gas) == 1 else None)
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
