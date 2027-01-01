from decimal import Decimal

from marketlayers import Filing, calculate_metrics, gross_margin


def test_gross_profit_uses_reported_then_total_then_available_costs():
    sales = {"revenue": 100}
    assert "gross_profit" not in calculate_metrics(sales)
    assert calculate_metrics(sales | {"product_cost": 0})["gross_profit"] == 100
    split = sales | {"product_cost": 45}
    assert calculate_metrics(split)["gross_profit"] == 55
    assert calculate_metrics(split | {"service_cost": 12})["gross_profit"] == 43
    total = split | {"cost_of_revenue": 59}
    assert calculate_metrics(total)["gross_profit"] == 41
    assert calculate_metrics(total | {"gross_profit": 40})["gross_margin"] == Decimal(
        ".4"
    )
    assert gross_margin(0, 3) is None


def test_da_prefers_reported_totals_and_counts_depletion_once():
    key = "depreciation_and_amortization"
    pair = {"depreciation_and_depletion": 30}
    assert calculate_metrics(pair)[key] == 30
    assert calculate_metrics(pair | {"depreciation": 20})[key] == 30
    assert calculate_metrics(pair | {"intangible_amortization": 4})[key] == 34
    other = {"depletion_and_amortization": 14}
    assert calculate_metrics(other | {"depreciation": 20})[key] == 34
    assert calculate_metrics(pair | other)[key] == 30
    assert calculate_metrics(pair | {"cash_flow_da": 24})[key] == 24


def test_debt_counts_maturities_once_and_limits_leverage_to_annual_periods():
    facts = {
        "debt_current": 10,
        "current_maturities": 3,
        "short_term_borrowings": 7,
        "debt_noncurrent": 30,
        "finance_leases": 5,
        "cash_including_restricted": 60,
        "restricted_cash": 3,
        "ebitda": 15,
    }
    annual = calculate_metrics(Filing("1", "2024-01-01", "2024-12-31", facts))
    assert annual["current_debt"] == 10
    assert annual["long_term_debt"] == 30
    assert annual["total_debt"] == 45
    unclassified = calculate_metrics(
        {
            "loans_payable": 20,
            "secured_debt": 30,
            "notes_payable": 14,
            "unsecured_notes": 6,
        }
    )
    assert unclassified["total_debt"] == 70
    assert "current_debt" not in unclassified and "long_term_debt" not in unclassified
    assert "total_debt" not in calculate_metrics({})
    assert calculate_metrics({"finance_leases": 0})["total_debt"] == 0
    assert calculate_metrics({"current_finance_leases": 0})["current_debt"] == 0
    current = {"combined_current": 10, "current_maturities_with_leases": 11}
    long = {
        "combined_noncurrent": 80,
        "debt_noncurrent": 80,
        "other_noncurrent_leases": 1,
    }
    assert calculate_metrics(current)["current_debt"] == 10
    assert calculate_metrics(long)["long_term_debt"] == 80
    assert annual["net_debt"] == -12
    assert annual["debt_to_ebitda"] == 3
    assert "debt_to_ebitda" not in calculate_metrics(
        Filing("1", "2024-01-01", "2024-06-30", facts)
    )


def test_free_cash_flow_uses_signed_flows_and_available_spending_once():
    split = {
        "continuing_operating_cash_flow": 100,
        "discontinued_operating_cash_flow": -10,
    }
    assert "free_cash_flow" not in calculate_metrics(split)
    partial = split | {"capital_improvements": -15}
    assert calculate_metrics(partial)["free_cash_flow"] == 75
    total = partial | {"operating_cash_flow": 95, "ppe_purchases": 25}
    assert calculate_metrics(total)["free_cash_flow"] == 70
    assert calculate_metrics(total | {"free_cash_flow": 68})["free_cash_flow"] == 68
