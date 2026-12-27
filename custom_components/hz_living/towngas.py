"""Project hztowngas v1.1 NB readings and normalized bills, without customer data."""

from calendar import monthrange
from datetime import date
from decimal import Decimal

from .ledger import amount, money, month


def optional_number(value):
    try:
        return float(amount(value))
    except ValueError:
        return None


def daily_records(rows, today):
    records = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        try:
            day = date.fromisoformat(str(row.get("date")))
            qty = amount(row.get("gas_usage_m3"))
        except ValueError:
            continue
        if day.year < 2000 or day > today:
            continue
        # Today is provisional. Subsequent snapshots replace the same date.
        total = optional_number(row.get("estimated_cost_cny"))
        price = optional_number(row.get("unit_price_cny_per_m3"))
        if total is None and not qty:
            total = 0
        if total is None and price is not None:
            total = optional_number(qty * amount(price))
        records[day.isoformat()] = {
            "qty": float(qty),
            "reading": optional_number(row.get("end_reading_m3")),
            "total": money(amount(total)) if total is not None else None,
        }
    return records


def statements(rows, today):
    bills = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or row.get("fee_type", "G") != "G":
            continue
        raw = str(row.get("yrMonth"))
        try:
            period = month(raw[:4] + "-" + raw[4:])
            total = money(amount(row.get("amount")))
        except ValueError:
            continue
        if period > today.isoformat()[:7]:
            continue
        bills[period] = {
            "source": "towngas",
            "qty": optional_number(row.get("gas_usage_m3")),
            "total": total,
            "day": None,
            "status": {"paid": "paid", "unpaid": "due"}.get(str(row.get("status")), "unknown"),
        }
        # hztowngas exposes the current meter reading, not the time of payment.
        try:
            reading = date.fromisoformat(str(row.get("curr_record_date")))
        except ValueError:
            continue
        if 2000 <= reading.year and reading <= today:
            bills[period]["reading_day"] = reading.isoformat()
    return bills


def project_towngas(cache, history, bills, today, warnings):
    """Cache only whitelisted values per entry. Never sum bills and daily estimates."""
    days = cache.setdefault("days", {})
    monthly = cache.setdefault("bills", {})
    for records, target, label in (
        (daily_records(history, today), days, "用气记录"),
        (statements(bills, today), monthly, "账单"),
    ):
        if records:
            target.update(records)
        else:
            warnings.append("港华燃气" + label + "暂不可用" + ("，显示缓存" if target else ""))

    estimates = {}
    for day, row in sorted(days.items()):
        period = day[:7]
        expected = today.day if period == today.isoformat()[:7] else monthrange(
            int(day[:4]), int(day[5:7])
        )[1]
        item = estimates.setdefault(period, {
            "qty": Decimal(0), "total": Decimal(0), "count": 0, "expected": expected,
        })
        item["count"] += 1
        item["last"] = day
        item["qty"] += amount(row["qty"])
        if row["total"] is not None:
            item["total"] += amount(row["total"])
        elif row["qty"]:
            item["unpriced"] = True
    for item in estimates.values():
        item["qty"] = float(item["qty"])
        item["total"] = None if item.get("unpriced") else money(item["total"])
    return days, estimates, monthly
