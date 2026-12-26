"""Synthetic monthly statements and daily data from the water provider."""

import sys
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from water import merge_water, parse_bills, parse_readings, parse_usage, water_months
from ledger import bill, daily_value, overview

TODAY = date(2026, 12, 14)
ACCOUNT = "00120013"
ROW = {"month": "2026-11", "total": "12.30", "qty": "5.125", "status": "due"}
BILL = {
    "meterNumber": ACCOUNT,
    "costDate": "2026-11-23",
    "consumedVolume": 5.125,
    "payablePrincipal": "12.30",
    "payStatus": "已销帐",
    "paymentDate": "2026-12-02 07:30:00",
}
DAY = {"cardNo": ACCOUNT, "copy_date": "2026-12-13", "water": "1.23", "meter_num": 321}


class WaterEstimateTest(unittest.TestCase):
    def setUp(self):
        self.readings = {}
        self.store = {
            "manual": {}, "auto": {}, "bindings": {}, "daily": {},
            "accounts": {"water": ACCOUNT}, "water_days": {ACCOUNT: self.readings},
        }

    def snapshot(self):
        return overview(self.store, [], TODAY, water=water_months(self.store))

    def test_partial_month_round_once_and_do_not_change_ledger(self):
        self.readings.update({"2026-12-01": 0, "2026-12-02": 0.005, "2026-12-05": 0.005,
                              "2026-12-14": 2, "2026-12-15": 1})
        before = deepcopy(self.store)
        result = self.snapshot()
        self.assertEqual(self.store, before)
        self.assertEqual(set(result["calendar"]), {"2026-12-01", "2026-12-02", "2026-12-05"})
        rows = [result["calendar"][d]["water"] for d in sorted(result["calendar"])]
        self.assertEqual([r["total"] for r in rows], [0, 0.01, 0.02])
        self.assertEqual([r["water_rate"] for r in rows], [2.90] * 3)
        self.assertEqual(result["months"]["2026-12"]["water"], {
            "source": "estimate", "qty": 0.01, "status": "unknown", "day": None,
            "last": "2026-12-05", "total": 0.03,
        })
        self.assertEqual((result["coverage"], result["subtotal"], result["due"]), (1, 0.03, 0))
        self.store["accounts"]["water"] = "00000002"
        self.assertEqual(self.snapshot()["months"], {})

    def test_tiers_split_at_both_thresholds_and_reset_in_january(self):
        self.readings.update({"2025-12-31": 310, "2026-01-01": 0.5, "2026-03-03": 2,
                              "2026-12-01": 84, "2026-12-03": 1})
        merge_water(self.store, ACCOUNT, [dict(ROW, month="2026-02", qty="214.5")], TODAY)
        rows = self.snapshot()["calendar"]
        self.assertEqual(rows["2026-01-01"]["water"]["total"], 1.45)
        self.assertEqual(rows["2026-03-03"]["water"]["total"], 6.75)
        self.assertIsNone(rows["2026-03-03"]["water"]["water_rate"])
        self.assertEqual(rows["2026-12-01"]["water"]["total"], 326.25)
        self.assertEqual(rows["2026-12-03"]["water"]["water_rate"], 6.7)

    def test_billed_quantity_replaces_same_month_meter_for_later_tiers(self):
        self.readings.update({"2026-11-01": 220, "2026-12-01": 1})
        merge_water(self.store, ACCOUNT, [dict(ROW, qty="215")], TODAY)
        self.assertEqual(self.snapshot()["subtotal"], 2.90)
        merge_water(self.store, ACCOUNT, [dict(ROW, qty="216")], TODAY)
        self.assertEqual(self.snapshot()["subtotal"], 3.85)

    def test_actual_bills_and_corrections_replace_estimated_amounts(self):
        self.readings.update({"2026-12-01": 1, "2026-12-03": 2})
        self.store["daily"]["2026-12-01/water"] = daily_value(4, None, "manual")
        result = self.snapshot()
        self.assertEqual(result["subtotal"], 9.80)
        self.assertEqual(result["calendar"]["2026-12-01"]["water"],
                         {"source": "manual", "total": 4, "qty": 1})
        self.store["auto"]["2026-12/water"] = dict(
            source="live", total=None, qty=50, status="unknown", day=None
        )
        self.assertEqual(self.snapshot()["months"]["2026-12"]["water"]["qty"], 3)
        self.store["auto"]["2026-12/water"]["total"] = 30
        self.assertEqual(self.snapshot()["subtotal"], 30)
        merge_water(self.store, ACCOUNT, [dict(ROW, month="2026-12")], TODAY)
        result = self.snapshot()
        self.assertEqual((result["subtotal"], result["due"]), (12.30, 12.30))
        self.assertEqual(result["calendar"]["2026-12-03"]["water"]["total"], 5.80)
        self.store["manual"]["2026-12/water"] = bill({"total": 8, "status": "paid"}, TODAY)
        self.assertEqual(self.snapshot()["subtotal"], 8)
        self.assertEqual(self.snapshot()["due"], 0)

    def test_sample_week_matches_month_and_preserves_raw_volumes(self):
        values = [0.104, 0.205, 0.331, 0.047, 0.245, 0.202, 0.176]
        for i, qty in enumerate(values, 1):
            self.readings[f"2026-12-{i:02d}"] = qty
        result = self.snapshot()
        self.assertEqual(result["months"]["2026-12"]["water"]["qty"], 1.31)
        self.assertEqual(result["subtotal"], 3.80)
        self.assertEqual(sum(Decimal(str(x["water"]["total"])) for x in result["calendar"].values()),
                         Decimal("3.80"))


