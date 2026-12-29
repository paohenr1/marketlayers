from decimal import Decimal

import pytest
from test_sales import COVER, SHARE_UNITS, _short_context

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
    group = calculate_metrics(
        read_filing(doc.replace(b"g:MinorityInterest", b"g:Other"))
    )
    assert group["tangible_book_value"] == -20
    assert "noncontrolling equity" in group.estimates["tangible_book_value_per_share"]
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
    doc = doc.replace(
        b"</html>",
        _short_context()
        + b'<ix:nonFraction name="g:NetIncomeLoss" contextRef="short" unitRef="money">4</ix:nonFraction></html>',
    )
    doc = doc.replace(
        b"<tr><td>Retained earnings",
        b"<tr><td>Preferred stock cash dividends declared</td><td>&#8212;</td><td>5</td></tr><tr><td>Retained earnings",
    )
    quarter = calculate_metrics(read_filing(doc, quarter=True))
    assert quarter["dividend_payout_ratio"] == 0
    assert "dividend_payout_ratio" in quarter.estimates
    values = calculate_metrics(read_filing(doc).facts)
    assert values["dividend_payout_ratio"] == 0
    assert "dividend_payout_ratio" in values.estimates
    for changed in (
        doc.replace(b"2022-12-31", b"2022-11-30"),
        doc.replace(b"FinancingActivities", b"Other"),
        doc.replace(b"Operating</td>", b"Dividends paid</td>"),
        doc.replace(b"Preferred stock cash", b"Common stock cash"),
        doc.replace(
            b"</html>",
            b'<ix:nonFraction name="g:PaymentsOfDividends" contextRef="year" unitRef="money">7</ix:nonFraction></html>',
        ),
    ):
        assert "dividend_payout_ratio" not in calculate_metrics(
            read_filing(changed, quarter=True)
        )
        if b"PaymentsOfDividends" in changed:
            assert calculate_metrics(read_filing(changed))[
                "dividend_payout_ratio"
            ] == Decimal("0.7")
            continue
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


def test_valuation_uses_closing_common_shares_and_net_debt_once():
    facts = {
        "issued_shares": 110,
        "treasury_shares": 10,
        "basic_shares": 120,
        "debt_current": 10,
        "debt_noncurrent": 40,
        "cash_and_equivalents": 80,
        "preferred_equity": 20,
        "noncontrolling_equity": 5,
    }
    values = calculate_metrics(facts, closing_price=Decimal("2.55"))
    assert values["market_cap"] == 255
    assert values["enterprise_value"] == 250
    assert "enterprise_value" in values.estimates
    assert "market_cap" not in calculate_metrics(facts)
    del facts["cash_and_equivalents"]
    assert "enterprise_value" not in calculate_metrics(facts, closing_price=3)
    del facts["issued_shares"]
    assert "market_cap" not in calculate_metrics(facts, closing_price=3)
    for invalid in (0, -1, Decimal("NaN")):
        with pytest.raises(ValueError, match="price"):
            calculate_metrics(facts, closing_price=invalid)


