from decimal import Decimal

import pytest
from test_sales import COVER

from marketlayers import (
    Filing,
    calculate_metrics,
    read_filing,
    standalone_quarter,
    trailing_year,
)

FIRST = Filing(
    "0000000012",
    "2024-01-01",
    "2024-03-31",
    {
        "revenue": 100,
        "operating_cash_flow": 45,
        "ppe_purchases": 17,
        "total_assets": 90,
        "basic_eps": Decimal("1.24"),
        "basic_shares": 10,
    },
)
HALF = Filing(
    FIRST.cik,
    FIRST.start,
    "2024-06-30",
    {
        "revenue": 220,
        "operating_cash_flow": 42,
        "ppe_purchases": 25,
        "total_assets": 95,
        "basic_eps": Decimal("2.20"),
        "basic_shares": 12,
    },
)


def test_direct_and_calculated_quarter():
    reported = Filing(
        FIRST.cik,
        "2024-04-01",
        HALF.end,
        {"revenue": 121, "basic_eps": Decimal("0.95")},
    )
    q = standalone_quarter(HALF, FIRST, reported=reported)
    assert q.facts == {
        "revenue": 121,
        "basic_eps": Decimal("0.95"),
        "total_assets": 95,
        "operating_cash_flow": -3,
        "ppe_purchases": 8,
    }
    assert q.calculated == {"operating_cash_flow", "ppe_purchases"} and not q.estimates
    metrics = calculate_metrics(q.facts)
    assert metrics["free_cash_flow"] == -11
    assert metrics["free_cash_flow_margin"] == Decimal(-11) / 121
    for wrong in (
        FIRST._replace(cik="0000000021"),
        FIRST._replace(start="2023-12-31"),
        FIRST._replace(end="2024-01-15"),
    ):
        with pytest.raises(ValueError, match="adjacent"):
            standalone_quarter(HALF, wrong)
    with pytest.raises(ValueError, match="Reported"):
        standalone_quarter(HALF, FIRST, reported=FIRST)


def test_week_year_and_nonadditive_inputs():
    annual = HALF._replace(start="2023-12-31", end="2025-01-04")
    prior = FIRST._replace(
        start=annual.start, end="2024-09-28", facts={**FIRST.facts, "ppe_purchases": 30}
    )
    q = standalone_quarter(annual, prior)
    assert q.start == "2024-09-29" and q.facts["revenue"] == 120
    assert q.facts["basic_eps"] == Decimal("0.96") and "basic_eps" in q.estimates
    assert "basic_shares" not in q.facts and "ppe_purchases" not in q.facts
    assert "free_cash_flow" not in calculate_metrics(q.facts)


def test_purchases_must_share_a_basis():
    later = HALF._replace(
        facts={"productive_asset_purchases": 50, "operating_cash_flow": 100}
    )
    unmatched = standalone_quarter(later, FIRST)
    assert "free_cash_flow" not in calculate_metrics(unmatched.facts)
    prior = FIRST._replace(facts={**FIRST.facts, "productive_asset_purchases": 30})
    matched = standalone_quarter(later, prior)
    assert calculate_metrics(matched.facts)["free_cash_flow"] == 35
    assert calculate_metrics(prior.facts)["free_cash_flow"] == 15
    assert calculate_metrics(prior.facts, capex=20)["free_cash_flow"] == 25


def test_investing_cash_components_must_share_a_statement():
    def cell(tag, amount, label=""):
        return f'<tr><td>{label}</td><td><ix:nonFraction name="{tag}" contextRef="year" unitRef="money">{amount}</ix:nonFraction></td></tr>'

    def statement(rows):
        anchor = b'<ix:nonFraction name="g:NetCashProvidedByUsedInInvestingActivities"'
        table = '<table xmlns:a="https://example.org/us">' + rows
        doc = COVER.replace(anchor, table.encode() + anchor).replace(
            b">60</ix:nonFraction>", b">60</ix:nonFraction></table>"
        )
        filing = read_filing(doc)
        return calculate_metrics({**filing.facts, "operating_cash_flow": 100})

    utility = cell(
        "a:PlantAndEquipmentExpendituresUtility",
        45,
        "Plant and equipment expenditures - utility",
    )
    other = cell(
        "a:PlantAndEquipmentExpendituresNonUtility",
        8,
        "Plant and equipment expenditures - non-utility",
    )
    assert statement(utility + other)["free_cash_flow"] == 47
    assert "free_cash_flow" not in statement(
        utility + other.replace("non-utility", "utility")
    )
    properties = cell("g:PaymentsToAcquireCommercialRealEstate", 96) + cell(
        "g:PaymentsForCapitalImprovements", 4
    )
    construction = cell("g:PaymentsForConstructionInProcess", 35)
    improvements = cell("g:PaymentsForCapitalImprovements", 4)
    acquisitions = cell("g:PaymentsToAcquireOtherRealEstate", 90)
    assert statement(acquisitions + construction + improvements)["free_cash_flow"] == 61
    assert "free_cash_flow" not in statement(
        construction + "</table><table>" + improvements
    )
    assert "free_cash_flow" not in statement(properties + construction)
    deposits = cell("g:PaymentsForDepositsOnRealEstateAcquisitions", 3)
    assert statement(properties + deposits)["free_cash_flow"] == -3
    assert "free_cash_flow" not in statement(properties + "</table><table>" + deposits)
    assert "free_cash_flow" not in statement(
        properties.replace(
            "PaymentsToAcquireCommercialRealEstate",
            "PaymentsToAcquireBusinessesNetOfCashAcquired",
        )
        + deposits
    )