class WaterReconciliationTest(unittest.TestCase):
    def setUp(self):
        self.store = {
            "manual": {}, "auto": {}, "bindings": {}, "accounts": {"water": ACCOUNT},
            "water_days": {ACCOUNT: {"2026-08-31": 1, "2026-09-01": 0.13,
                                      "2026-09-03": 0.43, "2026-10-31": 1, "2026-11-01": 0}},
            "water_counters": {ACCOUNT: {"2026-08-31": 8.40, "2026-10-31": 10.17}},
        }
        statements = [
            dict(BILL, costDate="2026-09-01", metertime="2026-08-31 23:00:00", lastRead=7,
                 currentRead=8, consumedVolume=1, payablePrincipal=2.90),
            dict(BILL, costDate="2026-11-01", metertime="2026-10-31 23:00:00", lastRead=8,
                 currentRead=10, consumedVolume=2, payablePrincipal=5.80),
        ]
        merge_water(self.store, ACCOUNT, parse_bills(statements, ACCOUNT, TODAY), TODAY)

    def test_reconcile_reading_period_without_inventing_missing_days(self):
        self.store["daily"] = {"2026-09-01/water": daily_value(100, 4, "manual")}
        snap = overview(self.store, [], TODAY, water=water_months(self.store))
        first = snap["water_checks"]["2026-09"]
        self.assertIsNone(first["start"])
        self.assertIsNone(first["verified"])
        check = snap["water_checks"]["2026-11"]
        self.assertEqual((check["start"], check["end"]), ("2026-09-01", "2026-10-31"))
        self.assertEqual((check["days"], check["expected"]), (3, 61))
        self.assertEqual((check["qty"], check["estimate"]), (1.56, 4.52))
        self.assertEqual((check["meter_qty"], check["meter_estimate"]), (1.77, 5.13))
        self.assertTrue(check["verified"])
        self.assertNotIn("2026-09-02", snap["calendar"])
        self.assertEqual(snap["months"]["2026-09"]["water"]["total"], 2.90)
        self.assertEqual(snap["months"]["2026-10"]["water"]["settled_in"], "2026-11")
        self.assertIsNone(snap["months"]["2026-10"]["water"]["total"])
        self.assertEqual(snap["months"]["2026-11"]["water"]["total"], 5.80)
        self.assertEqual(snap["calendar"]["2026-10-31"]["water"]["total"], 2.90)
        self.assertEqual(snap["calendar"]["2026-09-01"]["water"]["total"], 100)

    def test_counter_reset_or_disconnected_statement_is_not_accepted(self):
        self.store["water_counters"][ACCOUNT]["2026-10-31"] = 2
        snap = overview(self.store, [], TODAY, water=water_months(self.store))
        self.assertIsNone(snap["water_checks"]["2026-11"]["meter_qty"])
        statements = water_months(self.store)
        statements["2026-11"]["previous"] = 4
        snap = overview(self.store, [], TODAY, water=statements)
        self.assertIsNone(snap["water_checks"]["2026-11"]["start"])

    def test_missing_volume_does_not_drop_a_counter_or_fill_zero(self):
        records = [dict(DAY, copy_date="2026-12-09", water=None, meter_num=None),
                   dict(DAY, copy_date="2026-12-10", water=None, meter_num="3.20"),
                   dict(DAY, copy_date="2026-12-11", water=0, meter_num="3.20")]
        days, counters = parse_readings(records, ACCOUNT, TODAY)
        self.assertEqual(days, {"2026-12-11": 0})
        self.assertEqual(counters, {"2026-12-10": 3.2, "2026-12-11": 3.2})
        with self.assertRaises(ValueError):
            parse_readings(records + [dict(records[-1], meter_num=10)], ACCOUNT, TODAY)
        with self.assertRaises(ValueError):
            parse_readings([dict(records[0], cardNo="00000000")], ACCOUNT, TODAY)


