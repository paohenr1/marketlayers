from decimal import Decimal

import pytest
from test_sales import COVER, SHARE_UNITS

from marketlayers import calculate_metrics, read_filing


def test_tangible_book_deducts_each_claim_once():
    facts = {
        "parent_equity": 100,
        "preferred_equity": 10,
        "goodwill": 35,
        "other_intangibles": 25,
        "finite_intangibles": 15,
        "indefinite_intangibles": 10,
        "crypto_assets": 10,
        "common_shares": 12,
        "issued_shares": 15,
        "treasury_shares": 3,
    }
    values = calculate_metrics(facts)
    assert values["tangible_book_value"] == 30
    assert values["tangible_book_value_per_share"] == Decimal("2.5")
    assert not values.estimates
    del facts["other_intangibles"], facts["common_shares"]
    values = calculate_metrics(facts)
    assert values["common_shares"] == 12
    assert values["tangible_book_value_per_share"] == Decimal("2.5")
    del facts["indefinite_intangibles"]
    assert calculate_metrics(facts)["tangible_book_value"] == 30
    facts["tangible_common_equity"] = 24
    assert calculate_metrics(facts)["tangible_book_value_per_share"] == 2


def test_common_book_uses_closing_shares_and_labels_missing_deductions():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <ix:nonFraction name="g:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest" contextRef="closing" unitRef="money">70</ix:nonFraction>
    <ix:nonFraction name="g:MinorityInterest" contextRef="closing" unitRef="money">10</ix:nonFraction>
    <ix:nonFraction name="g:Goodwill" contextRef="closing" unitRef="money">90</ix:nonFraction>
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock">15</ix:nonFraction>
    </html>""",
    )
    values = calculate_metrics(read_filing(doc).facts)
    assert values["tangible_book_value_per_share"] == -2
    assert "tangible_book_value_per_share" in values.estimates
    for changed in (
        doc.replace(b'unitRef="stock"', b'unitRef="money"'),
        doc.replace(b">15<", b">0<"),
    ):
        partial = calculate_metrics(read_filing(changed).facts)
        assert "tangible_book_value_per_share" not in partial
        assert partial["tangible_book_value"] == -30


def test_closing_share_counts_prefer_the_complete_balance_over_a_component():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <x:context id="component">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
      <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:StatementEquityComponentsAxis">g:CommonStockMember</d:explicitMember></x:segment></x:entity>
      <x:period><x:instant>2023-12-31</x:instant></x:period>
    </x:context>
    <tr><td><ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="component" unitRef="stock">100</ix:nonFraction></td></tr>
    </html>""",
    )
    assert read_filing(doc).facts["common_shares"] == 100
    balance = doc.replace(
        b"</html>",
        b"""
    <ix:nonFraction name="g:CommonStockSharesIssued" contextRef="closing" unitRef="stock" decimals="INF">100</ix:nonFraction>
    <ix:nonFraction name="g:TreasuryStockCommonShares" contextRef="closing" unitRef="stock">12</ix:nonFraction>
    </html>""",
    )
    assert calculate_metrics(read_filing(balance).facts)["common_shares"] == 88


