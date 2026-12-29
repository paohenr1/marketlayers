from decimal import Decimal

import pytest

from marketlayers import calculate_metrics, gross_margin


@pytest.mark.parametrize(
    "revenue, cost, reported",
    [
        pytest.param(391_035, 210_352, "46.2%", id="apple-2024-10k"),
        pytest.param(60_922, 16_621, "72.7%", id="nvidia-2024-10k"),
    ],
)
def test_gross_margin_matches_annual_report(revenue, cost, reported):
    assert f"{gross_margin(revenue, cost):.1%}" == reported


def test_zero_revenue_has_no_margin():
    with pytest.raises(ValueError, match="zero revenue"):
        gross_margin(0, 10)


def test_metrics_from_grainger_2023_in_millions():
    facts = {
        "revenue": 16478,
        "cost_of_revenue": 9982,
        "operating_income": 2565,
        "parent_net_income": 1829,
        "current_assets": 5274,
        "current_liabilities": 1831,
        "cash_and_equivalents": 660,
        "operating_cash_flow": 2031,
        "ppe_purchases": 445,
    }
    assert calculate_metrics(facts) == {
        "gross_margin": Decimal(6496) / 16478,
        "operating_margin": Decimal(2565) / 16478,
        "net_margin": Decimal(1829) / 16478,
        "working_capital": 3443,
        "current_ratio": Decimal(5274) / 1831,
        "cash_ratio": Decimal(660) / 1831,
        "free_cash_flow": 1586,
        "free_cash_flow_margin": Decimal(1586) / 16478,
    }


def test_zero_denominators_leave_amounts_available():
    facts = {
        "revenue": 0,
        "current_assets": 12,
        "current_liabilities": 0,
        "operating_cash_flow": 4,
        "ppe_purchases": 0,
    }
    assert calculate_metrics(facts) == {"working_capital": 12, "free_cash_flow": 4}
    assert calculate_metrics(facts, capex=-6)["free_cash_flow"] == -2


def test_missing_inputs_and_reported_gross_profit():
    facts = {
        "revenue": 100,
        "gross_profit": 25,
        "parent_net_income": -5,
        "operating_cash_flow": 10,
    }
    assert calculate_metrics(facts) == {
        "gross_margin": Decimal("0.25"),
        "net_margin": Decimal("-0.05"),
    }
