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
    assert results["operating_margin"] == Decimal(".30")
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
    invalid = calculate_metrics({**facts, "total_liabilities": 44, "total_assets": 100})
    assert not invalid.keys() & {"total_debt", "net_debt", "debt_to_assets"}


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
