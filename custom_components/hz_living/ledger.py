"""Local ledger. A statement replaces a projection for the same month and utility."""

import re
from calendar import monthrange
from datetime import date, timedelta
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


def water_cost(q):
    """Hangzhou residential household tariff, including wastewater charges."""
    return (
        min(q, 216) * Decimal("2.90")
        + max(0, min(q, 300) - 216) * Decimal("3.85")
        + max(q - 300, 0) * Decimal("6.70")
    )


def water_cycles(statements):
    """Consecutive statements must agree on the meter index at their boundary."""
    previous = None
    for period, bill in sorted(statements.items()):
        end = bill.get("read_at")
        start = None
        if (end and previous and previous.get("read_at") and previous["read_at"] < end
                and previous["current"] == bill["previous"]):
            start = (date.fromisoformat(previous["read_at"]) + timedelta(days=1)).isoformat()
        yield period, bill, start, end
        previous = bill


def water_estimates(store, statements, today):
    """Project only measured days for this meter. Do not persist estimates."""
    number = store.get("accounts", {}).get("water")
    readings = store.get("water_days", {}).get(number, {}) if number else {}
    if not readings:
        return
    measured = {}
    for day, volume in sorted(readings.items()):
        try:
            if date.fromisoformat(day) >= today:
                continue
            qty = amount(volume)
        except (TypeError, ValueError):
            continue
        measured[day] = qty

    # Once a reading window closes, replace the measured subset with billed
    # volume for subsequent tiers. Never add a multi-month bill to those days.
    adjustments = {}
    for period, bill, first, cutoff in water_cycles(statements):
        if bill.get("qty") is None:
            continue
        if not cutoff:
            cutoff = period + "-%02d" % monthrange(int(period[:4]), int(period[5:]))[1]
        first = first or cutoff[:7] + "-01"
        covered = sum(q for d, q in measured.items() if first <= d <= cutoff and d[:4] == cutoff[:4])
        adjustments[cutoff] = amount(bill["qty"]) - covered

    annual = {}
    period = None
    for day in sorted(measured.keys() | adjustments.keys()):
        if period != day[:7]:
            period, running, prev = day[:7], Decimal(0), Decimal(0)
        year = day[:4]
        start = annual.get(year, Decimal(0))
        end = start + measured.get(day, 0)
        if day in measured:
            running += water_cost(end) - water_cost(start)
            rounded = running.quantize(CENT, rounding=ROUND_HALF_UP)
            rate = 2.90 if start < 216 else 3.85 if start < 300 else 6.70
            yield day, {
                "source": "estimate", "qty": float(measured[day]), "total": float(rounded - prev),
                "water_rate": None if start < 216 < end or start < 300 < end else rate,
            }
            prev = rounded
        annual[year] = max(Decimal(0), end + adjustments.get(day, 0))


def water_checks(store, statements, estimates):
    """Compare provider measurements, independently of manual edits or bill overlays."""
    number = store.get("accounts", {}).get("water")
    counters = store.get("water_counters", {}).get(number, {})
    checks, settled, billed = {}, {}, {}
    for period, bill, start, end in water_cycles(statements):
        year = period[:4]
        base = billed.get(year, Decimal(0))
        if bill.get("qty") is not None:
            billed[year] = base + amount(bill["qty"])
        if not end:
            continue
        first = start or end[:7] + "-01"
        rows = []
        for d, row in estimates.items():
            if first <= d <= end:
                rows.append(row)
                settled[d] = period
        meter_qty = meter_estimate = verified = expected = None
        if start:
            prior = date.fromisoformat(start) - timedelta(days=1)
            expected = (date.fromisoformat(end) - prior).days
            left, right = counters.get(str(prior)), counters.get(end)
            if left is not None and right is not None:
                verified = (
                    int(left) == bill["previous"] and int(right) == bill["current"]
                    and right >= left and int(right) - int(left) == bill["qty"]
                )
                if right >= left:
                    delta = amount(right) - amount(left)
                    meter_qty = float(delta)
                    meter_estimate = money(water_cost(base + delta) - water_cost(base))
        checks[period] = {
            "start": start, "end": end, "days": len(rows), "expected": expected,
            "qty": float(sum(amount(row["qty"]) for row in rows)) if rows else None,
            "estimate": money(sum(amount(row["total"]) for row in rows)) if rows else None,
            "previous": bill["previous"], "current": bill["current"], "verified": verified,
            "bill_qty": bill["qty"], "bill_total": bill["total"],
            "meter_qty": meter_qty, "meter_estimate": meter_estimate,
        }
    return checks, settled


def overview(store, rows, today, grid=None, charger=None, water=None, *, towngas=None):
    if towngas is None:
        days, gas = project(rows, today)
    else:
        days, gas, gas_bills = towngas
    calendar = {day: {"gas": dict(row, source="estimate")} for day, row in days.items()}
    measured = dict(water_estimates(store, water or {}, today))
    checks, settled = water_checks(store, water or {}, measured)
    for day, row in measured.items():
        calendar.setdefault(day, {})["water"] = row
    months = {}
    for m, g in gas.items():
        months[m] = {
            "gas": {
                "qty": g["qty"],
                "total": g["total"],
                "status": "unknown",
                "day": None,
                "source": "estimate",
                "annual": g.get("annual"),
                "last": g["last"],
            }
        }
    meters = {"power": grid, "charger": charger}
    if towngas is not None:
        meters["gas"] = ({}, gas_bills)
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
            if kind == "water":
                row.pop("water_rate", None)
            # A hand correction replaces a known estimate by its delta.
            # Never replace a full month with only the visible part of a rolling window.
            summary = months.get(d[:7], {}).get(kind)
            if (
                layer == "daily" and summary and summary.get("source") == "estimate"
                and summary.get("total") is not None
            ):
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
            if kind == "water" and d in settled and row["source"] == "estimate":
                group["settled_in"] = settled[d]
            elif row.get("total") is not None:
                group["total"] += amount(row["total"])
                group["costs"] += 1
                group["estimated"] |= row["source"] == "estimate"
            if row.get("qty") is not None:
                group["qty"] += amount(row["qty"])
                group["quantities"] += 1
            group["last"] = d
    for (m, kind), group in summaries.items():
        item = months.setdefault(m, {}).setdefault(
            kind, {"qty": None, "total": None, "status": "unknown", "day": None, "source": "daily"}
        )
        incomplete = kind == "gas" and gas.get(m, {}).get("unpriced")
        if group["costs"] and item["total"] is None and not incomplete:
            item["total"] = money(group["total"])
            item["source"] = "estimate" if group["estimated"] else "daily"
        elif not group["costs"] and "settled_in" in group:
            item.update(source="water_settled", settled_in=group["settled_in"])
        if item["qty"] is None and group["quantities"]:
            item["qty"] = float(group["qty"])
        item.setdefault("last", group["last"])

    # Keep the official billing period even when the meter is read every
    # other month. A statement never creates synthetic daily usage.
    for period, statement in (water or {}).items():
        months.setdefault(period, {})["water"] = statement.copy()
    for layer in ("auto", "manual"):
        for key, value in store[layer].items():
            m, kind = key.split("/")
            if meters.get(kind) is not None and layer == "auto":
                continue
            if layer == "auto" and kind == "water" and m in (water or {}):
                continue
            slot = months.setdefault(m, {})
            item = slot.get(kind, {}).copy()
            if kind == "water" and item.get("source") in ("estimate", "water_settled"):
                if layer == "auto" and value.get("total") is None:
                    # A volume-only entity may cover a different set of days.
                    continue
                item = {}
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
        "water_checks": checks,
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
