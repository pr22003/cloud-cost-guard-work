import sys
import unittest

sys.path.insert(0, "pipeline")

from business_intelligence.efficiency import analyze_business_efficiency


class TestBusinessEfficiency(unittest.TestCase):

    def setUp(self):
        self.billing = [
            {"date": "2026-11-01", "cost": "100", "service": "Compute"},
            {"date": "2026-11-02", "cost": "120", "service": "Storage"},
            {"date": "2026-11-03", "cost": "150", "service": "Compute"},
            {"date": "2026-11-04", "cost": "180", "service": "Storage"},
        ]

        self.activity = [
            {"date": "2026-11-01", "orders": "100"},
            {"date": "2026-11-02", "orders": "100"},
            {"date": "2026-11-03", "orders": "100"},
            {"date": "2026-11-04", "orders": "100"},
        ]

    def test_overall_cost_per_order(self):
        result = analyze_business_efficiency(
            self.billing, self.activity
        )
        self.assertEqual(result["overall"]["cloud_cost"], "550.00")
        self.assertEqual(result["overall"]["orders"], "400")
        self.assertEqual(result["overall"]["cost_per_order"], "1.38")

    def test_efficiency_change(self):
        result = analyze_business_efficiency(
            self.billing, self.activity
        )
        self.assertEqual(
            result["period_comparison"]["cost_per_order_change_pct"],
            "50.0"
        )

    def test_service_contributions(self):
        result = analyze_business_efficiency(
            self.billing, self.activity
        )
        self.assertEqual(len(result["service_contributions"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
