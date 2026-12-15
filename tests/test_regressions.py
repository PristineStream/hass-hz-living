"""Synthetic regressions for partial and incomplete upstream readings."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from electricity import project_grid, update_grid
from ledger import daily_value, overview, project


class BillingRegressionTest(unittest.TestCase):
    def setUp(self):
        self.store = {"manual": {}, "auto": {}, "bindings": {}, "daily": {}}
        self.today = date(2026, 5, 9)
        self.live = {"month_ele_num": 1, "month_v_ele_num": 0, "daily_lasted_date": "2026-05-01"}

    def test_never_promote_partial_month_estimate_to_closed_bill(self):
        update_grid(self.store, dict(self.live, esti_amt=19), self.today)
        may = {"month": "202605", "ele": 20}
        june = date(2026, 6, 2)
        update_grid(self.store, {"recent_12_monthly_ele_list": [may]}, june)
        item = project_grid(self.store)[1]["2026-05"]
        self.assertIsNone(item["total"])
        self.assertNotEqual(item["source"], "grid")
        # Real zero is a valid closed bill. Preserve it on later partial responses.
        for row in (dict(may, cost=0), may):
            update_grid(self.store, {"recent_12_monthly_ele_list": [row]}, june)
            item = project_grid(self.store)[1]["2026-05"]
            self.assertEqual((item["total"], item["source"]), (0, "grid"))

    def test_malformed_optional_lists_do_not_break_ledger(self):
        update_grid(
            self.store,
            dict(self.live, recent_12_monthly_ele_list=1, month_bill_list=True),
            self.today,
        )
        self.assertEqual(project_grid(self.store)[1]["2026-05"]["total"], 0.57)

    def test_manual_day_after_cutoff_is_counted_once(self):
        update_grid(self.store, self.live, self.today)
        self.store["daily"]["2026-05-02/power"] = daily_value(10, None, "manual")
        for readings in (
            {},
            dict(
                self.live,
                month_ele_num=2,
                daily_lasted_date="2026-05-02",
                recent_30_daily_ele_list=[{"day": "20260502", "ele": 1, "v_ele": 0}],
            ),
        ):
            update_grid(self.store, readings, self.today)
            snap = overview(self.store, [], self.today, project_grid(self.store))
            self.assertEqual(snap["subtotal"], 10.57)

    def test_gas_rejects_malformed_days_and_keeps_valid_zero(self):
        rows = [
            None,
            {},
            {"date": "2026-04-31", "usage": 5},
            {"date": "2026-05-01", "usage": -1},
            {"date": "2026-05-02", "usage": "invalid"},
            {"date": "2026-05-03", "usage": 0, "reading": "unavailable"},
        ]
        days, _ = project(rows, self.today)
        self.assertEqual(days, {"2026-05-03": {"qty": 0, "reading": None, "total": 0}})
        self.assertEqual(project(None, self.today), ({}, {}))

    def test_peak_only_meter_can_estimate_valley(self):
        update_grid(
            self.store,
            {
                "month_ele_num": 10,
                "month_p_ele_num": 7,
                "daily_lasted_date": "2026-05-01",
                "recent_30_daily_ele_list": [{"day": "20260501", "ele": 10, "p_ele": 7}],
            },
            self.today,
        )
        days, months = project_grid(self.store)
        self.assertEqual(months["2026-05"]["total"], 4.84)
        self.assertEqual(days["2026-05-01"]["total"], 4.84)

    def test_closed_days_survive_disabled_graph_sensor(self):
        readings = {
            "month_bill_list": [
                {"month": "202604", "daily_ele": [{"day": "20260401", "dayElePq": 2, "thisVPq": 1}]}
            ]
        }
        update_grid(self.store, readings, self.today)
        days, months = project_grid(self.store)
        self.assertEqual(days["2026-04-01"]["total"], 0.86)
        self.assertNotIn("2026-04", months)