def test_nested_share_counts_must_agree_at_reported_precision():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock" decimals="INF"><ix:nonFraction name="g:CommonStockSharesIssued" contextRef="closing" unitRef="stock">102</ix:nonFraction></ix:nonFraction>
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock" decimals="-1">100</ix:nonFraction>
    </html>""",
    )
    assert read_filing(doc).facts["common_shares"] == 102
    with pytest.raises(ValueError, match="Conflicting common_shares"):
        read_filing(doc.replace(b">100<", b">110<"))


def test_payout_separates_preferred_payments_from_preferred_earnings():
    doc = COVER.replace(
        b"</html>",
        b"""
    <ix:nonFraction name="g:PaymentsOfDividends" contextRef="year" unitRef="money">130</ix:nonFraction>
    <ix:nonFraction name="g:PaymentsOfDividendsPreferredStockAndPreferenceStock" contextRef="year" unitRef="money">10</ix:nonFraction>
    <ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money">105</ix:nonFraction>
    <ix:nonFraction name="g:PreferredStockDividendsIncomeStatementImpact" contextRef="year" unitRef="money">5</ix:nonFraction>
    <ix:nonFraction name="g:NetIncomeLossAvailableToCommonStockholdersBasic" contextRef="year" unitRef="money">96</ix:nonFraction>
    </html>""",
    )
    facts = read_filing(doc).facts
    values = calculate_metrics(facts)
    assert values["dividend_payout_ratio"] == Decimal("1.25")
    assert "dividend_payout_ratio" not in values.estimates
    assert calculate_metrics(dict(facts, common_dividends_paid=48))[
        "dividend_payout_ratio"
    ] == Decimal("0.5")
    del facts["common_income"]
    assert calculate_metrics(facts)["dividend_payout_ratio"] == Decimal("1.2")
    del facts["preferred_dividends_paid"]
    estimate = calculate_metrics(facts)
    assert estimate["dividend_payout_ratio"] == Decimal("1.25")
    assert "dividend_payout_ratio" in estimate.estimates


def test_payout_fallbacks_and_nonpositive_earnings():
    facts = {
        "common_dividends_declared": 2,
        "parent_net_income": 8,
        "dividend_per_share": 1,
        "diluted_eps": 2,
    }
    assert calculate_metrics(facts)["dividend_payout_ratio"] == Decimal("0.25")
    assert (
        calculate_metrics(dict(facts, common_dividends_paid=0))["dividend_payout_ratio"]
        == 0
    )
    for income in (0, -1):
        assert "dividend_payout_ratio" not in calculate_metrics(
            dict(facts, common_income=income)
        )
    del facts["common_dividends_declared"]
    assert calculate_metrics(facts)["dividend_payout_ratio"] == Decimal("0.5")
    assert "dividend_payout_ratio" not in calculate_metrics({"parent_net_income": 10})


def test_zero_payout_needs_both_complete_statements():
    doc = COVER.replace(
        b"</html>",
        b"""
    <x:context id="opening">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
      <x:period><x:instant>2022-12-31</x:instant></x:period>
    </x:context>
    <table>
    <tr><td>Operating</td><td><ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities" contextRef="year" unitRef="money">10</ix:nonFraction></td></tr>
    <tr><td>Investing</td><td><ix:nonFraction name="g:NetCashProvidedByUsedInInvestingActivities" contextRef="year" unitRef="money" sign="-" scale="3">60</ix:nonFraction></td></tr>
    <tr><td>Financing</td><td><ix:nonFraction name="g:NetCashProvidedByUsedInFinancingActivities" contextRef="year" unitRef="money">20</ix:nonFraction></td></tr>
    </table>
    <table>
    <tr><td>Retained earnings</td></tr>
    <tr><td>Balance</td><td><ix:nonFraction name="g:StockholdersEquity" contextRef="opening" unitRef="money">20</ix:nonFraction></td></tr>
    <tr><td>Net earnings</td><td><ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money">10</ix:nonFraction></td></tr>
    <tr><td>Balance</td><td><ix:nonFraction name="g:StockholdersEquity" contextRef="closing" unitRef="money">30</ix:nonFraction></td></tr>
    </table></html>""",
    )
    values = calculate_metrics(read_filing(doc).facts)
    assert values["dividend_payout_ratio"] == 0
    assert "dividend_payout_ratio" in values.estimates
    for changed in (
        doc.replace(b"2022-12-31", b"2022-11-30"),
        doc.replace(b"FinancingActivities", b"Other"),
        doc.replace(b"Operating</td>", b"Dividends paid</td>"),
    ):
        assert "dividend_payout_ratio" not in calculate_metrics(
            read_filing(changed).facts
        )


def test_per_share_declarations_must_cover_the_period_exactly():
    periods = [
        ("01-01", "03-31"),
        ("04-01", "06-30"),
        ("07-01", "09-30"),
        ("10-01", "12-31"),
    ]
    rows = b"".join(
        f"""
    <x:context id="d{i}">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
      <x:period><x:startDate>2023-{first}</x:startDate><x:endDate>2023-{last}</x:endDate></x:period>
    </x:context>
    <ix:nonFraction name="g:CommonStockDividendsPerShareDeclared" contextRef="d{i}" unitRef="per">0.25</ix:nonFraction>
    """.encode()
        for i, (first, last) in enumerate(periods)
    )
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + rows
        + b"""
    <ix:nonFraction name="g:EarningsPerShareDiluted" contextRef="year" unitRef="per">4</ix:nonFraction>
    </html>""",
    )
    assert calculate_metrics(read_filing(doc).facts)[
        "dividend_payout_ratio"
    ] == Decimal("0.25")
    for date in (b"2023-04-02", b"2023-03-31"):
        assert "dividend_payout_ratio" not in calculate_metrics(
            read_filing(doc.replace(b"2023-04-01", date)).facts
        )
