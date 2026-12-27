"""Adapt local Yuhang coordinator data to the existing water statement format."""

from datetime import datetime

from .water import _portal_number, _QUANTITY, _TOTAL, merge_water


def _statement(values):
    paid = values.get("bill_paid")
    usage = values.get("bill_usage")
    return {
        "month": values.get("bill_period"),
        "total": _portal_number(values.get("bill_amount"), _TOTAL),
        "qty": None if usage is None else _portal_number(usage, _QUANTITY),
        "status": "paid" if paid is True else "due" if paid is False else "unknown",
        "day": values.get("payment_date") if paid is True else None,
    }


def yuhang_snapshot(hass, data, today):
    """Read only an exact account match from the optional local coordinator."""
    number = data.get("accounts", {}).get("water")
    if not number or "water" in data.get("bindings", {}):
        return None
    matches = [
        entry for entry in hass.config_entries.async_entries("yuhang_water")
        if entry.data.get("account") == number and not getattr(entry, "disabled_by", None)
    ]
    if len(matches) != 1:
        return None
    coordinator = getattr(matches[0], "runtime_data", None)
    values = getattr(coordinator, "data", None)
    if not getattr(coordinator, "last_update_success", False) or not isinstance(values, dict):
        return {"water_state": "failed"}
    if getattr(coordinator, "account", None) != number:
        return {"water_state": "failed"}
    stamp = values.get("last_success")
    result = {"water_received": stamp.isoformat() if isinstance(stamp, datetime) else None}
    history = values.get("bill_history")
    if history is None:  # Original v0.1.0 only exposes one normalized statement.
        history = [] if values.get("bill_period") is None and values.get("bill_amount") is None else [values]
    if not isinstance(history, list):
        return {"water_state": "failed"}
    if not history:
        return dict(result, water_state="no_bills")
    cache = data.setdefault("yuhang", {})
    # Share validation and precedence with Hangzhou, keeping provider caches separate.
    store = {"accounts": data["accounts"], "water_cache": cache}
    valid = 0
    for item in history:
        if not isinstance(item, dict):
            continue
        try:
            merge_water(store, number, [_statement(item)], today)
        except (ValueError, ArithmeticError):
            continue
        valid += 1
    return dict(result, water_state="ready" if valid else "failed")
