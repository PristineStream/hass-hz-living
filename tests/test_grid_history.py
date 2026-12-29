"""Retain observed days after they leave the public State Grid graph."""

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
DAILY = "recent_30_daily_ele_list"
MONTHLY = "recent_12_monthly_ele_list"


def reading(day, qty, valley):
    return {"day": day, "ele": qty, "p_ele": qty - valley, "v_ele": valley, "address": "private"}


class GridHistoryTest(unittest.TestCase):
    def setUp(self):
        self.store = {"manual": {}, "auto": {}, "bindings": {}}
        self.november = [reading(f"202611{d:02d}", 2, 1) for d in range(1, 31)]
        self.values = {
            DAILY: self.november[14:] + [reading(f"202612{d:02d}", 0, 0) for d in range(1, 15)],
            MONTHLY: [{"month": "202611", "cost": 27.02, "ele": 60}],
        }

    def test_rolling_graph_preserves_prior_snapshots_without_doubling(self):
        update_grid(self.store, {DAILY: self.november}, date(2026, 12, 1), "charger")
        update_grid(self.store, self.values, TODAY, "charger")
        days, months = project_grid(self.store, "charger")
        nov = [row for d, row in days.items() if d.startswith("2026-11")]
        self.assertEqual(len(nov), 30)
        self.assertEqual(sum(Decimal(str(v["total"])) for v in nov), Decimal("26.88"))
        self.assertEqual(months["2026-11"]["total"], 27.02)
        self.assertEqual(months["2026-11"]["source"], "grid")
        self.assertNotIn("private", str(self.store))

    def test_new_install_never_invents_days_from_a_monthly_statement(self):
        self.values[MONTHLY][0]["daily_ele"] = [{"day": "20261101", "dayElePq": 3}]
        update_grid(self.store, self.values, TODAY)
        days, months = project_grid(self.store)
        self.assertNotIn("2026-11-01", days)
        self.assertEqual(len(days), 30)
        self.assertEqual(months["2026-11"]["total"], 27.02)

    def test_valid_zero_invalid_days_and_future_readings(self):
        rows = [
            reading("20261101", 0, 0), reading("20261131", 9, 0),
            {"day": "20261102", "ele": None}, None, reading("20261216", 10, 1),
        ]
        update_grid(self.store, {DAILY: rows}, TODAY)
        days, _ = project_grid(self.store)
        self.assertEqual(set(days), {"2026-11-01"})
        self.assertEqual(days["2026-11-01"]["total"], 0)

    def test_cache_survives_missing_provider_and_late_graph_revisions(self):
        update_grid(self.store, self.values, TODAY)
        self.values[DAILY][0] = reading("20261115", 5, 4)
        update_grid(self.store, self.values, TODAY)
        previous = deepcopy(self.store)
        update_grid(self.store, {}, TODAY)
        days, _ = project_grid(self.store)
        self.assertEqual(days["2026-11-15"]["qty"], 5)
        self.assertEqual(self.store, previous)

    def test_previous_version_history_survives_a_shorter_window(self):
        self.store["grid"] = {
            "days": {"2026-10-01": {"qty": 4, "peak": 2, "valley": 2}},
            "months": {}, "bases": {},
        }
        update_grid(self.store, self.values, TODAY)
        days, _ = project_grid(self.store)
        self.assertEqual(days["2026-10-01"]["total"], 1.71)

    def test_manual_daily_input_still_wins_after_refresh(self):
        self.store["daily"] = {"2026-11-15/power": daily_value(5, None, "manual")}
        update_grid(self.store, self.values, TODAY)
        snap = overview(self.store, [], TODAY, project_grid(self.store))
        entry = snap["calendar"]["2026-11-15"]["power"]
        self.assertEqual((entry.get("qty"), entry["total"], entry["source"]), (2, 5, "manual"))
        self.assertEqual(snap["months"]["2026-11"]["power"]["total"], 27.02)
