from decimal import Decimal

import pytest
from test_sales import COVER

from marketlayers import calculate_metrics, read_filing


def test_consolidated_profit_bridge_and_interest_income():
    facts = {
        "consolidated_net_income": 80,
        "parent_net_income": 60,
        "income_tax": 20,
        "interest_expense": 4,
        "interest_income": 9,
        "depreciation": 10,
        "intangible_amortization": 5,
        "revenue": 200,
    }
    values = calculate_metrics(facts)
    assert values["ebit"] == 95
    assert values["depreciation_and_amortization"] == 15
    assert values["ebitda"] == 110
    assert values["ebitda_margin"] == Decimal("0.55")
    assert not values.estimates
    del facts["consolidated_net_income"]
    assert "ebit" not in calculate_metrics(facts)


def test_estimates_and_unavailable_inputs():
    facts = {
        "pretax_income": 20,
        "operating_income": 18,
        "interest_expense": 4,
        "depreciation": 5,
        "revenue": 0,
    }
    result = calculate_metrics(facts)
    assert result["ebitda"] == 29
    assert set(result.estimates) == {"ebit", "depreciation_and_amortization", "ebitda"}
    assert "ebitda_margin" not in result
    facts["investment_income"] = 10
    result = calculate_metrics(facts)
    assert "ebit" not in result
    assert result["ebitda"] == 23
    assert "operating" in result.estimates["ebitda"]
    del facts["depreciation"]
    assert "ebitda" not in calculate_metrics(facts)


def test_cash_flow_da_wins_over_income_and_notes():
    def table(anchor, amount, label="Depreciation and amortization"):
        return f"""<table><tr><td>{label}</td><td>
        <ix:nonFraction name="g:DepreciationDepletionAndAmortization" contextRef="year" unitRef="money">{amount}</ix:nonFraction>
        </td></tr><tr><td><ix:nonFraction name="g:{anchor}" contextRef="year" unitRef="money">80</ix:nonFraction></td></tr></table>""".encode()

    document = COVER.replace(
        b"</html>",
        table("NetCashProvidedByUsedInOperatingActivities", 30)
        + table("OperatingIncomeLoss", 25)
        + table("Other", 33)
        + b"</html>",
    )
    values = calculate_metrics(read_filing(document).facts)
    assert values["depreciation_and_amortization"] == 30
    assert values["ebitda"] == 105
    assert "ebitda_margin" in values.estimates
    changed = document.replace(b"and amortization", b"amortization and impairment", 1)
    assert (
        calculate_metrics(read_filing(changed).facts)["depreciation_and_amortization"]
        == 25
    )
    with pytest.raises(ValueError, match="Unsupported numeric"):
        read_filing(document.replace(b">30</ix", b' format="ixt:fixed-zero">30</ix'))


def test_zero_and_conflicting_interest():
    facts = {
        "pretax_income": 10,
        "interest_income_expense_net": 0,
        "depreciation": 0,
        "intangible_amortization": 0,
    }
    assert calculate_metrics(facts)["ebitda"] == 10
    result = calculate_metrics({**facts, "interest_expense": 5, "interest_income": 1})
    assert "ebit" not in result
    assert result["depreciation_and_amortization"] == 0
