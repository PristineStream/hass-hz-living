import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hz_living"))
from ledger import amount, bill, overview, project, source_values

today = date(2026, 12, 15)


def row(d, q):
    return {"date": d, "usage": q}


class LedgerTest(unittest.TestCase):
    def test_tiers_and_reset(self):
        daily, months = project(
            [
                row("2025-12-01", 275),
                row("2025-12-02", 2),
                row("2025-12-03", 1004),
                row("2026-01-01", 1),
            ],
            today,
        )
        self.assertEqual(daily["2025-12-02"]["total"], 6.82)
        self.assertEqual(daily["2025-12-03"]["total"], 3735.81)
        self.assertEqual(months["2026-01"]["annual"], 1)
        self.assertEqual(months["2026-01"]["total"], 3.1)

    def test_gap_and_duplicate(self):
        daily, months = project(
            [
                row("2026-12-01", None),
                row("2026-12-02", 0),
                row("2026-12-03", 30.37),
                row("2026-12-03", 30.37),
                row("2026-12-15", 1),
            ],
            today,
        )
        self.assertEqual(len(daily), 2)
        self.assertEqual(months["2026-12"]["total"], 94.15)
        self.assertEqual(months["2026-12"]["expected"], 14)

    def test_manual_override_and_cross_month(self):
        store = {"manual": {}, "auto": {}, "bindings": {}}
        self.assertIsNone(overview(store, [], today)["subtotal"])
        store["manual"]["2026-12/gas"] = bill(
            {"total": 20, "status": "paid", "day": "2026-12-15"}, today
        )
        store["manual"]["2026-11/water"] = bill(
            {"total": 10, "status": "due", "day": "2026-12-16"}, today
        )
        store["auto"]["2026-12/power"] = {"total": 5, "qty": 8, "status": "unknown"}
        d = overview(store, [row("2026-12-01", 8)], today)
        self.assertEqual((d["subtotal"], d["coverage"], d["due"]), (25, 2, 10))
        self.assertEqual(d["months"]["2026-12"]["gas"]["qty"], 8)
        self.assertEqual(d["gas"]["2026-12"]["total"], 24.8)

    def test_invalid(self):
        for v in (None, -1, "NaN", "inf", "unknown"):
            with self.assertRaises(ValueError):
                amount(v)
        with self.assertRaises(ValueError):
            bill({"total": 1, "status": "paid", "day": "2026-12-16"}, today)

    def test_entity(self):
        s = {"p": "202611", "t": "0", "q": "unavailable"}
        m, it = source_values({"period": "p", "total": "t", "qty": "q"}, s.get, today)
        self.assertEqual((m, it["total"], it["qty"]), ("2026-11", 0, None))
        with self.assertRaises(ValueError):
            source_values({"period": "q", "total": "t"}, s.get, today)
