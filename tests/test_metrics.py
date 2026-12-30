from decimal import Decimal

from marketlayers import Filing, calculate_metrics, gross_margin


def test_reported_profit_overrides_cost_and_signed_minority_loss():
    results = calculate_metrics(
        {
            "revenue": 100,
            "gross_profit": 40,
            "cost_of_revenue": 59,
            "operating_expenses": 10,
            "consolidated_net_income": 12,
            "noncontrolling_income": -1,
        }
    )
    assert results["gross_margin"] == Decimal(".4")
    assert gross_margin(100, 59) == Decimal(".41")
    assert gross_margin(0, 3) is None
    split = {"revenue": 100, "product_cost": 45}
    assert "gross_profit" not in calculate_metrics(split)
    assert calculate_metrics(split | {"service_cost": 12})["gross_profit"] == 43
    assert results["operating_margin"] == Decimal(".30")
    expenses = {
        "gross_profit": 40,
        "selling_general_administrative": 8,
        "research_and_development": 5,
    }
    assert calculate_metrics(expenses)["operating_income"] == 27
    assert (
        calculate_metrics(expenses | {"operating_expenses": 10})["operating_income"]
        == 30
    )
    no_sales = {"gross_profit": 50, "operating_expenses": 10, "costs_and_expenses": 60}
    assert calculate_metrics(no_sales)["operating_income"] == 40
    assert results["net_margin"] == Decimal(".13")


def test_operating_interest_and_mixed_investment_income():
    bank = calculate_metrics(
        {
            "net_interest_income": 55,
            "noninterest_income": 25,
            "operating_interest_expense": 20,
            "pretax_income": 35,
        }
    )
    assert bank["revenue"] == 80
    assert bank["ebit"] == 35
    subtotal = {"pretax_before_affiliates": 23, "interest_expense": 4}
    assert "ebit" not in calculate_metrics(subtotal)
    assert calculate_metrics(subtotal | {"equity_method_income": -2})["ebit"] == 25
    facts = {
        "continuing_income": 15,
        "income_tax": 5,
        "interest_expense": 7,
        "investment_income": 10,
        "depreciation": 3,
    }
    assert calculate_metrics(facts)["ebitda"] == 30
    assert calculate_metrics({**facts, "interest_income_expense_net": 4})["ebit"] == 16


def test_cash_spending_uses_one_total_and_preserves_negative_cash_flow():
    facts = {
        "operating_cash_flow": 10,
        "productive_asset_purchases": -15,
        "ppe_purchases": 12,
    }
    assert calculate_metrics(facts)["free_cash_flow"] == -5
    assert calculate_metrics(facts, capex=0)["free_cash_flow"] == 10
    assert "free_cash_flow" not in calculate_metrics({"operating_cash_flow": 10})
    parts = {"continuing_operating_cash_flow": 10, "ppe_purchases": 3}
    assert "operating_cash_flow" not in calculate_metrics(parts)
    parts["discontinued_operating_cash_flow"] = -2
    combined = calculate_metrics(parts)
    assert combined["operating_cash_flow"] == 8
    assert "free_cash_flow" not in combined
    assert calculate_metrics(parts, capex=4)["free_cash_flow"] == 4
    assert calculate_metrics(parts | facts)["operating_cash_flow"] == 10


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
    assert annual["total_debt"] == 45
    assert annual["net_debt"] == -12
    assert annual["debt_to_ebitda"] == 3
    assert "debt_to_ebitda" not in calculate_metrics(
        Filing("1", "2024-01-01", "2024-06-30", facts)
    )
    assert "total_debt" not in calculate_metrics({"debt_current": 3})
    assert "total_debt" not in calculate_metrics({"finance_leases": 7})
    overlap = calculate_metrics(
        {
            "short_term_borrowings": 8,
            "current_maturities": 6,
            "current_liabilities": 10,
            "debt_noncurrent": 30,
        }
    )
    assert "total_debt" not in overlap
    assert "total_debt" not in calculate_metrics({**facts, "current_liabilities": 9})
    invalid = calculate_metrics({**facts, "total_liabilities": 44, "total_assets": 100})
    assert not invalid.keys() & {"total_debt", "net_debt", "debt_to_assets"}


def test_debt_includes_only_the_leases_outside_reported_subtotals():
    facts = {
        "current_maturities_with_leases": 10,
        "debt_noncurrent": 20,
        "finance_leases": 5,
    }
    assert calculate_metrics({**facts, "current_finance_leases": 2}) == {
        "current_debt": 10,
        "long_term_debt": 23,
        "total_debt": 33,
    }
    assert calculate_metrics(facts) == {"current_debt": 10}
    assert (
        calculate_metrics({**facts, "noncurrent_debt_with_leases": 23})["total_debt"]
        == 33
    )


def test_unsplit_debt_counts_only_borrowings_outside_the_total():
    facts = {"current_maturities": 5, "debt_and_leases": 40}
    assert calculate_metrics(facts)["total_debt"] == 40
    assert calculate_metrics({**facts, "debt_current": 8})["total_debt"] == 43
    assert calculate_metrics(
        {"short_term_borrowings": 3, "long_term_borrowings": 40, "debt_noncurrent": 35}
    ) == {"current_debt": 8, "long_term_debt": 35, "total_debt": 43}
    assert calculate_metrics(
        {"debt_current": 8, "debt_noncurrent": 32, "finance_leases": 3}
    ) == {"total_debt": 43}


def test_reported_amounts_and_ratios_take_precedence():
    facts = {
        "total_debt": 42,
        "debt_current": 10,
        "debt_noncurrent": 31,
        "total_assets": 100,
        "debt_to_assets": "0.4",
        "net_debt": 37,
        "cash_and_equivalents": 6,
    }
    result = calculate_metrics(facts)
    assert result["total_debt"] == 42
    assert result["debt_to_assets"] == Decimal(".4")
    assert result["net_debt"] == 37
    inclusive = {
        "current_maturities_with_leases": 10,
        "current_finance_leases": 2,
        "noncurrent_debt_with_leases": 31,
        "debt_and_leases": 40,
    }
    for name in ("debt_current", "combined_current"):
        result = calculate_metrics({**inclusive, name: 10})
        assert result["current_debt"] == 10
        assert result["total_debt"] == 40
    assert calculate_metrics({**inclusive, "combined_current": 13})["total_debt"] == 43
    assert calculate_metrics({"net_debt": -2}) == {"net_debt": -2}


def test_pooled_shares_support_book_value_only():
    facts = {
        "consolidated_equity": 50,
        "noncontrolling_equity": 4,
        "preferred_equity": 6,
        "goodwill": 30,
        "other_intangibles": 20,
        "finite_intangibles": 15,
        "pooled_common_shares": 5,
        "closing_price": 4,
        "debt_noncurrent": 9,
        "cash_and_equivalents": 1,
    }
    pooled = calculate_metrics(facts)
    assert pooled["tangible_book_value_per_share"] == -2
    assert "market_cap" not in pooled
    priced = calculate_metrics({**facts, "common_shares": 5}, closing_price=3)
    assert priced["enterprise_value"] == 33


def test_dividend_order_and_missing_dividend_assumption():
    facts = {
        "parent_net_income": 25,
        "preferred_income_claim": 5,
        "dividends_paid": 26,
        "preferred_dividends_paid": 2,
        "common_dividends_declared": 18,
    }
    assert calculate_metrics(facts)["dividend_payout_ratio"] == Decimal("1.2")
    assert calculate_metrics({"common_income": 10})["dividend_payout_ratio"] == 0
    assert "dividend_payout_ratio" not in calculate_metrics({"common_income": 0})
