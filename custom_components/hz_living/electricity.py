"""Sanitize the selected meter's graph rows and estimate Zhejiang residential costs."""

import re
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal(0)
# Zhejiang, one household / one meter below 1 kV. Peak and flat rates
# share the same annual adders. Actual statements always take precedence.
PEAK = Decimal("0.568")
VALLEY = Decimal("0.288")
FLAT = Decimal("0.538")
EV_PEAK = Decimal("0.588")
EV_VALLEY = Decimal("0.308")
EV_FLAT = Decimal("0.558")
MODES = ("tou", "flat", "off")
# Retain the original home keys so v2.0 histories stay readable in place.
GRID_KEYS = {"power": "grid", "charger": "charger_grid"}
METER_KEYS = {"power": "auto_meter", "charger": "charger_meter"}


class DuplicateSourceError(ValueError):
    """A physical or virtual meter was assigned to both bills."""


def assign_meters(store, selection):
    """Update both assignments together. The meter owns the cached readings."""
    if set(selection) != set(GRID_KEYS):
        raise ValueError("请选择家庭和充电桩的电表")
    if selection["power"] and selection["power"] == selection["charger"]:
        raise DuplicateSourceError("家庭与充电桩不能重复使用同一块电表")
    cache = {
        store[key]: store[GRID_KEYS[k]]
        for k, key in METER_KEYS.items()
        if store.get(key) and GRID_KEYS[k] in store
    }
    accounts = store.setdefault("accounts", {})
    for kind, meter in selection.items():
        # Explicit None suppresses the legacy single-meter fallback.
        accounts[kind] = meter
        store.pop(METER_KEYS[kind], None)
        store.pop(GRID_KEYS[kind], None)
        if meter in cache:
            store[METER_KEYS[kind]] = meter
            store[GRID_KEYS[kind]] = cache[meter]
        if meter and store.get("bindings", {}).pop(kind, None):
            clear_snapshots(store, kind)


def clear_snapshots(store, kind):
    for layer in ("auto", "entity_days"):
        if layer in store:
            store[layer] = {
                key: val for key, val in store[layer].items() if not key.endswith("/" + kind)
            }


def number(value, *, signed=False):
    try:
        x = Decimal(str(value))
        if x.is_finite() and (-9999999 if signed else 0) <= x <= 9999999:
            return float(x)
    except InvalidOperation:
        pass
    return None


def rounded(x):
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def adder(q):
    return max(ZERO, min(q, 4800) - 2760) * Decimal("0.05") + max(ZERO, q - 4800) * Decimal("0.30")


def cost(q, valley, before, mode, kind="power"):
    if mode == "off":
        return None
    charger = kind == "charger"
    if mode == "flat":
        base = q * (EV_FLAT if charger else FLAT)
    else:
        if valley is None and q:
            return None
        v = min(q, Decimal(str(valley or 0)))
        peak_rate, valley_rate = (EV_PEAK, EV_VALLEY) if charger else (PEAK, VALLEY)
        base = (q - v) * peak_rate + v * valley_rate
    if charger:
        return base
    return base + adder(before + q) - adder(before)


def _valid_date(raw):
    try:
        return date.fromisoformat(str(raw)) if re.fullmatch(r"20\d{6}", str(raw)) else None
    except ValueError:
        return None


def _fields(row):
    return {
        "qty": number(row.get("ele")),
        "peak": number(row.get("p_ele")),
        "valley": number(row.get("v_ele")),
    }


def _valley(row):
    """Only infer the missing bucket on the supported two-rate tariff."""
    if row.get("valley") is not None:
        return row["valley"]
    peak = row.get("peak")
    if peak is not None and peak <= row["qty"]:
        return Decimal(str(row["qty"])) - Decimal(str(peak))
    return None


def _records(value):
    return value if isinstance(value, list) else ()


def _cache_days(days, rows, today, *, graph=False, period=None):
    """A date is unique per meter. Never copy raw records into the ledger."""
    if not isinstance(rows, list):
        return
    for row in rows:
        if not isinstance(row, dict):
            continue
        d = _valid_date(row.get("day"))
        if not d or d > today or (period and d.isoformat()[:7] != period):
            continue
        fields = (
            _fields(row)
            if graph
            else {
                "qty": number(row.get("dayElePq")),
                "peak": number(row.get("thisPPq")),
                "valley": number(row.get("thisVPq")),
            }
        )
        if fields["qty"] is None:
            continue
        key = d.isoformat()
        old = days.get(key, {})
        if fields["qty"] == old.get("qty"):
            for name in ("peak", "valley"):
                if fields[name] is None:
                    fields[name] = old.get(name)
        days[key] = fields


