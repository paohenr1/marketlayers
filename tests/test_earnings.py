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


def test_nonoperating_net_interest_and_broad_cash_flow_tag():
    document = COVER.replace(
        b"</html>",
        b"""
    <table><tr><td>Interest expense, net</td><td>
    <ix:nonFraction name="g:InterestIncomeExpenseNonoperatingNet" contextRef="year" unitRef="money" sign="-">7</ix:nonFraction></td></tr>
    <tr><td>Depreciation and amortization</td><td>
    <ix:nonFraction name="g:DepreciationAmortizationAndAccretionNet" contextRef="year" unitRef="money">4</ix:nonFraction></td></tr>
    <tr><td><ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities" contextRef="year" unitRef="money">60</ix:nonFraction></td></tr></table>
    </html>""",
    )
    facts = read_filing(document).facts
    assert calculate_metrics(dict(facts, pretax_income=35))["ebitda"] == 46
    income = read_filing(
        document.replace(b"Interest expense, net", b"Interest income")
    ).facts
    assert "interest_income_expense_net" not in income
    assert income["cash_flow_da"] == 4
    mixed = document.replace(b"and amortization", b"amortization and accretion")
    assert "cash_flow_da" not in read_filing(mixed).facts


def test_parent_income_from_signed_noncontrolling_share():
    facts = {"revenue": 100, "consolidated_net_income": 10, "noncontrolling_income": -2}
    assert calculate_metrics(facts) == {
        "parent_net_income": 12,
        "net_margin": Decimal("0.12"),
    }
    del facts["noncontrolling_income"]
    assert "net_margin" not in calculate_metrics(facts)
