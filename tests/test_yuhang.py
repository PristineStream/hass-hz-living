"""No network, no real accounts."""
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from water import yuhang_snapshot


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

    def test_history_preserves_current_and_skips_invalid_records(self):
        from water import import_yuhang_history
        self.sync()
        def row(month, amount="5.70元", **extra):
            return dict(zdyf=month, hjje=amount, ysl="2吨", xzbz="交清", **extra)
        items = [row("2026-10"), row("2026-09", address="private"), row("2026-09"),
                 row("2026-08", "0元"), row("2026-07"), row("2026-07", "3.40元"),
                 row("2026-06", hh="991234"), row("2026-05", "-1"), row("2027-01")]
        def run():
            return import_yuhang_history(self.data, "001234", items, date(2026, 11, 28))
        self.assertEqual(run(), dict(provider="yuhang", records=9, months=3, added=2,
                                     updated=0, date_columns=[], readings=0, payments=0, first="2026-08", latest="2026-10"))
        self.assertEqual(run()["added"], 0)
        bills = self.data["yuhang"]["001234"]
        self.assertEqual(bills["2026-10"]["total"], 14.25)
        self.assertEqual(bills["2026-09"], dict(total=5.7, qty=2, status="paid", day=None))
        self.assertNotIn("private", repr(bills))
        self.data["accounts"]["water"] = "991234"
        with self.assertRaises(ValueError):
            run()

    def test_enrich_existing_without_treating_posting_as_payment(self):
        from water import import_yuhang_history
        self.sync()
        row = dict(zdyf="2026-10", hjje="14.25元", ysl="5吨", xzbz="交清",
                   bccb="2026-10-02", xzrq="2026-10-06")
        def run(**extra):
            return import_yuhang_history(self.data, "001234", [dict(row, **extra)], date(2026, 11, 28))
        self.assertEqual(run()["updated"], 1)
        self.assertEqual(run()["updated"], 0)
        self.assertEqual(run(payDate="2026-12-01")["payments"], 0)
        self.assertEqual(run(jfrq="2026-10-20", jfsj="2026-10-18")["payments"], 0)
        self.assertEqual(run(hjje="15", jfrq="2026-11-02")["updated"], 0)
        self.assertEqual(run(jfrq="2026-11-02")["updated"], 1)
        self.sync()
        old = self.data["yuhang"]["001234"]["2026-10"]
        self.assertEqual(old["day"], "2026-11-02")
        self.assertEqual(old["reading_day"], "2026-10-02")
