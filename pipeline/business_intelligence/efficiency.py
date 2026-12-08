
"""Cloud cost versus business activity analytics.

The validated adapter consumes FinOps Lite daily observation metrics.
It deliberately rejects incomplete service coverage rather than silently
understating total cloud cost.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")


def parse_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        raise ValueError(f"Invalid ISO date: {value!r}") from None


def parse_decimal(value, field):
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError, ValueError):
        raise ValueError(
            f"Invalid numeric value for {field}: {value!r}"
        ) from None

    if not result.is_finite():
        raise ValueError(f"{field} must be finite.")

    return result


def money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def percentage(value):
    return str(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def period_metrics(cost, orders):
    return {
        "cloud_cost": money(cost),
        "orders": str(orders),
        "cost_per_order": money(cost / orders) if orders > 0 else None,
    }


def analyze_business_efficiency(billing_rows, activity_rows, currency="USD"):
    """Calculate descriptive cost-per-order metrics from daily rows.

    Billing rows: date, cost, service, optional provider
    Activity rows: date, orders

    This calculation helper is not the production billing adapter.
    Use analyze_validated_business_efficiency() for FinOps Lite output.
    """

    if not billing_rows or not activity_rows:
        raise ValueError("Both billing and activity datasets are required.")

    daily_cost = defaultdict(Decimal)
    daily_orders = defaultdict(Decimal)
    service_costs = defaultdict(Decimal)

    for row in billing_rows:
        if not isinstance(row, dict):
            raise ValueError("Every billing row must be a dictionary.")

        day = parse_date(row.get("date"))
        cost = parse_decimal(row.get("cost"), "cost")
        service = str(row.get("service") or "Unspecified").strip()
        provider = str(row.get("provider") or "Unspecified").strip()

        if not service:
            service = "Unspecified"
        if not provider:
            provider = "Unspecified"

        daily_cost[day] += cost
        service_costs[(provider, service)] += cost

    for row in activity_rows:
        if not isinstance(row, dict):
            raise ValueError("Every activity row must be a dictionary.")

        day = parse_date(row.get("date"))
        orders = parse_decimal(row.get("orders"), "orders")

        if orders < 0 or orders != orders.to_integral_value():
            raise ValueError("Orders must be a non-negative whole number.")

        daily_orders[day] += orders

    matched_dates = sorted(set(daily_cost) & set(daily_orders))

    if not matched_dates:
        raise ValueError("No matching dates exist between the datasets.")

    matched_cost = sum(
        (daily_cost[day] for day in matched_dates), Decimal(0)
    )
    matched_orders = sum(
        (daily_orders[day] for day in matched_dates), Decimal(0)
    )

    if matched_cost <= 0 or matched_orders <= 0:
        raise ValueError("Matched net cost and total orders must be positive.")

    daily_metrics = [
        {
            "date": day.isoformat(),
            **period_metrics(daily_cost[day], daily_orders[day]),
        }
        for day in matched_dates
    ]

    midpoint = (len(matched_dates) + 1) // 2
    first_dates = matched_dates[:midpoint]
    second_dates = matched_dates[midpoint:]

    first_cost = sum(
        (daily_cost[day] for day in first_dates), Decimal(0)
    )
    first_orders = sum(
        (daily_orders[day] for day in first_dates), Decimal(0)
    )
    second_cost = sum(
        (daily_cost[day] for day in second_dates), Decimal(0)
    )
    second_orders = sum(
        (daily_orders[day] for day in second_dates), Decimal(0)
    )

    first_efficiency = first_cost / first_orders if first_orders else None
    second_efficiency = second_cost / second_orders if second_orders else None

    efficiency_change = None
    if (
        first_efficiency is not None
        and second_efficiency is not None
        and first_efficiency > 0
    ):
        efficiency_change = percentage(
            (second_efficiency - first_efficiency)
            / first_efficiency * Decimal(100)
        )

    if efficiency_change is None:
        interpretation = "Insufficient data for a two-period comparison."
    elif Decimal(efficiency_change) > 0:
        interpretation = "Cost per order increased in the second period."
    elif Decimal(efficiency_change) < 0:
        interpretation = "Cost per order decreased in the second period."
    else:
        interpretation = "Cost per order was unchanged between periods."

    matched_service_costs = defaultdict(Decimal)

    for row in billing_rows:
        day = parse_date(row.get("date"))
        if day not in matched_dates:
            continue

        provider = str(row.get("provider") or "Unspecified").strip()
        service = str(row.get("service") or "Unspecified").strip()
        cost = parse_decimal(row.get("cost"), "cost")

        matched_service_costs[(provider, service)] += cost

    service_contributions = [
        {
            "provider": provider,
            "service": service,
            "cloud_cost": money(cost),
            "share_of_matched_net_cost_pct": percentage(
                cost / matched_cost * Decimal(100)
            ),
        }
        for (provider, service), cost in sorted(
            matched_service_costs.items(),
            key=lambda item: (
                -item[1],
                item[0][0].casefold(),
                item[0][1].casefold(),
            ),
        )
    ]

    warnings = []

    if set(daily_cost) != set(daily_orders):
        warnings.append(
            "Billing and activity datasets cover different dates. "
            "Only matching dates are included."
        )

    if len(matched_dates) < 4:
        warnings.append(
            "Fewer than four matched days are available. "
            "The period comparison may be limited."
        )

    return {
        "analysis": "cloud_cost_vs_business_activity",
        "currency": currency,
        "matched_days": len(matched_dates),
        "date_range": {
            "start": matched_dates[0].isoformat(),
            "end": matched_dates[-1].isoformat(),
        },
        "overall": period_metrics(matched_cost, matched_orders),
        "period_comparison": {
            "first_period": period_metrics(first_cost, first_orders),
            "second_period": period_metrics(second_cost, second_orders),
            "cost_per_order_change_pct": efficiency_change,
            "interpretation": interpretation,
        },
        "daily_metrics": daily_metrics,
        "service_contributions": service_contributions,
        "warnings": warnings,
        "methodology": (
            "Daily cloud costs are matched with daily orders by date. "
            "Matched dates are split chronologically into two periods. "
            "This is descriptive analysis, not causal attribution."
        ),
    }


def analyze_validated_business_efficiency(finops_result, activity_rows):
    """Analyze activity against complete FinOps Lite daily observations.

    The adapter rejects excluded services, incomplete daily observations,
    inconsistent currencies, invalid metrics, and mismatched date coverage.
    It never uses charge-start-date summaries as daily usage.
    """

    if not isinstance(finops_result, dict):
        raise ValueError("FinOps Lite result must be a dictionary.")

    if not isinstance(activity_rows, list) or not activity_rows:
        raise ValueError("Business activity rows are required.")

    metrics = finops_result.get("metrics")
    extensions = finops_result.get("extensions", {})
    billing = (
        extensions.get("finops_lite", {})
        .get("billing", {})
    )
    current = billing.get("current")

    if not isinstance(metrics, list) or not isinstance(current, dict):
        raise ValueError("Validated FinOps Lite billing data is missing.")

    services = current.get("services")
    daily_ids = billing.get("daily_observation_metric_ids")
    excluded = billing.get("excluded_daily_series", [])

    if not isinstance(services, list) or not services:
        raise ValueError("FinOps Lite service inventory is missing.")

    if not isinstance(daily_ids, list) or not daily_ids:
        raise ValueError("No validated daily billing observations are available.")

    if excluded:
        raise ValueError(
            "Daily analysis is unavailable because one or more billing "
            "services were excluded from daily observations."
        )

    metric_by_id = {}
    for metric in metrics:
        if not isinstance(metric, dict):
            raise ValueError("Invalid metric object in FinOps Lite result.")

        metric_id = metric.get("id")
        if not metric_id or metric_id in metric_by_id:
            raise ValueError("Missing or duplicate metric ID.")

        metric_by_id[metric_id] = metric

    if len(set(daily_ids)) != len(daily_ids):
        raise ValueError("Duplicate daily observation metric IDs.")

    daily_metrics = {}
    for metric_id in daily_ids:
        metric = metric_by_id.get(metric_id)

        if metric is None:
            raise ValueError(
                f"Daily observation metric is missing: {metric_id}"
            )

        dimensions = metric.get("dimensions", {})
        period = metric.get("period", {})

        if (
            metric.get("quality_status") != "valid"
            or metric.get("unit") != "currency"
            or not metric.get("currency")
        ):
            raise ValueError("Daily billing metric is not valid currency data.")

        provider = dimensions.get("provider")
        service = dimensions.get("service")
        value_date = dimensions.get("date")

        if not provider or not service or not value_date:
            raise ValueError("Daily metric is missing service/date dimensions.")

        day = parse_date(value_date)

        if (
            period.get("timezone") != "UTC"
            or period.get("start") != day.isoformat()
            or period.get("end") != (day + timedelta(days=1)).isoformat()
        ):
            raise ValueError("Daily metric does not represent one full UTC day.")

        value = parse_decimal(metric.get("value"), "daily billing cost")
        if value < 0:
            raise ValueError("Daily billing cost cannot be negative.")

        key = (provider, service)
        if key not in daily_metrics:
            daily_metrics[key] = {}

        if day in daily_metrics[key]:
            raise ValueError("Duplicate daily observation for a service/date.")

        daily_metrics[key][day] = value

    expected_services = set()
    for service in services:
        if not isinstance(service, dict):
            raise ValueError("Invalid service inventory entry.")

        provider = service.get("provider")
        name = service.get("service")

        if not provider or not name:
            raise ValueError("Service inventory entry is missing its identity.")

        key = (provider, name)
        if key in expected_services:
            raise ValueError("Duplicate provider/service inventory entry.")

        expected_services.add(key)

    if set(daily_metrics) != expected_services:
        raise ValueError(
            "Daily observations do not cover the complete service inventory."
        )

    reference_dates = None
    currency = None
    service_rows = []

    for key in sorted(expected_services):
        observations = daily_metrics[key]
        dates = set(observations)

        if not dates:
            raise ValueError("A service has no daily billing observations.")

        if reference_dates is None:
            reference_dates = dates
        elif dates != reference_dates:
            raise ValueError(
                "Services have different daily observation date coverage."
            )

        ordered_dates = sorted(dates)
        if any(
            current_day != previous_day + timedelta(days=1)
            for previous_day, current_day in zip(
                ordered_dates, ordered_dates[1:]
            )
        ):
            raise ValueError("Daily billing observations contain date gaps.")

        for metric_id in daily_ids:
            metric = metric_by_id[metric_id]
            dimensions = metric["dimensions"]
            if (dimensions["provider"], dimensions["service"]) == key:
                metric_currency = metric["currency"]
                if currency is None:
                    currency = metric_currency
                elif metric_currency != currency:
                    raise ValueError("Billing metrics use multiple currencies.")

        for day, cost in observations.items():
            service_rows.append({
                "date": day.isoformat(),
                "provider": key[0],
                "service": key[1],
                "cost": str(cost),
            })

    activity_by_date = defaultdict(Decimal)
    for row in activity_rows:
        if not isinstance(row, dict):
            raise ValueError("Every activity row must be a dictionary.")

        day = parse_date(row.get("date"))
        orders = parse_decimal(row.get("orders"), "orders")

        if orders < 0 or orders != orders.to_integral_value():
            raise ValueError("Orders must be a non-negative whole number.")

        activity_by_date[day] += orders

    if set(activity_by_date) != reference_dates:
        raise ValueError(
            "Business activity dates must exactly match validated billing dates."
        )

    billing_rows = [
        row
        for row in service_rows
    ]
    activity = [
        {"date": day.isoformat(), "orders": str(orders)}
        for day, orders in sorted(activity_by_date.items())
    ]

    return analyze_business_efficiency(
        billing_rows,
        activity,
        currency=currency,
    )