def _grid_dates(item, bill, today):
    """Use explicit dates only. A billing month or usage day cannot date a payment."""
    if item.get("source") != "grid" or item.get("total") is None:
        return
    for field, keys in (("issued_day", ("billDate", "issueDate")),
                        ("reading_day", ("meterReadDate", "meterReadingDate")),
                        ("day", ("paymentDate", "payDate", "payTime"))):
        dates = set()
        for key in keys:
            raw = str(bill.get(key, "")).strip()
            if re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}([ T][0-9:]+)?", raw):
                raw = raw[:10].replace("-", "")
            dt = _valid_date(raw)
            if dt and dt <= today:
                dates.add(dt.isoformat())
        if len(dates) != 1:
            continue
        if field == "day":
            if str(bill.get("payStatus", "")).lower() not in ("paid", "已缴费", "已缴", "已结清"):
                continue
            item["status"] = "paid"
        item[field] = dates.pop()


def update_grid(store, values, today, kind="power"):
    """Cache only numeric fields. No account number, addresses or raw provider JSON."""
    history = store.setdefault(GRID_KEYS[kind], {"days": {}, "months": {}, "bases": {}})
    current = today.isoformat()[:7]
    _cache_days(history["days"], values.get("daily_bill_list"), today)
    _cache_days(history["days"], values.get("recent_30_daily_ele_list"), today, graph=True)
    for row in _records(values.get("recent_12_monthly_ele_list")):
        if not isinstance(row, dict):
            continue
        d = _valid_date(str(row.get("month")) + "01")
        if not d or d.isoformat()[:7] >= current:
            continue
        month = d.isoformat()[:7]
        fields = _fields(row)
        total = number(row.get("cost"))
        if total is None and fields["qty"] is None:
            continue
        item = history["months"].get(month, {})
        if item.get("source") == "live":
            # A provisional amount and its time buckets are not a closed bill.
            item = {}
        item.update({k: v for k, v in dict(**fields, total=total).items() if v is not None})
        item["source"] = "grid" if item.get("total") is not None else "meter"
        _grid_dates(item, row, today)
        history["months"][month] = item
        item.pop("last", None)

    # Closed statements can carry full-month readings outside the graph
    # window. Prefer those readings on overlap, preserving missing days.
    for bill in _records(values.get("month_bill_list")):
        if not isinstance(bill, dict):
            continue
        first = _valid_date(str(bill.get("month")) + "01")
        if not first:
            continue
        period = first.isoformat()[:7]
        if period < current:
            _cache_days(history["days"], bill.get("daily_ele"), today, period=period)
            _grid_dates(history["months"].get(period, {}), bill, today)

    # The latest daily sample can still belong to last month on the 1st.
    latest = str(values.get("daily_lasted_date") or "")[:10]
    if (
        _valid_date(latest.replace("-", ""))
        and latest[:7] == current
        and latest <= today.isoformat()
    ):
        qty = number(values.get("month_ele_num"))
        year = number(values.get("year_ele_num"))
        if qty is not None:
            item = history["months"].setdefault(current, {})
            item.update(qty=qty, source="live", last=latest)
            for field, key in (
                ("peak", "month_p_ele_num"),
                ("valley", "month_v_ele_num"),
                ("total", "esti_amt"),
            ):
                v = number(values.get(key))
                if v is not None:
                    item[field] = v
                else:
                    item.pop(field, None)
            if year is not None and year >= qty:
                history["bases"][current] = round(year - qty, 4)
    for key in ("balance", "history_owe"):
        val = number(values.get(key), signed=key == "balance")
        if val is not None:
            history[key] = val


def project_grid(store, kind="power"):
    history = store.get(GRID_KEYS[kind], {})
    mode = store.get(kind + "_mode", "tou")
    raw = history.get("months", {})
    by_month = defaultdict(list)
    for day, row in sorted(history.get("days", {}).items()):
        by_month[day[:7]].append((day, row))
    months, days = {}, {}
    for m in sorted(raw.keys() | by_month.keys()):
        rows = by_month.get(m, [])
        item = {
            "qty": None,
            "total": None,
            "status": "unknown",
            "day": None,
            "source": "live",
            **raw.get(m, {}),
        }
        # If only part of a month is available, never distribute the bill
        # over the known days. Compute an independent estimate for each day.
        qty = item["qty"]
        prior = history.get("bases", {}).get(m)
        if prior is None:
            prior = sum((a.get("qty") or 0) for k, a in raw.items() if k[:4] == m[:4] and k < m)
        start = Decimal(str(prior))
        if qty is not None:
            q = Decimal(str(qty))
            item["annual"] = float(start + q)
            if item["total"] is None:
                estimate = cost(q, _valley(item), start, mode, kind)
                if estimate is not None:
                    item.update(total=float(rounded(estimate)), source="estimate")
        covered = sum((Decimal(str(row["qty"])) for _, row in rows), ZERO)
        offset = start
        if rows and rows[0][0][-2:] != "01" and qty is not None:
            offset += max(ZERO, Decimal(str(qty)) - covered)
        running = ZERO
        for day, row in rows:
            q = Decimal(str(row["qty"]))
            fee = cost(q, _valley(row), offset, mode, kind)
            value = None
            if fee is not None:
                value = float(rounded(running + fee) - rounded(running))
                running += fee
            days[day] = dict(row, total=value, source="estimate" if value is not None else "meter")
            offset += q
        if item["qty"] is not None or item["total"] is not None:
            months[m] = item
    return days, months
