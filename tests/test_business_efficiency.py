
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal

sys.path.insert(0, "pipeline")

from business_intelligence.efficiency import (
    analyze_business_efficiency,
    analyze_validated_business_efficiency,
)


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
        result = analyze_business_efficiency(self.billing, self.activity)
        self.assertEqual(result["overall"]["cloud_cost"], "550.00")
        self.assertEqual(result["overall"]["orders"], "400")
        self.assertEqual(result["overall"]["cost_per_order"], "1.38")

    def test_efficiency_change(self):
        result = analyze_business_efficiency(self.billing, self.activity)
        self.assertEqual(
            result["period_comparison"]["cost_per_order_change_pct"],
            "50.0",
        )

    def test_service_contributions(self):
        result = analyze_business_efficiency(self.billing, self.activity)
        self.assertEqual(len(result["service_contributions"]), 2)

    def test_service_contributions_exclude_unmatched_billing_dates(self):
        billing = self.billing + [
            {
                "date": "2026-11-05",
                "cost": "500",
                "service": "Unmatched Service",
            }
        ]

        result = analyze_business_efficiency(billing, self.activity)

        contributions = result["service_contributions"]
        total_contribution = sum(
            (Decimal(row["cloud_cost"]) for row in contributions),
            Decimal("0"),
        )

        self.assertEqual(total_contribution, Decimal("550.00"))
        self.assertNotIn(
            "Unmatched Service",
            {row["service"] for row in contributions},
        )    

    def test_same_service_name_from_different_providers_stays_separate(self):
        billing = [
            {"date": "2026-11-01", "cost": "100", "service": "Compute", "provider": "AWS"},
            {"date": "2026-11-01", "cost": "200", "service": "Compute", "provider": "Azure"},
        ]
        activity = [{"date": "2026-11-01", "orders": "100"}]

        result = analyze_business_efficiency(billing, activity)

        self.assertEqual(len(result["service_contributions"]), 2)
        self.assertEqual(
            {row["provider"] for row in result["service_contributions"]},
            {"AWS", "Azure"},
        )

    def make_finops_result(self, services=None, excluded=None):
        dates = [date(2026, 11, 1) + timedelta(days=i) for i in range(4)]
        services = services or [
            {"provider": "AWS", "service": "Compute"},
            {"provider": "AWS", "service": "Storage"},
        ]

        metrics = []
        daily_ids = []

        for service_index, service in enumerate(services):
            for day_index, day in enumerate(dates):
                metric_id = (
                    f"metric.cloud.current.service{service_index}.day."
                    f"{day.isoformat()}"
                )
                daily_ids.append(metric_id)

                metrics.append({
                    "id": metric_id,
                    "name": f"{service['service']} observed daily billed cost",
                    "value": Decimal("100") + Decimal(service_index * 10 + day_index * 10),
                    "unit": "currency",
                    "currency": "USD",
                    "quality_status": "valid",
                    "dimensions": {
                        "scope": "cloud",
                        "provider": service["provider"],
                        "service": service["service"],
                        "date": day.isoformat(),
                    },
                    "period": {
                        "start": day.isoformat(),
                        "end": (day + timedelta(days=1)).isoformat(),
                        "timezone": "UTC",
                    },
                })

        return {
            "metrics": metrics,
            "extensions": {
                "finops_lite": {
                    "billing": {
                        "current": {"services": services},
                        "daily_observation_metric_ids": daily_ids,
                        "excluded_daily_series": excluded or [],
                    }
                }
            },
        }

    def make_activity(self):
        return [
            {
                "date": (date(2026, 11, 1) + timedelta(days=i)).isoformat(),
                "orders": "100",
            }
            for i in range(4)
        ]

    def test_validated_adapter_calculates_cost_per_order(self):
        result = analyze_validated_business_efficiency(
            self.make_finops_result(),
            self.make_activity(),
        )

        self.assertEqual(result["matched_days"], 4)
        self.assertEqual(result["overall"]["orders"], "400")
        self.assertEqual(result["currency"], "USD")
        self.assertEqual(len(result["service_contributions"]), 2)

    def test_validated_adapter_rejects_excluded_services(self):
        result = self.make_finops_result(
            excluded=[{
                "provider": "AWS",
                "service": "Storage",
                "reason": "Incomplete daily records",
            }]
        )

        with self.assertRaisesRegex(ValueError, "excluded"):
            analyze_validated_business_efficiency(result, self.make_activity())

    def test_validated_adapter_rejects_missing_service_observations(self):
        result = self.make_finops_result()
        result["extensions"]["finops_lite"]["billing"]["daily_observation_metric_ids"].pop()

        with self.assertRaisesRegex(ValueError, "daily observation date coverage"):
            analyze_validated_business_efficiency(result, self.make_activity())

    def test_validated_adapter_rejects_activity_date_mismatch(self):
        activity = self.make_activity()
        activity.pop()

        with self.assertRaisesRegex(ValueError, "exactly match"):
            analyze_validated_business_efficiency(
                self.make_finops_result(),
                activity,
            )

    def test_validated_adapter_keeps_same_service_names_separate(self):
        services = [
            {"provider": "AWS", "service": "Compute"},
            {"provider": "Azure", "service": "Compute"},
        ]

        result = analyze_validated_business_efficiency(
            self.make_finops_result(services=services),
            self.make_activity(),
        )

        self.assertEqual(len(result["service_contributions"]), 2)
        self.assertEqual(
            {row["provider"] for row in result["service_contributions"]},
            {"AWS", "Azure"},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
