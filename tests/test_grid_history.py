"""Billed daily readings must survive the State Grid rolling graph window."""

import sys
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from electricity import project_grid, update_grid
from ledger import daily_value, overview

TODAY = date(2026, 12, 15)


def raw(day, qty, valley):
    return {
        "day": day,
        "dayElePq": qty,
        "thisVPq": valley,
        "thisPPq": qty - valley,
        "thisAmt": "",
        "meterList": [{"address": "private"}],
    }


class GridHistoryTest(unittest.TestCase):
    def setUp(self):
        self.store = {"manual": {}, "auto": {}, "bindings": {}}
        self.readings = [raw(f"202611{d:02d}", 2, 1) for d in range(1, 31)]
        self.values = {
            "recent_30_daily_ele_list": [
                {"day": r["day"], "ele": 2, "p_ele": 1, "v_ele": 1} for r in self.readings[14:]
            ]
            + [{"day": f"202612{d:02d}", "ele": 0, "p_ele": 0, "v_ele": 0} for d in range(1, 15)],
            "recent_12_monthly_ele_list": [{"month": "202611", "cost": 27.02, "ele": 60}],
            "month_bill_list": [{"month": "202611", "daily_ele": self.readings}],
        }

    def test_no_payment_inferred_from_bill_date_or_usage(self):
        row = self.values["month_bill_list"][0]
        row.update(billDate="20261201", payDate="2026-12-02")
        update_grid(self.store, self.values, TODAY)
        bill = project_grid(self.store)[1]["2026-11"]
        self.assertEqual(bill["issued_day"], "2026-12-01")
        self.assertIsNone(bill["day"])
        row["payStatus"] = "已缴"
        update_grid(self.store, self.values, TODAY)
        self.assertEqual(project_grid(self.store)[1]["2026-11"]["day"], "2026-12-02")

    def test_billed_days_fill_first_half_without_doubling_second_half(self):
        update_grid(self.store, self.values, TODAY, "charger")
        days, months = project_grid(self.store, "charger")
        nov = [row for d, row in days.items() if d.startswith("2026-11")]
        self.assertEqual(len(nov), 30)
        self.assertEqual(sum(Decimal(str(v["total"])) for v in nov), Decimal("26.88"))
        self.assertEqual(months["2026-11"]["total"], 27.02)
        self.assertEqual(months["2026-11"]["source"], "grid")
        self.assertNotIn("private", str(self.store))

    def test_valid_zeros_only_in_correct_billing_month(self):
        self.values["month_bill_list"][0]["daily_ele"] = [
            raw("20261101", 0, 0),
            raw("20261031", 8, 1),
            raw("20261131", 9, 0),
            {"day": "20261102", "dayElePq": None},
            None,
            raw("20261202", 10, 1),
        ]
        self.values["month_bill_list"].extend(
            [
                {"month": "202612", "daily_ele": [raw("20261205", 10, 1)]},
                {"month": "202610", "daily_ele": 42},
                None,
            ]
        )
        update_grid(self.store, self.values, TODAY)
        days, _ = project_grid(self.store)
        self.assertIn("2026-11-01", days)
        self.assertEqual(days["2026-11-01"]["total"], 0)
        self.assertNotIn("2026-11-02", days)
        self.assertNotIn("2026-10-31", days)
        self.assertEqual(days["2026-12-02"]["qty"], 0)
        self.assertEqual(days["2026-12-05"]["qty"], 0)

    def test_cache_survives_missing_provider_and_late_bill_revisions(self):
        update_grid(self.store, self.values, TODAY)
        self.readings[0] = raw("20261101", 5, 4)
        update_grid(self.store, self.values, TODAY)
        previous = deepcopy(self.store)
        update_grid(self.store, {}, TODAY)
        days, _ = project_grid(self.store)
        self.assertIn("2026-11-01", days)
        self.assertEqual(days["2026-11-01"]["qty"], 5)
        self.assertEqual(self.store, previous)

    def test_longer_live_window_recovers_first_of_a_31_day_month(self):
        update_grid(
            self.store,
            {"daily_bill_list": [raw("20261001", 4, 2), raw("20261101", 7, 1)]},
            date(2026, 10, 31),
        )
        days, _ = project_grid(self.store)
        self.assertEqual(set(days), {"2026-10-01"})
        self.assertEqual(days["2026-10-01"]["total"], 1.71)

    def test_manual_daily_input_still_wins_after_backfill(self):
        self.store["daily"] = {"2026-11-01/power": daily_value(5, None, "manual")}
        update_grid(self.store, self.values, TODAY)
        snap = overview(self.store, [], TODAY, project_grid(self.store))
        entry = snap["calendar"]["2026-11-01"]["power"]
        self.assertEqual((entry.get("qty"), entry["total"], entry["source"]), (2, 5, "manual"))
        self.assertEqual(snap["months"]["2026-11"]["power"]["total"], 27.02)
