from decimal import Decimal

import pytest
from test_sales import COVER

from marketlayers import (
    Filing,
    calculate_metrics,
    compound_growth,
    growth,
    read_comparatives,
    read_filing,
    trailing_year,
)


def test_growth_uses_comparative_and_signed_change():
    context = COVER[
        COVER.index(b'<x:context id="year">') : COVER.index(b'<x:context id="closing">')
    ]
    prior = context.replace(b'"year"', b'"prior"').replace(b"2023-", b"2022-")
    doc = COVER.replace(
        b"</html>",
        prior
        + b'<ix:nonFraction name="g:Revenues" contextRef="prior" unitRef="money">1000000000</ix:nonFraction></html>',
    )
    current, previous = read_comparatives(doc)
    assert previous.start == "2022-01-01"
    assert growth(current, previous)["revenue_growth"] == Decimal("0.2005")
    previous.facts.update(operating_cash_flow=-100, operating_income=0)
    current.facts.update(operating_cash_flow=-50, operating_income=12)
    previous.facts["cost_of_revenue"] = 800_000_000
    current.facts.update(gross_profit=0, cost_of_revenue=800_000_000, closing_price=0)
    changes = growth(current, previous)
    assert changes["gross_profit_growth"] == -1
    assert changes["operating_cash_flow_growth"] == Decimal(".5")
    assert "operating_income_growth" not in changes
    with pytest.raises(ValueError):
        growth(current, previous._replace(start="2022-04-01"))
    with pytest.raises(ValueError):
        read_comparatives(COVER)


def test_trailing_bridge_matches_four_consecutive_quarters():
    def period(start, end, sales, cash, assets):
        return Filing(
            "123",
            start,
            end,
            {
                "revenue": sales,
                "operating_cash_flow": cash,
                "total_assets": assets,
                "basic_shares": 100,
                "ppe_purchases": 5,
            },
        )

    prior = period("2023-01-01", "2023-03-31", 100, 20, 70)
    annual = period("2023-01-01", "2023-12-31", 460, 90, 90)
    annual.facts["ppe_purchases"] = 20
    current = period("2024-01-01", "2024-03-31", 130, 18, 95)
    quarters = [
        period("2023-04-01", "2023-06-30", 110, 20, 75),
        period("2023-07-01", "2023-09-30", 120, 20, 80),
        period("2023-10-01", "2023-12-31", 130, 30, 90),
        current,
    ]
    bridge = trailing_year(prior, annual, current)
    assert bridge == trailing_year(*quarters)
    assert bridge.start == "2023-04-01" and bridge.end == current.end
    assert bridge.facts == {
        "revenue": 490,
        "operating_cash_flow": 88,
        "total_assets": 95,
        "ppe_purchases": 20,
    }
    assert calculate_metrics(bridge.facts)["free_cash_flow_margin"] == Decimal(68) / 490
    assert trailing_year(annual).facts == annual.facts
    revised = prior._replace(facts={**prior.facts, "ppe_purchases": 22})
    revised_year = trailing_year(revised, annual, current)
    assert "free_cash_flow" not in calculate_metrics(revised_year.facts)
    assert revised_year.facts["operating_cash_flow"] == 88
    for bad in (
        (prior, annual, current._replace(cik="456")),
        (prior, annual, current._replace(start="2024-01-02")),
        (*quarters[:3], prior),
        (current,),
    ):
        with pytest.raises(ValueError):
            trailing_year(*bad)


def test_sec_word_zero_requires_known_word():

    doc = COVER.replace(
        b"</html>",
        b"""
    <ix:nonFraction xmlns:s="http://www.sec.gov/inlineXBRL/transformation/2015-08-31"
    name="g:CommercialPaper" contextRef="closing" unitRef="money" format="s:numwordsen">no</ix:nonFraction></html>""",
    )
    assert read_filing(doc).facts["commercial_paper"] == 0
    with pytest.raises(ValueError, match="Unsupported numeric"):
        read_filing(doc.replace(b">no<", b">unknown<"))


def test_compound_growth():
    assert compound_growth(121, 100, 2) == Decimal("0.1")
    for inputs in ((-10, 10, 2), (10, 0, 2), (12, 10, 0)):
        with pytest.raises(ValueError):
            compound_growth(*inputs)
