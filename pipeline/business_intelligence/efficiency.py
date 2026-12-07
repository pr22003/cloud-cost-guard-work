"""Cloud cost versus business activity analytics."""

from collections import defaultdict
from datetime import date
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
        raise ValueError(f"Invalid numeric value for {field}: {value!r}") from None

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
    """
    Compare daily cloud billing costs with daily business orders.

    Billing columns: date, cost, service
    Activity columns: date, orders

    Only dates present in both datasets are compared.
    """

    if not billing_rows or not activity_rows:
        raise ValueError("Both billing and activity datasets are required.")

    daily_cost = defaultdict(Decimal)
    daily_orders = defaultdict(Decimal)
    billing_records = []

    for row in billing_rows:
        if not isinstance(row, dict):
            raise ValueError("Every billing row must be a dictionary.")

        day = parse_date(row.get("date"))
        cost = parse_decimal(row.get("cost"), "cost")
        service = str(row.get("service") or "Unspecified").strip() or "Unspecified"

        daily_cost[day] += cost
        billing_records.append((day, service, cost))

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

    matched_cost = sum((daily_cost[d] for d in matched_dates), Decimal(0))
    matched_orders = sum((daily_orders[d] for d in matched_dates), Decimal(0))

    if matched_cost <= 0 or matched_orders <= 0:
        raise ValueError("Matched net cost and total orders must be positive.")

    matched_set = set(matched_dates)
    service_costs = defaultdict(Decimal)

    for day, service, cost in billing_records:
        if day in matched_set:
            service_costs[service] += cost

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

    first_cost = sum((daily_cost[d] for d in first_dates), Decimal(0))
    first_orders = sum((daily_orders[d] for d in first_dates), Decimal(0))
    second_cost = sum((daily_cost[d] for d in second_dates), Decimal(0))
    second_orders = sum((daily_orders[d] for d in second_dates), Decimal(0))

    first_efficiency = first_cost / first_orders if first_orders else None
    second_efficiency = second_cost / second_orders if second_orders else None

    efficiency_change = None
    if first_efficiency is not None and second_efficiency is not None and first_efficiency > 0:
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

    service_contributions = [
        {
            "service": service,
            "cloud_cost": money(cost),
            "share_of_matched_net_cost_pct": percentage(
                cost / matched_cost * Decimal(100)
            ),
        }
        for service, cost in sorted(
            service_costs.items(),
            key=lambda item: (-item[1], item[0].casefold()),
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
