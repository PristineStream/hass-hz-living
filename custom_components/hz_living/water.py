"""Validated monthly water statements, separated by the full registered account."""

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

_FIELDS = {"month", "total", "qty", "status", "day", "read_at", "previous", "current"}
_TOTAL = re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,2})?")
_QUANTITY = re.compile(r"[0-9]{1,7}(?:\.[0-9]{1,6})?")
_ACCOUNT = re.compile(r"[a-zA-Z0-9-]{5,32}")
_BEIJING = timezone(timedelta(hours=8))


def _records(records, account, field):
    if not isinstance(records, list):
        raise ValueError("水务返回的记录格式无效")
    if not isinstance(account, str) or not _ACCOUNT.fullmatch(account):
        raise ValueError("请先登记正确的水费户号")
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("水务返回的记录格式无效")
        if field in row:
            number = row[field]
            if type(number) not in (str, int) or str(number) != account:
                raise ValueError("水务记录与当前登记的户号不一致")
        yield row


def _portal_date(value, *, allow_month=False):
    """Use the provider's local calendar, independent of the HA host's time zone."""
    text = str(value).strip()
    try:
        if re.fullmatch(r"[0-9]{12,13}", text):
            local = datetime.fromtimestamp(int(text) // 1000, _BEIJING).date()
        elif allow_month and re.fullmatch(r"20[0-9]{2}-?[0-9]{2}", text):
            local = date(int(text[:4]), int(text[-2:]), 1)
        elif re.fullmatch(r"[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            local = date.fromisoformat(text)
        elif re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ]", text):
            stamp = datetime.fromisoformat(text)
            local = stamp.astimezone(_BEIJING).date() if stamp.tzinfo else stamp.date()
        else:
            raise ValueError
        if not 2000 <= local.year < 2100:
            raise ValueError
        return local
    except (ValueError, OverflowError, OSError):
        raise ValueError("水务记录日期无效") from None


def _portal_number(value, pattern):
    # A JSON number can arrive in scientific notation. Never round it to fit.
    text = format(Decimal(str(value)), "f") if isinstance(value, float) else str(value)
    _number(text, pattern)
    return text


def parse_bills(records, account, today):
    """Keep the supplier's billing month separate from the actual reading date."""
    seen = {}
    bills = []
    for item in _records(records, account, "meterNumber"):
        billed = _portal_date(item.get("costDate"), allow_month=True)
        if billed > today:
            raise ValueError("水费记录的账期尚未到达")
        period = billed.isoformat()[:7]
        if period in seen:
            if seen[period] != item:
                raise ValueError("同月有多条不同水费记录，无法确定账期")
            continue
        seen[period] = item
        status = "unknown"
        paid_at = None
        raw = str(item.get("payStatus")).strip()
        if raw in ("已销帐", "已销账", "已缴费", "已缴", "已支付", "已结清"):
            status = "paid"
            if item.get("paymentDate") not in (None, ""):
                paid = _portal_date(item["paymentDate"])
                if paid > today:
                    raise ValueError("水费缴费日期尚未到达")
                paid_at = paid.isoformat()
        elif raw in ("欠费", "未缴费", "待缴费", "未缴", "待缴"):
            status = "due"
        volume = item.get("consumedVolume")
        # Missing comparison metadata must not make a valid payment disappear.
        meter = {}
        if item.get("metertime") and volume not in (None, ""):
            try:
                end = _portal_date(item["metertime"])
                previous = _portal_number(item.get("lastRead"), _QUANTITY)
                current = _portal_number(item.get("currentRead"), _QUANTITY)
                if end <= today and end.isoformat()[:7] <= period:
                    meter = {"read_at": end.isoformat(), "previous": previous, "current": current}
            except (ValueError, ArithmeticError):
                pass
        bills.append({
            "month": period,
            "total": _portal_number(item.get("payablePrincipal"), _TOTAL),
            "qty": None if volume in (None, "") else _portal_number(volume, _QUANTITY),
            "status": status,
            "day": paid_at,
            **meter,
        })
    return bills


def parse_readings(records, account, today, *, require_volume=False):
    """A missing later-day reading can still establish a cumulative meter index."""
    usage, counters = {}, {}
    for item in _records(records, account, "cardNo"):
        day = _portal_date(item.get("copy_date"))
        if day >= today:
            continue
        key = day.isoformat()
        for field, target in (("water", usage), ("meter_num", counters)):
            raw = item.get(field)
            if raw in (None, "") and not (require_volume and field == "water"):
                continue
            value = float(_portal_number(raw, _QUANTITY))
            if key in target and target[key] != value:
                raise ValueError("同一天的水表记录不一致")
            target[key] = value
    return usage, counters


def parse_usage(records, account, today):
    """Validate a batch of daily volumes without deriving values from counters."""
    return parse_readings(records, account, today, require_volume=True)[0]


def _number(text, pattern):
    """Require plain decimal strings. Never round a malformed amount into a bill."""
    if not isinstance(text, str) or not pattern.fullmatch(text):
        raise ValueError("水费金额或用水量无效")
    value = float(text)
    if value > 9_999_999:
        raise ValueError("水费金额或用水量超出范围")
    return value


def _statement(row, previous, today):
    total = _number(row.get("total"), _TOTAL)
    qty = previous.get("qty") if row.get("qty") is None else _number(row["qty"], _QUANTITY)
    status = row.get("status")
    if status not in (None, "paid", "due", "unknown"):
        raise ValueError("水费缴费状态无效")
    day = row.get("day")
    if day is not None:
        if status != "paid" or not isinstance(day, str):
            raise ValueError("仅已缴账单可记录实际缴费日期")
        try:
            paid = date.fromisoformat(day)
        except ValueError:
            raise ValueError("水费缴费日期无效") from None
        if day != paid.isoformat() or paid.year < 2000 or paid > today:
            raise ValueError("水费缴费日期无效")

    # The same statement may appear in a less detailed view or an older tab.
    if status in (None, "unknown") or previous.get("status") == "paid":
        status = previous.get("status", "unknown")
    result = {"total": total, "qty": qty, "status": status, "day": day or previous.get("day")}
    if "read_at" in row:
        read_at = date.fromisoformat(row["read_at"])
        if read_at > today or read_at.isoformat()[:7] > row["month"]:
            raise ValueError("抄表日与账期不符")
        result.update(read_at=read_at.isoformat(), previous=_number(row.get("previous"), _QUANTITY),
                      current=_number(row.get("current"), _QUANTITY))
    elif "read_at" in previous and qty == previous.get("qty"):
        result.update({k: previous[k] for k in ("read_at", "previous", "current")})
    return result


def merge_water(data, account, rows, today):
    """Validate the complete batch before updating only this account's cache."""
    if (
        not isinstance(account, str)
        or not _ACCOUNT.fullmatch(account)
        or account != data.get("accounts", {}).get("water")
    ):
        raise ValueError("请确认杭水营业厅的户号与生活缴费中登记的户号一致")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 60:
        raise ValueError("请提交 1 至 60 个月的水费账单")

    existing = data.get("water_cache", {}).get(account, {})
    incoming = {}
    for row in rows:
        if not isinstance(row, dict) or not row.keys() <= _FIELDS:
            raise ValueError("水费账单字段无效")
        period = row.get("month")
        if (
            not isinstance(period, str)
            or not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", period)
            or period > today.isoformat()[:7]
        ):
            raise ValueError("水费账期无效或尚未开始")
        if period in incoming:
            raise ValueError("同一账期有多条水费记录，请核对户号和账单")
        incoming[period] = _statement(row, existing.get(period, {}), today)

    added = len(incoming.keys() - existing.keys())
    updated = sum(incoming[m] != existing[m] for m in incoming.keys() & existing.keys())
    merged = existing | incoming
    if added or updated:
        data.setdefault("water_cache", {})[account] = merged
    return {"latest": max(merged), "added": added, "updated": updated}


def water_months(data):
    """Return a detached ledger view for the selected account, without identifiers."""
    account = data.get("accounts", {}).get("water")
    if not account:
        return {}
    bills = data.get("water_cache", {}).get(account, {})
    return {period: dict(bill, source="water_bill") for period, bill in bills.items()}


def yuhang_entry(hass, data):
    """Read only an exact account match from the optional local coordinator."""
    number = data.get("accounts", {}).get("water")
    if not number or "water" in data.get("bindings", {}):
        return None
    matches = [
        entry for entry in hass.config_entries.async_entries("yuhang_water")
        if entry.data.get("account") == number and not getattr(entry, "disabled_by", None)
    ]
    return matches[0] if len(matches) == 1 else None


def _bill_date(value, today):
    try:
        parsed = _portal_date(value)
        return parsed.isoformat() if parsed <= today else None
    except ValueError:
        return None


def _yuhang_dates(item, status, today):
    """A meter reading, posting or write-off is not proof of payment."""
    result = {}
    reading = _bill_date(item.get("bccb"), today)
    if reading:
        result["reading_day"] = reading
    if status == "paid":
        dates = {_bill_date(item.get(k), today) for k in
                 ("paymentDate", "payDate", "payTime", "jfrq", "jfsj", "缴费日期", "缴费时间")}
        dates.discard(None)
        if len(dates) == 1:
            paid = dates.pop()
            if not reading or paid >= reading:
                result["day"] = paid
    return result


def yuhang_snapshot(hass, data, today):
    """Keep the current provider statement independent of historical imports."""
    entry = yuhang_entry(hass, data)
    if entry is None:
        return None
    number = data["accounts"]["water"]
    coordinator = getattr(entry, "runtime_data", None)
    values = getattr(coordinator, "data", None)
    if not getattr(coordinator, "last_update_success", False) or not isinstance(values, dict):
        return {"water_state": "failed"}
    if getattr(coordinator, "account", None) != number:
        return {"water_state": "failed"}
    stamp = values.get("last_success")
    result = {"water_received": stamp.isoformat() if isinstance(stamp, datetime) else None}
    if values.get("bill_period") is None and values.get("bill_amount") is None:
        return dict(result, water_state="no_bills")
    paid = values.get("bill_paid")
    try:
        row = {
            "month": values.get("bill_period"),
            "total": _portal_number(values.get("bill_amount"), _TOTAL),
            "qty": (None if values.get("bill_usage") is None
                    else _portal_number(values["bill_usage"], _QUANTITY)),
            "status": "paid" if paid is True else "due" if paid is False else "unknown",
        }
        # Keep provider histories separate, even if the two utilities use identical IDs.
        cache = data.setdefault("yuhang", {})
        old = cache.get(number, {}).get(row["month"], {})
        merge_water({"accounts": data["accounts"], "water_cache": cache}, number, [row], today)
        current = cache[number][row["month"]]
        reading = _bill_date(values.get("reading_date"), today) or old.get("reading_day")
        if reading:
            current["reading_day"] = reading
    except (ValueError, ArithmeticError):
        return {"water_state": "failed"}
    return dict(result, water_state="ready")


def import_yuhang_history(data, number, items, today):
    """Add missing bills and dates without replacing recorded amounts or exposing raw rows."""
    if not isinstance(items, list) or number != data.get("accounts", {}).get("water"):
        raise ValueError("余杭水务返回异常或户号已变更")
    cache = data.setdefault("yuhang", {}).get(number, {})
    valid, blocked = {}, set()
    for item in items:
        if not isinstance(item, dict) or str(item.get("hh", number)) != number:
            continue
        month = item.get("zdyf")
        if (not isinstance(month, str) or not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", month)
                or month > today.isoformat()[:7]):
            continue
        try:
            total = _number(str(item.get("hjje")).strip().removesuffix("元").strip(), _TOTAL)
            volume = item.get("ysl")
            qty = (None if volume in (None, "") else
                   _number(str(volume).strip().removesuffix("吨").strip(), _QUANTITY))
            status = {"交清": "paid", "未交清": "due", "未交": "due"}.get(str(item.get("xzbz")), "unknown")
        except ValueError:
            blocked.add(month)
            continue
        bill = {"total": total, "qty": qty, "status": status, "day": None}
        bill.update(_yuhang_dates(item, status, today))
        if month in valid and valid[month] != bill:
            blocked.add(month)
        valid[month] = bill
    months = sorted(valid.keys() - blocked)
    missing = [month for month in months if month not in cache]
    if missing:
        data["yuhang"].setdefault(number, {}).update({m: valid[m] for m in missing})
    updated = 0
    for month in set(months) - set(missing):
        old, new = cache[month], valid[month]
        if any(old.get(k) != new.get(k) for k in ("total", "qty", "status")):
            continue
        patch = {k: new[k] for k in ("day", "reading_day") if new.get(k) and not old.get(k)}
        if patch:
            old.update(patch)
            updated += 1
    # Report only date column names to the requesting admin, never raw values.
    columns = sorted({key for item in items if isinstance(item, dict)
                      for key, value in item.items()
                      if isinstance(key, str) and re.fullmatch(r"[a-zA-Z_]{2,32}", key)
                      and isinstance(value, str) and re.match(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", value)})
    return {"provider": "yuhang", "records": len(items), "months": len(months),
            "added": len(missing), "updated": updated, "date_columns": columns,
            "payments": sum(bool(valid[m]["day"]) for m in months),
            "readings": sum(bool(valid[m].get("reading_day")) for m in months),
            "first": months[0] if months else None, "latest": months[-1] if months else None}
