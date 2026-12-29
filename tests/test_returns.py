from decimal import Decimal

import pytest
from test_sales import COVER

from marketlayers import Filing, read_with_opening, returns

CURRENT = Filing(
    "123",
    "2025-01-01",
    "2025-12-31",
    {
        "total_assets": 300,
        "parent_equity": 110,
        "consolidated_equity": 120,
        "consolidated_net_income": 25,
        "parent_net_income": 20,
        "operating_income": 40,
        "income_tax": 6,
        "pretax_income": 30,
        "debt_current": 10,
        "debt_noncurrent": 70,
        "cash_and_equivalents": 20,
    },
)
OPEN = Filing(
    "123",
    "2024-01-01",
    "2024-12-31",
    {
        "total_assets": 200,
        "parent_equity": 90,
        "consolidated_equity": 100,
        "debt_current": 10,
        "debt_noncurrent": 40,
        "cash_and_equivalents": 10,
        "pretax_income": 20,
        "income_tax": 5,
    },
)


def test_average_returns_match_ownership_and_period():
    values = returns(CURRENT, OPEN)
    assert values["return_on_assets"] == Decimal("0.1")
    assert values["return_on_equity"] == Decimal("0.2")
    assert values["return_on_invested_capital"] == Decimal(32) / 160
    assert set(values.estimates) == {"return_on_invested_capital"}
    restricted = dict(
        OPEN.facts, cash_including_restricted=13, restricted_cash=3, closing_price=0
    )
    del restricted["cash_and_equivalents"]
    assert returns(CURRENT, OPEN._replace(facts=restricted)) == values
    for prior in (OPEN._replace(cik="456"), OPEN._replace(end="2024-12-30")):
        with pytest.raises(ValueError):
            returns(CURRENT, prior)


def test_tax_fallback_and_nonpositive_capital():
    facts = {
        **CURRENT.facts,
        "pretax_income": -20,
        "statutory_tax_rate": Decimal(".21"),
    }
    current = CURRENT._replace(facts=facts)
    assert returns(current)["return_on_invested_capital"] == Decimal("31.6") / 200
    del facts["statutory_tax_rate"]
    assert "return_on_invested_capital" not in returns(current)
    assert returns(current, history=[OPEN])["return_on_invested_capital"] == Decimal(
        "0.15"
    )
    with pytest.raises(ValueError):
        returns(current, history=[CURRENT])
    facts.update(parent_equity=-120, consolidated_equity=-500)
    assert set(returns(current, OPEN, history=[OPEN])) == {"return_on_assets"}


def test_consolidated_equity_requires_group_earnings():
    facts = CURRENT.facts.copy()
    del facts["parent_equity"]
    current = CURRENT._replace(facts=facts)
    assert returns(current, OPEN)["return_on_equity"] == Decimal(25) / 110
    del facts["consolidated_net_income"]
    values = returns(current, OPEN)
    assert "return_on_equity" not in values
    assert "return_on_assets" in values.estimates
    for share in (-5, 0, 5):
        facts["noncontrolling_income"] = share
        values = returns(current, OPEN)
        assert values["return_on_equity"] == Decimal(20 + share) / 110
        assert values["return_on_assets"] == Decimal(20 + share) / 250
        assert "return_on_assets" not in values.estimates


def test_opening_balance_and_tax_rate_use_their_own_units_and_dates():
    extra = b"""
    <x:context id="prior">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
      <x:period><x:instant>2022-12-31</x:instant></x:period>
    </x:context>
    <x:unit id="rate"><x:measure>x:pure</x:measure></x:unit>
    <ix:nonFraction name="g:Assets" contextRef="prior" unitRef="money">88000</ix:nonFraction>
    <ix:nonFraction name="g:ProfitLoss" contextRef="year" unitRef="money">9000</ix:nonFraction>
    <ix:nonFraction name="g:EffectiveIncomeTaxRateReconciliationAtFederalStatutoryIncomeTaxRate"
      contextRef="year" unitRef="rate" scale="-2">21</ix:nonFraction>"""
    doc = COVER.replace(b"</html>", extra + b"</html>")
    current, opening = read_with_opening(doc)
    assert current.facts["statutory_tax_rate"] == Decimal(".21")
    assert returns(current, opening)["return_on_assets"] == Decimal(".1")
    current, opening = read_with_opening(doc.replace(b"2022-12-31", b"2022-12-30"))
    assert "return_on_assets" not in returns(current, opening)
    wrong, _ = read_with_opening(doc.replace(b'unitRef="rate"', b'unitRef="money"'))
    assert "statutory_tax_rate" not in wrong.facts