def test_interest_is_compared_on_the_same_basis():
    first = FIRST._replace(
        facts={"pretax_income": 40, "interest_income_expense_net": -6}
    )
    half = HALF._replace(
        facts={"pretax_income": 85, "interest_expense": 16, "interest_income": 5}
    )
    q = standalone_quarter(half, first)
    assert calculate_metrics(q)["ebit"] == 50
    assert "interest_income_expense_net" in q.calculated
    incomplete = half._replace(facts={"pretax_income": 85, "interest_expense": 16})
    assert "ebit" not in calculate_metrics(standalone_quarter(incomplete, first))
    annual = half._replace(end="2024-12-31")
    current = first._replace(
        start="2025-01-01",
        end="2025-03-31",
        facts={"pretax_income": 41, "interest_income_expense_net": -8},
    )
    assert calculate_metrics(trailing_year(first, annual, current))["ebit"] == 99


def test_quarter_type_remains_available():
    from marketlayers import Period, Quarter
    from marketlayers.quarters import Quarter as ModuleQuarter

    assert Quarter is Period
    assert ModuleQuarter is Quarter
    assert isinstance(standalone_quarter(HALF, FIRST), Quarter)


@pytest.mark.parametrize(
    "direct",
    [
        {"interest_expense": 8, "interest_income": 1},
        {"interest_income_expense_net": -7},
    ],
)
def test_direct_interest_takes_precedence_over_cumulative(direct):
    first = FIRST._replace(
        facts={"pretax_income": 40, "interest_expense": 9, "interest_income": 3}
    )
    half = HALF._replace(
        facts={"pretax_income": 85, "interest_expense": 16, "interest_income": 5}
    )
    reported = Filing(
        FIRST.cik, "2024-04-01", HALF.end, {"pretax_income": 45, **direct}
    )
    quarter = standalone_quarter(half, first, reported=reported)
    assert calculate_metrics(quarter)["ebit"] == 52
    assert not quarter.calculated.intersection(
        {"interest_income_expense_net", "interest_expense", "interest_income"}
    )


def test_cash_flow_components_cover_both_operations_before_subtraction():
    continuing = b'<ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivitiesContinuingOperations" contextRef="year" unitRef="money">52</ix:nonFraction>'
    discontinued = b'<ix:nonFraction name="g:CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations" contextRef="year" unitRef="money" sign="-">3</ix:nonFraction>'

    def cash(body):
        return read_filing(COVER.replace(b"</html>", body + b"</html>")).facts

    assert "operating_cash_flow" not in calculate_metrics(cash(continuing))
    parts = cash(continuing + discontinued)
    assert calculate_metrics(parts, capex=5)["free_cash_flow"] == 44
    assert (
        standalone_quarter(HALF._replace(facts=parts), FIRST).facts[
            "operating_cash_flow"
        ]
        == 4
    )
    zero = cash(continuing + discontinued.replace(b">3<", b">0<"))
    assert calculate_metrics(zero)["operating_cash_flow"] == 52
    reported = dict(parts, operating_cash_flow=49)
    assert "operating_cash_flow" not in calculate_metrics(reported)


def test_direct_cash_flow_components_take_precedence_over_cumulative_totals():
    reported = Filing(
        FIRST.cik,
        "2024-04-01",
        HALF.end,
        {
            "continuing_operating_cash_flow": 50,
            "discontinued_operating_cash_flow": -1,
        },
    )
    q = standalone_quarter(HALF, FIRST, reported=reported)
    assert q.facts["operating_cash_flow"] == 49
    assert "operating_cash_flow" in q.calculated
    assert calculate_metrics(q)["free_cash_flow"] == 41