class WaterProviderTest(unittest.TestCase):
    def test_statement_uses_meter_date_and_inclusive_total(self):
        records = [dict(BILL, principal="11", address="private")]
        self.assertEqual(
            parse_bills(records, ACCOUNT, TODAY),
            [dict(ROW, status="paid", day="2026-12-02")],
        )
        data = {"accounts": {"water": ACCOUNT}}
        result = merge_water(data, ACCOUNT, parse_bills(records, ACCOUNT, TODAY), TODAY)
        self.assertEqual(result, {"latest": "2026-11", "added": 1, "updated": 0})
        self.assertEqual(water_months(data)["2026-11"]["total"], 12.30)

    def test_billing_formats_and_beijing_time(self):
        for cost in (
            "2026-12", "202612", 202612, 20261202, "20261202", "2026-12-02",
            "2026-12-02 08:12:45", "2026-12-02T08:12:45.120+08:00",
            "2026-11-30T16:30:00Z", 1796056200000, "1796056200000",
        ):
            with self.subTest(cost=cost):
                bill = dict(BILL, costDate=cost, paymentDate=1796056200000)
                row, = parse_bills([bill], ACCOUNT, TODAY)
                self.assertEqual(row["month"], "2026-12")
                self.assertEqual(row["day"], "2026-12-01")

    def test_empty_sparse_zero_and_ambiguous_status(self):
        self.assertEqual(parse_bills([], ACCOUNT, TODAY), [])
        self.assertEqual(parse_usage([], ACCOUNT, TODAY), {})
        sparse = {"costDate": "202611", "payablePrincipal": 0}
        for raw, expected in [
            ("已销账", "paid"), ("欠费", "due"), ("其他", "unknown"), (None, "unknown")
        ]:
            bill = dict(sparse, payStatus=raw, paymentDate=None)
            row, = parse_bills([bill], ACCOUNT, TODAY)
            self.assertEqual(row, dict(ROW, total="0", qty=None, status=expected, day=None))
        ambiguous = dict(BILL, payStatus="退费中", payablePrincipal=1.2, consumedVolume="0")
        row, = parse_bills([ambiguous], ACCOUNT, TODAY)
        self.assertEqual(row, dict(ROW, total="1.2", qty="0", status="unknown", day=None))

    def test_refuse_uncertain_bills(self):
        self.assertEqual(len(parse_bills([BILL, dict(BILL)], ACCOUNT, TODAY)), 1)
        for change in (
            {"meterNumber": "99120013"}, {"meterNumber": 120013}, {"costDate": None},
            {"costDate": "2026-12-15"}, {"costDate": "20260229"}, {"costDate": "not-a-date"},
            {"paymentDate": "2026-12-15"}, {"paymentDate": "2026-11"},
            {"payablePrincipal": None}, {"payablePrincipal": 0.001}, {"payablePrincipal": True},
            {"consumedVolume": -1}, {"consumedVolume": float("inf")},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_bills([dict(BILL, **change)], ACCOUNT, TODAY)
        for records in (
            None, {}, [None], [{"costDate": "202611", "principal": 1}],
            [BILL, dict(BILL, costDate="2026-11-25")], [BILL, dict(BILL, payablePrincipal="20")],
        ):
            with self.assertRaises(ValueError):
                parse_bills(records, ACCOUNT, TODAY)

    def test_usage_only_completed_days_never_meter_readings(self):
        records = [
            DAY, dict(DAY), {"copy_date": "2026-12-11", "water": 0, "meter_num": 300},
            dict(DAY, copy_date="2026-12-14"), dict(DAY, copy_date="2026-12-15"),
        ]
        self.assertEqual(
            parse_usage(records, ACCOUNT, TODAY), {"2026-12-11": 0, "2026-12-13": 1.23}
        )

    def test_refuse_uncertain_usage(self):
        for records in (
            None, [dict(DAY, cardNo="99120013")], [dict(DAY, copy_date="2026-11-31")],
            [dict(DAY, water=None)], [dict(DAY, water="-1")], [DAY, dict(DAY, water=1)],
        ):
            with self.assertRaises(ValueError):
                parse_usage(records, ACCOUNT, TODAY)


class WaterTest(unittest.TestCase):
    def setUp(self):
        self.data = {
            "accounts": {"water": ACCOUNT},
            "manual": {"2026-11/water": {"total": 99}},
            "auto": {"2026-10/water": {"total": 23}},
            "bindings": {"water": {"total": "sensor.water"}},
        }

    def submit(self, *rows):
        return merge_water(self.data, ACCOUNT, list(rows), TODAY)

    def test_separate_layers_zero_and_no_inferred_payment_date(self):
        existing = deepcopy(self.data)
        zero = {"month": "2026-12", "total": "0.00", "qty": "0", "status": "paid"}
        self.assertEqual(self.submit(zero, ROW), {"latest": "2026-12", "added": 2, "updated": 0})
        for key, value in existing.items():
            self.assertEqual(self.data[key], value)
        months = water_months(self.data)
        self.assertEqual(
            months["2026-12"],
            {"total": 0, "qty": 0, "status": "paid", "day": None, "source": "water_bill"},
        )
        self.assertEqual(
            months["2026-11"],
            {"total": 12.30, "qty": 5.125, "status": "due", "day": None, "source": "water_bill"},
        )
        months["2026-11"]["total"] = 900
        self.assertEqual(water_months(self.data)["2026-11"]["total"], 12.30)

    def test_idempotent_corrections_and_partial_reports(self):
        self.submit(ROW)
        repeat = {"latest": "2026-11", "added": 0, "updated": 0}
        self.assertEqual(self.submit(ROW), repeat)
        paid = dict(ROW, total="9.80", qty="4", status="paid", day="2026-12-02")
        self.assertEqual(self.submit(paid), dict(repeat, updated=1))
        sparse = {"month": ROW["month"], "total": "9.8", "qty": None, "day": None}
        for status in ("unknown", "paid", "due", None):
            self.assertEqual(self.submit(dict(sparse, status=status)), repeat)
        self.assertEqual(self.submit(dict(ROW, month="2025-10")), dict(repeat, added=1))
        self.assertEqual(
            water_months(self.data)["2026-11"],
            {
                "total": 9.80, "qty": 4, "status": "paid", "day": "2026-12-02",
                "source": "water_bill",
            },
        )

    def test_account_must_match_and_history_is_isolated(self):
        self.submit(ROW)
        other = "99120013"
        for account in (other, "120013", 120013, "00120013 ", "", None):
            with self.subTest(account=account), self.assertRaises(ValueError):
                merge_water(self.data, account, [ROW], TODAY)
        self.data["accounts"]["water"] = other
        self.assertEqual(water_months(self.data), {})
        merge_water(self.data, other, [dict(ROW, total="42")], TODAY)
        self.assertEqual(water_months(self.data)["2026-11"]["total"], 42)
        self.data["accounts"].clear()
        self.assertEqual(water_months(self.data), {})
        with self.assertRaises(ValueError):
            self.submit(ROW)
        self.data["accounts"]["water"] = ACCOUNT
        self.assertEqual(water_months(self.data)["2026-11"]["total"], 12.30)

    def test_atomic_rejection(self):
        fields = [
            {"total": v}
            for v in ("NaN", "-1", "1e3", "1,234", " 20", "+42", "0.001", "99999999", "", None, 0)
        ]
        fields += [{"qty": v} for v in ("-3", "Infinity", "0x10", "1.2.3", True)]
        fields += [
            {"month": "2027-01"}, {"month": "2026-2"}, {"month": "2026-13"},
            {"month": "2026-11"}, {"status": "pending"}, {"address": "private"},
            {"day": "2026-12-03"}, {"status": "paid", "day": "2026-12-15"},
            {"status": "paid", "day": "2026-11-31"}, {"status": "paid", "day": "20261201"},
        ]
        self.submit(ROW)
        before = deepcopy(self.data)
        bad_rows = [dict(ROW, month="2026-10") | f for f in fields]
        for invalid in [None, {"month": "2026-10"}, *bad_rows]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.submit(dict(ROW, total="23"), invalid)
            self.assertEqual(self.data, before)

    def test_batch_limits_and_no_initial_write_on_failure(self):
        rows = [dict(ROW, month=f"{y}-{m:02d}") for y in range(2022, 2027) for m in range(1, 13)]
        for invalid in (None, {}, [], [*rows, dict(ROW, month="2021-12")]):
            with self.assertRaises(ValueError):
                merge_water(self.data, ACCOUNT, invalid, TODAY)
            self.assertNotIn("water_cache", self.data)
        self.assertEqual(self.submit(*rows)["added"], 60)


if __name__ == "__main__":
    unittest.main()
