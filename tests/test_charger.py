"""Independent residential and EV bills with two grid meters."""

import sys
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from electricity import (
    DuplicateSourceError,
    assign_meters,
    cost,
    project_grid,
    update_grid,
)
from ledger import bill, daily_value, overview

TODAY = date(2026, 12, 15)


def readings(qty, valley, prior, balance, bill_total):
    return {
        "month_ele_num": qty,
        "month_v_ele_num": valley,
        "year_ele_num": prior + qty,
        "daily_lasted_date": "2026-12-02",
        "recent_30_daily_ele_list": [
            {"day": "20261202", "ele": qty, "v_ele": valley, "p_ele": qty - valley},
            {"day": "20261201", "ele": 0, "v_ele": 0, "p_ele": 0},
        ],
        "recent_12_monthly_ele_list": [{"month": "202611", "ele": prior, "cost": bill_total}],
        "balance": balance,
        "history_owe": 0,
    }


class ChargerTest(unittest.TestCase):
    def setUp(self):
        self.store = {"manual": {}, "auto": {}, "bindings": {}, "daily": {}}
        update_grid(self.store, readings(10, 4, 0, 14, 21), TODAY)
        update_grid(self.store, readings(20, 15, 4900, 25, 76), TODAY, "charger")

    def snapshot(self):
        return overview(
            self.store, [], TODAY, project_grid(self.store), project_grid(self.store, "charger")
        )

    def test_own_tariff_and_no_household_tiers(self):
        self.assertEqual(cost(Decimal(10), 5, 8000, "tou", "charger"), Decimal("4.48"))
        self.assertEqual(cost(Decimal(10), None, 8000, "flat", "charger"), Decimal("5.58"))
        self.assertIsNone(cost(Decimal(10), None, 0, "tou", "charger"))
        self.assertIsNone(cost(Decimal(10), 5, 0, "off", "charger"))
        self.assertEqual(cost(Decimal(10), 5, 8000, "tou"), Decimal("7.28"))

    def test_same_day_two_readings_and_balances(self):
        snap = self.snapshot()
        self.assertEqual((snap["balance"], snap["charger_balance"]), (14, 25))
        day = snap["calendar"]["2026-12-02"]
        self.assertEqual((day["power"]["total"], day["charger"]["total"]), (4.56, 7.56))
        self.assertEqual(snap["calendar"]["2026-12-01"]["charger"]["total"], 0)
        self.assertEqual(
            (snap["subtotal"], snap["coverage"], snap["electricity"]), (12.12, 2, 12.12)
        )
        self.assertEqual(snap["months"]["2026-11"]["charger"]["total"], 76)
        self.assertEqual(snap["months"]["2026-11"]["power"]["total"], 21)

    def test_local_mode_only_changes_its_own_estimates(self):
        self.store["charger_mode"] = "off"
        snap = self.snapshot()
        self.assertEqual((snap["subtotal"], snap["coverage"]), (4.56, 1))
        self.assertIsNone(snap["calendar"]["2026-12-02"]["charger"]["total"])
        self.assertEqual(snap["months"]["2026-11"]["charger"]["total"], 76)
        self.store["charger_mode"] = "flat"
        self.assertEqual(self.snapshot()["subtotal"], 15.72)

    def test_manual_correction_and_monthly_water(self):
        self.store["daily"]["2026-12-02/charger"] = daily_value(12, None, "manual")
        self.assertEqual(self.snapshot()["subtotal"], 16.56)
        self.store["manual"]["2026-12/charger"] = bill({"total": 10, "status": "due"}, TODAY)
        self.store["manual"]["2026-12/water"] = bill(
            {"total": 88, "status": "paid", "day": "2026-12-02"}, TODAY
        )
        s = self.snapshot()
        self.assertEqual((s["subtotal"], s["due"], s["electricity"]), (102.56, 10, 14.56))
        self.assertEqual(s["calendar"]["2026-12-02"]["charger"]["total"], 12)
        self.assertNotIn("water", s["calendar"]["2026-12-02"])

    def test_legacy_meter_and_history_follow_reassignment(self):
        self.store.pop("charger_grid")
        self.store.update(accounts={"power": "old", "water": "saved"}, auto_meter="old")
        self.store["manual"]["2026-10/power"] = bill({"total": 4, "status": "paid"}, TODAY)
        old = deepcopy(self.store["grid"])
        assign_meters(self.store, {"power": "new", "charger": "old"})
        self.assertEqual(self.store["charger_grid"], old)
        self.assertNotIn("grid", self.store)
        self.assertEqual(self.store["accounts"]["water"], "saved")
        self.assertEqual(self.store["manual"]["2026-10/power"]["total"], 4)
        self.assertEqual(self.store["charger_meter"], "old")
        assign_meters(self.store, {"power": "old", "charger": None})
        self.assertEqual(self.store["grid"], old)
        self.assertNotIn("charger_grid", self.store)

    def test_duplicate_rejected_before_any_changes(self):
        original = deepcopy(self.store)
        with self.assertRaises(DuplicateSourceError):
            assign_meters(self.store, {"power": "same", "charger": "same"})
        self.assertEqual(self.store, original)

    def test_grid_overrides_only_one_custom_source(self):
        self.store["bindings"] = {"power": {"qty": "one"}, "charger": {"total": "two"}}
        self.store["auto"] = {"2026-10/power": {}, "2026-10/charger": {}, "2026-10/water": {}}
        assign_meters(self.store, {"power": None, "charger": "ev"})
        self.assertEqual(self.store["bindings"], {"power": {"qty": "one"}})
        self.assertEqual(set(self.store["auto"]), {"2026-10/power", "2026-10/water"})