def test_converted_common_value_excludes_preferred_and_requires_matched_total():
    members = {
        "CommonClassBMember": ("Class B common stock", 20),
        "CommonClassCMember": ("Class C common stock", 10),
        "SeriesAPreferredStockMember": ("Series A preferred stock", 4),
    }
    rows = "".join(
        f"""
    <x:context id="{member}">
    <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
    <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:StatementClassOfStockAxis">g:{member}</d:explicitMember></x:segment></x:entity>
    <x:period><x:instant>2023-12-31</x:instant></x:period></x:context>
    <tr><td>{title}</td><td><ix:nonFraction name="e:SharesOutstandingAsConvertedBasis" contextRef="{member}" unitRef="stock">{value}</ix:nonFraction></td></tr>
    """
        for member, (title, value) in members.items()
    ).encode()
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <ix:nonNumeric xmlns:d="http://xbrl.sec.gov/dei/2023" name="d:Security12bTitle" contextRef="year">Class B Common Stock</ix:nonNumeric>
    <ix:nonFraction name="g:SharePrice" contextRef="closing" unitRef="per">8</ix:nonFraction> Class B common stock closing price
    <table xmlns:e="https://example.org/stock">
    <tr><td>As-converted Class B Common Stock</td></tr>"""
        + rows
        + b"""
    <tr><td>Total</td><td><ix:nonFraction name="e:SharesOutstandingAsConvertedBasis" contextRef="closing" unitRef="stock">34</ix:nonFraction></td></tr>
    </table></html>""",
    )
    doc = doc.replace(
        b"</html>",
        b'<ix:nonFraction name="g:StockholdersEquity" contextRef="closing" unitRef="money">90</ix:nonFraction></html>',
    )
    values = calculate_metrics(read_filing(doc))
    assert values["tangible_book_value_per_share"] == 3
    assert "converted" in values.estimates["tangible_book_value_per_share"]
    assert values["market_cap"] == 240
    assert "market_cap" in values.estimates
    wrong_price = doc.replace(
        b"Class B common stock closing", b"Class A common stock closing"
    )
    unpriced = calculate_metrics(read_filing(wrong_price))
    assert "market_cap" not in unpriced
    assert unpriced["tangible_book_value_per_share"] == 3
    for changed in (
        doc.replace(b">34<", b">35<"),
        doc.replace(b"Series A preferred stock", b"Class A common stock"),
    ):
        filing = read_filing(changed)
        partial = calculate_metrics(filing)
        assert "market_cap" not in partial
        assert "tangible_book_value_per_share" not in partial
        assert partial["tangible_book_value"] == 90
        assert filing.facts["total_assets"] == 92000


def test_book_per_share_uses_closing_classes_with_shared_economics():
    def stock(letter, count, average):
        return f"""
        <x:context id="end{letter}">
        <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
        <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:StatementClassOfStockAxis">g:CommonClass{letter}Member</d:explicitMember></x:segment></x:entity>
        <x:period><x:instant>2023-12-31</x:instant></x:period></x:context>
        <x:context id="year{letter}">
        <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
        <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:StatementClassOfStockAxis">g:CommonClass{letter}Member</d:explicitMember></x:segment></x:entity>
        <x:period><x:startDate>2023-01-01</x:startDate><x:endDate>2023-12-31</x:endDate></x:period></x:context>
        <tr><td>Class {letter} common stock, <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="end{letter}" unitRef="stock">{count}</ix:nonFraction> shares outstanding</td></tr>
        <ix:nonFraction name="g:WeightedAverageNumberOfSharesOutstandingBasic" contextRef="year{letter}" unitRef="stock">{average}</ix:nonFraction>
        """.encode()

    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
        <ix:nonNumeric xmlns:d="http://xbrl.sec.gov/dei/2023" name="d:Security12bTitle" contextRef="year">Class A Common Stock</ix:nonNumeric>
        <ix:nonFraction name="g:StockholdersEquity" contextRef="closing" unitRef="money">90</ix:nonFraction>
        <ix:nonFraction name="g:WeightedAverageNumberOfSharesOutstandingBasic" contextRef="year" unitRef="stock">28</ix:nonFraction>
        <table>"""
        + stock("A", 20, 18)
        + stock("B", 10, 10)
        + b"</table></html>",
    )

    def metrics(data):
        return calculate_metrics(read_filing(data), closing_price=9)

    pooled = metrics(doc)
    assert pooled["tangible_book_value_per_share"] == 3
    assert "classes" in pooled.estimates["tangible_book_value_per_share"]
    assert "market_cap" not in pooled
    separate = doc.replace(b">28<", b">29<")
    assert "tangible_book_value_per_share" not in metrics(separate)
    evidence = b"".join(
        f'<ix:nonFraction name="g:{tag}" contextRef="year{letter}" unitRef="per">{amount}</ix:nonFraction>'.encode()
        for letter in "AB"
        for tag, amount in (
            ("EarningsPerShareBasic", 2),
            ("CommonStockDividendsPerShareDeclared", 1),
        )
    )
    separate = doc.replace(
        b'<ix:nonFraction name="g:WeightedAverageNumberOfSharesOutstandingBasic" contextRef="year" unitRef="stock">28</ix:nonFraction>',
        evidence,
    )
    assert metrics(separate)["tangible_book_value_per_share"] == 3
    for changed in (
        separate.replace(b'yearB" unitRef="per">1', b'yearB" unitRef="per">0.9'),
        doc.replace(b"Class B common", b"Class C common"),
        doc.replace(b'endB" unitRef="stock">10', b'endB" unitRef="stock">bad'),
        doc.replace(b"Class A Common Stock", b"Class D Common Stock"),
        doc.replace(b'contextRef="endB"', b'contextRef="yearB"'),
    ):
        result = metrics(changed)
        assert "tangible_book_value_per_share" not in result
        assert result["tangible_book_value"] == 90


def test_dividend_equivalents_are_not_duplicate_common_dividends():
    extra = b"""
    <table xmlns:f="https://example.org">
    <tr><td>Cash dividends and dividend equivalents</td><td><ix:nonFraction name="f:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents" contextRef="year" unitRef="money">62</ix:nonFraction></td></tr>
    </table>
    <ix:nonFraction name="g:PaymentsOfDividendsCommonStock" contextRef="year" unitRef="money">59</ix:nonFraction>
    <ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money">100</ix:nonFraction>"""
    doc = COVER.replace(b"</html>", extra + b"</html>")
    f = read_filing(doc)
    assert f.facts["common_dividends_paid"] == 59
    assert calculate_metrics(f)["dividend_payout_ratio"] == Decimal("0.62")
    plain = read_filing(
        doc.replace(b"Cash dividends and dividend equivalents", b"Other distributions")
    )
    assert calculate_metrics(plain)["dividend_payout_ratio"] == Decimal("0.59")
