import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from electricity import cost, project_grid, update_grid
from ledger import bill, daily_source, daily_value, overview

today = date(2026, 12, 15)


class CalendarTest(unittest.TestCase):
    def setUp(self):
        self.store = {"bindings": {}, "auto": {}, "manual": {}, "daily": {}}
        self.values = {
            "recent_30_daily_ele_list": [
                {"day": "20261202", "ele": 2, "p_ele": 1, "v_ele": 1},
                {"day": "20261201", "ele": 10, "p_ele": 10, "v_ele": 0},
                {"day": "20261201", "ele": 10, "p_ele": 10, "v_ele": 0},
                {"day": "20261302", "ele": 2},
                {"day": "20261220", "ele": 2},
                {"day": "20261203", "ele": 0, "v_ele": 0},
                {"day": "20261204", "ele": None},
            ],
            "recent_12_monthly_ele_list": [{"month": "202611", "ele": 200, "cost": 76}],
            "year_ele_num": "212",
            "month_ele_num": "12",
            "month_v_ele_num": "1",
            "month_p_ele_num": "11",
            "daily_lasted_date": "2026-12-03",
            "esti_amt": "unknown",
        }
        update_grid(self.store, self.values, today)

    def test_rounding_and_tariffs(self):
        self.assertEqual(cost(Decimal(4), 2, Decimal(2758), "tou"), Decimal("1.812"))
        self.assertEqual(cost(Decimal(2), 0, Decimal(4799), "flat"), Decimal("1.426"))
        self.assertIsNone(cost(Decimal(3), None, Decimal(0), "tou"))
        self.assertIsNone(cost(Decimal(1), 0, Decimal(0), "off"))
        self.assertEqual(cost(Decimal(0), None, Decimal(0), "tou"), 0)

    def test_daily_and_monthly_distinct(self):
        days, months = project_grid(self.store)
        self.assertEqual(len(days), 3)
        self.assertEqual(days["2026-12-03"]["total"], 0)
        self.assertEqual(months["2026-12"]["total"], 6.54)
        self.assertEqual(months["2026-11"]["total"], 76)
        self.assertEqual(months["2026-12"]["annual"], 212)
        self.assertEqual(months["2026-12"]["source"], "estimate")
        self.assertNotIn("2026-11-01", days)
        self.assertEqual(sum(round(v["total"] * 100) for v in days.values()), 654)

    def test_manual_and_supplier_priority(self):
        update_grid(self.store, dict(self.values, esti_amt=6.27), today)
        grid = project_grid(self.store)
        self.assertEqual(grid[1]["2026-12"]["total"], 6.27)
        self.store["manual"]["2026-12/power"] = bill(
            {"total": 5, "status": "due", "day": "2027-01-04"}, today
        )
        self.store["daily"]["2026-12-02/power"] = daily_value(20, None, "manual")
        v = overview(self.store, [], today, grid)
        self.assertEqual(v["calendar"]["2026-12-02"]["power"]["total"], 20)
        self.assertEqual((v["subtotal"], v["due"], v["coverage"]), (5, 5, 1))

    def test_water_and_payment_date(self):
        b = {"daily_total": "s", "daily_date": "d", "daily_qty": "q"}
        d, v = daily_source(b, {"s": "1.35", "q": "0.30", "d": "2026-12-01"}.get, today)
        self.store["entity_days"] = {d + "/water": v}
        self.store["daily"][d + "/water"] = daily_value(1.00, None, "manual")
        self.store["manual"]["2026-11/water"] = bill(
            {"total": 82, "status": "paid", "day": d}, today
        )
        s = overview(self.store, [{"date": d, "usage": 1}], today, project_grid(self.store))
        self.assertEqual(s["subtotal"], 10.64)
        self.assertEqual(s["coverage"], 3)
        self.assertEqual(s["calendar"][d]["water"]["qty"], 0.30)
        self.assertEqual(s["calendar"][d]["water"]["total"], 1)
        self.assertEqual(s["months"]["2026-11"]["water"]["total"], 82)
        with self.assertRaises(ValueError):
            daily_source(b, {"s": "9", "d": "2026-12-20"}.get, today)

    def test_partial_window(self):
        self.values["recent_30_daily_ele_list"] = self.values["recent_30_daily_ele_list"][:1]
        self.store.pop("grid")
        update_grid(self.store, self.values, today)
        self.store["daily"]["2026-12-02/power"] = daily_value(1, None, "manual")
        s = overview(self.store, [], today, project_grid(self.store))
        self.assertEqual(s["subtotal"], 6.68)
        self.store["power_mode"] = "off"
        self.assertIsNone(project_grid(self.store)[1]["2026-12"]["total"])

    def test_rollover_and_offline(self):
        update_grid(self.store, {}, today)
        self.assertEqual(len(project_grid(self.store)[0]), 3)
        update_grid(self.store, self.values, date(2027, 1, 1))
        self.assertNotIn("2027-01", project_grid(self.store)[1])
        self.assertIn("2026-12-20", project_grid(self.store)[0])
