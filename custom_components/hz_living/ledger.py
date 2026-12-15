"""Local ledger. A statement replaces a projection for the same month and utility."""

import re
from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

KINDS = ("power", "charger", "water", "gas")
CENT = Decimal("0.01")


def amount(value):
    try:
        number = Decimal(str(value))
        if number.is_finite() and 0 <= number <= 9999999:
            return number
    except InvalidOperation:
        pass
    raise ValueError("请输入有效的非负数字")


def money(value):
    return float(value.quantize(CENT, rounding=ROUND_HALF_UP))


def month(value):
    if not isinstance(value, str) or not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", value):
        raise ValueError("账期无效")
    return value


def bill(data, today):
    total = money(amount(data["total"]))
    qty = data.get("qty")
    paid = data["status"]
    if paid not in ("paid", "due", "unknown"):
        raise ValueError("缴费状态无效")
    day = data.get("day") or None
    if day:
        parsed = date.fromisoformat(day)
        if (
            not 2000 <= parsed.year < 2100
            or paid == "unknown"
            or (paid == "paid" and parsed > today)
        ):
            raise ValueError("请检查缴费日期")
        day = parsed.isoformat()
    return {
        "total": total,
        "qty": None if qty is None else float(amount(qty)),
        "status": paid,
        "day": day,
        "source": "manual",
    }


def gas_cost(q):
    return (
        min(q, 276) * Decimal("3.10")
        + max(0, min(q, 1280) - 276) * Decimal("3.72")
        + max(q - 1280, 0) * Decimal("4.65")
    )


def gas_records(rows, today):
    """Keep only dated readings, without the provider's customer attributes."""
    clean = {}
    if not isinstance(rows, list):
        return clean
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            d = date.fromisoformat(str(row.get("date")))
            usage = float(amount(row.get("usage")))
        except ValueError:
            continue
        if d.year < 2000 or d >= today:
            continue
        try:
            reading = float(amount(row.get("reading")))
        except ValueError:
            reading = None
        clean[d.isoformat()] = {"usage": usage, "reading": reading}
    return clean


def project(rows, today):
    days, months, annual = {}, {}, {}
    for d, row in sorted(gas_records(rows, today).items()):
        m, y = d[:7], d[:4]
        q = amount(row["usage"])
        old = annual.get(y, Decimal(0))
        annual[y] = old + q
        # Difference of rounded annual totals ensures daily costs add up.
        cost = Decimal(str(money(gas_cost(old + q)))) - Decimal(str(money(gas_cost(old))))
        days[d] = {"qty": float(q), "reading": row.get("reading"), "total": float(cost)}
        item = months.setdefault(m, {"qty": Decimal(0), "total": Decimal(0), "count": 0})
        item["qty"] += q
        item["total"] += cost
        item["annual"] = float(annual[y])
        item["count"] += 1
        item["last"] = d
    for m, item in months.items():
        item["total"] = money(item["total"])
        item["qty"] = float(item["qty"])
        item["expected"] = (
            today.day - 1 if m == today.isoformat()[:7] else monthrange(int(m[:4]), int(m[5:]))[1]
        )
    return days, months


def source_values(binding, read, today):
    """Use a dated source for closed bills. Current-month readings are provisional."""
    m = today.isoformat()[:7]
    if binding.get("period"):
        raw = read(binding["period"])
        if raw and re.fullmatch(r"20[0-9]{4}", raw):
            raw = raw[:4] + "-" + raw[4:]
        m = month((raw or "")[:7])
        if m > today.isoformat()[:7]:
            raise ValueError("未来账期")
    result = {
        "status": "unknown",
        "day": None,
        "source": "entity" if binding.get("period") else "live",
    }
    for name in ("total", "qty"):
        value = read(binding[name]) if binding.get(name) else None
        result[name] = (
            None
            if value in (None, "unknown", "unavailable", "")
            else (money(amount(value)) if name == "total" else float(amount(value)))
        )
    return m, result


def daily_date(value, today):
    try:
        d = date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError("日费用需要有效的日期") from exc
    if not 2000 <= d.year < 2100 or d > today:
        raise ValueError("只能记录今天或更早的费用")
    return d.isoformat()


def daily_value(total, qty, source):
    return {
        "total": money(amount(total)),
        "qty": float(amount(qty)) if qty is not None else None,
        "source": source,
    }


def daily_source(binding, read, today):
    d = daily_date(read(binding["daily_date"]), today)
    qty = read(binding["daily_qty"]) if "daily_qty" in binding else None
    if qty in ("unavailable", "unknown", ""):
        qty = None
    return d, daily_value(read(binding["daily_total"]), qty, "entity")


