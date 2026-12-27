import json
import sys
import types
import unittest
from datetime import date
from pathlib import Path

# Import the pure provider adapter without loading Home Assistant.
package = types.ModuleType("living_test")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/hz_living")]
sys.modules[package.__name__] = package
from living_test.ledger import overview
from living_test.towngas import project_towngas

TODAY = date(2026, 4, 2)
DAY = {"date": "2026-04-02", "gas_usage_m3": 2, "unit_price_cny_per_m3": 3.72,
       "end_reading_m3": 100, "address": "private"}
BILL = {"yrMonth": "202604", "amount": 6.5, "gas_usage_m3": 1.8,
        "fee_type": "G", "status": "paid", "meter_number": "private"}


class TownGasTest(unittest.TestCase):
    def setUp(self):
        self.store = {"auto": {}, "manual": {}, "bindings": {}}
        self.cache = {}
        self.warnings = []

    def snapshot(self, days, bills):
        gas = project_towngas(self.cache, days, bills, TODAY, self.warnings)
        return overview(self.store, [], TODAY, towngas=gas)

    def test_today_is_provisional_and_idempotent(self):
        self.snapshot([DAY], [])
        snap = self.snapshot([DAY, dict(DAY, gas_usage_m3=3)], [])
        self.assertEqual(snap["subtotal"], 11.16)
        self.assertEqual(snap["days"][DAY["date"]]["reading"], 100)
        self.assertEqual(snap["gas"]["2026-04"]["count"], 1)

    def test_bill_over_estimate_manual_over_bill(self):
        snap = self.snapshot([DAY], [BILL, BILL, dict(BILL, fee_type="W", amount=80)])
        self.assertEqual(snap["subtotal"], 6.5)
        self.assertEqual(snap["months"]["2026-04"]["gas"]["source"], "towngas")
        self.assertEqual(snap["calendar"][DAY["date"]]["gas"]["total"], 7.44)
        self.assertNotIn("private", json.dumps([self.cache, snap]))
        self.store["manual"]["2026-04/gas"] = dict(total=9, source="manual", status="unknown")
        self.assertEqual(self.snapshot([], [])["subtotal"], 9)

    def test_missing_stale_and_invalid(self):
        self.snapshot([DAY], [BILL])
        snap = self.snapshot([None, dict(DAY, date="2026-04-03")],
                             [dict(BILL, amount="NaN"), dict(BILL, yrMonth="202605")])
        self.assertEqual(snap["subtotal"], 6.5)
        self.assertEqual(len(self.warnings), 2)
        self.assertNotIn("2026-05", snap["months"])
        self.cache = {}
        self.assertIsNone(self.snapshot(None, None)["subtotal"])

    def test_no_partial_cost_for_missing_price(self):
        zero = dict(DAY, date="2026-04-01", gas_usage_m3=0)
        self.assertEqual(self.snapshot([zero], [])["subtotal"], 0)
        snap = self.snapshot([dict(DAY, unit_price_cny_per_m3=None)], [])
        self.assertIsNone(snap["subtotal"])

    def test_reading_is_not_payment_or_late_fee(self):
        bill = dict(BILL, curr_record_date="2026-04-01", late_fee_date="2026-05-01")
        row = self.snapshot([], [bill])["months"]["2026-04"]["gas"]
        self.assertEqual(row["reading_day"], "2026-04-01")
        self.assertIsNone(row["day"])
        self.assertNotIn("reading_day", self.snapshot([], [dict(bill, curr_record_date="2027-01-01")])
                         ["months"]["2026-04"]["gas"])
