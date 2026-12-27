"""No network, no real accounts."""
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
import types
pkg = types.ModuleType("test_yh_provider")
pkg.__path__ = [sys.path[0]]
sys.modules[pkg.__name__] = pkg
from test_yh_provider.yuhang import yuhang_snapshot
from test_yh_provider.water import water_months
from test_yh_provider.ledger import overview


class YuhangTests(unittest.TestCase):
    def setUp(self):
        self.data = {"accounts": {"water": "001234"}}
        self.values = dict(bill_period="2026-10", bill_amount=14.25, bill_usage=5, bill_paid=True)
        self.coordinator = NS(data=self.values, account="001234", last_update_success=True)
        self.entries = [NS(data={"account": "001234"}, runtime_data=self.coordinator)]
        self.hass = NS(config_entries=NS(async_entries=lambda domain: self.entries))

    def sync(self):
        return yuhang_snapshot(self.hass, self.data, date(2026, 11, 28))

    def test_exact_match_and_explicit_binding(self):
        self.entries[0].data["account"] = "991234"
        self.assertIsNone(self.sync())
        self.entries[0].data["account"] = "001234"
        self.entries *= 2
        self.assertIsNone(self.sync())
        self.entries.pop()
        self.data["bindings"] = {"water": {}}
        self.assertIsNone(self.sync())

    def test_rollover_missing_fields_and_outage(self):
        self.assertEqual(self.sync()["water_state"], "ready")
        bills = self.data["yuhang"]["001234"]
        self.assertEqual(bills["2026-10"], dict(total=14.25, qty=5, status="paid", day=None))
        self.values.update(bill_period="2026-11", bill_amount=0, bill_usage=None, bill_paid=None)
        self.sync()
        self.assertEqual(len(self.data["yuhang"]["001234"]), 2)
        self.assertNotIn("water_cache", self.data)
        self.values["bill_amount"] = -1
        self.assertEqual(self.sync()["water_state"], "failed")
        self.coordinator.last_update_success = False
        self.assertEqual(self.sync()["water_state"], "failed")
        self.assertEqual(self.data["yuhang"]["001234"]["2026-11"]["total"], 0)

    def test_history_uses_standard_months_without_phantom_payment_or_day(self):
        self.sync()
        self.values["bill_history"] = [
            dict(self.values, bill_period="2026-08", reading_date=date(2026, 8, 2)),
            dict(self.values, bill_period="2026-06", bill_amount=0, bill_usage=0),
            dict(self.values, bill_period="2026-07", bill_amount=None),
        ]
        self.sync()
        store = dict(self.data, water_cache=self.data["yuhang"], auto={}, manual={}, bindings={})
        water = water_months(store)
        self.assertEqual(sorted(water), ["2026-06", "2026-08", "2026-10"])
        self.assertIsNone(water["2026-08"]["day"])
        self.assertEqual(water["2026-08"]["source"], "water_bill")
        self.assertFalse(overview(store, [], date(2026, 11, 28), water=water)["calendar"])