def overview(store, rows, today, grid=None, charger=None):
    days, gas = project(rows, today)
    calendar = {day: {"gas": dict(row, source="estimate")} for day, row in days.items()}
    months = {}
    for m, g in gas.items():
        months[m] = {
            "gas": {
                "qty": g["qty"],
                "total": g["total"],
                "status": "unknown",
                "day": None,
                "source": "estimate",
                "annual": g["annual"],
                "last": g["last"],
            }
        }
    meters = {"power": grid, "charger": charger}
    for kind, projection in meters.items():
        if projection is None:
            continue
        power_days, power_months = projection
        for day, row in power_days.items():
            calendar.setdefault(day, {})[kind] = row
        for m, item in power_months.items():
            months.setdefault(m, {})[kind] = item.copy()

    for layer in ("entity_days", "daily"):
        for key, value in store.get(layer, {}).items():
            d, kind = key.split("/")
            items = calendar.setdefault(d, {})
            row = items.get(kind, {}).copy()
            # A hand correction replaces a known estimate by its delta.
            # Never replace a full month with only the visible part of a rolling window.
            summary = months.get(d[:7], {}).get(kind)
            if layer == "daily" and summary and summary.get("source") == "estimate":
                old = row.get("total")
                after_cutoff = summary.get("last") and d > summary["last"]
                if after_cutoff:
                    old = 0
                if old is not None or kind == "gas":
                    adjusted = amount(summary["total"]) + amount(value["total"]) - amount(old or 0)
                    summary["total"] = money(max(Decimal(0), adjusted))
            row.update({k: v for k, v in value.items() if v is not None})
            items[kind] = row

    # Roll up daily-only data, never add it on top of a statement.
    summaries = {}
    for d, items in sorted(calendar.items()):
        for kind, row in items.items():
            group = summaries.setdefault(
                (d[:7], kind),
                {
                    "total": Decimal(0),
                    "qty": Decimal(0),
                    "costs": 0,
                    "quantities": 0,
                    "estimated": False,
                },
            )
            if row.get("total") is not None:
                group["total"] += amount(row["total"])
                group["costs"] += 1
            if row.get("qty") is not None:
                group["qty"] += amount(row["qty"])
                group["quantities"] += 1
            group["estimated"] |= row["source"] == "estimate"
            group["last"] = d
    for (m, kind), group in summaries.items():
        item = months.setdefault(m, {}).setdefault(
            kind, {"qty": None, "total": None, "status": "unknown", "day": None, "source": "daily"}
        )
        if group["costs"] and item["total"] is None:
            item["total"] = money(group["total"])
            item["source"] = "estimate" if group["estimated"] else "daily"
        if item["qty"] is None and group["quantities"]:
            item["qty"] = float(group["qty"])
        item.setdefault("last", group["last"])

    for layer in ("auto", "manual"):
        for key, value in store[layer].items():
            m, kind = key.split("/")
            if meters.get(kind) is not None and layer == "auto":
                continue
            slot = months.setdefault(m, {})
            item = slot.get(kind, {}).copy()
            for field, val in value.items():
                if (
                    field == "source"
                    and value.get("total") is None
                    and item.get("total") is not None
                ):
                    continue
                if val is not None or field not in ("total", "qty") or field not in item:
                    item[field] = val
            slot[kind] = item
    current = months.get(today.isoformat()[:7], {})
    known = [amount(it["total"]) for it in current.values() if it["total"] is not None]
    electric = [
        amount(current[k]["total"])
        for k in ("power", "charger")
        if current.get(k, {}).get("total") is not None
    ]
    due = [
        amount(it["total"])
        for items in months.values()
        for it in items.values()
        if it["status"] == "due"
    ]
    account = store.get("grid", {}) if grid is not None else {}
    ev = store.get("charger_grid", {}) if charger is not None else {}
    return {
        "today": today.isoformat(),
        "months": months,
        "gas": gas,
        "days": days,
        "calendar": calendar,
        "electricity": money(sum(electric)) if electric else None,
        "power_mode": store.get("power_mode", "tou"),
        "balance": account.get("balance"),
        "charger_mode": store.get("charger_mode", "tou"),
        "charger_balance": ev.get("balance"),
        "charger_arrears": ev.get("history_owe"),
        "arrears": account.get("history_owe"),
        "daily": store.get("daily", {}),
        "manual": store["manual"],
        "bindings": store["bindings"],
        "subtotal": money(sum(known, Decimal(0))) if known else None,
        "due": money(sum(due, Decimal(0))),
        "coverage": len(known),
    }
