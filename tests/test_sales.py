from decimal import Decimal

import pytest

from marketlayers import (
    gross_margin,
    read_comparatives,
    read_facts,
    read_filing,
    read_sales,
)

FILING = b"""
<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:x="http://www.xbrl.org/2003/instance"
      xmlns:g="http://fasb.org/us-gaap/2023"
      xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12"
      xmlns:currency="http://www.xbrl.org/2003/iso4217">
  <x:context id="year">
    <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
    <x:period><x:startDate>2023-01-01</x:startDate><x:endDate>2023-12-31</x:endDate></x:period>
  </x:context>
  <x:context id="closing">
    <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
    <x:period><x:instant>2023-12-31</x:instant></x:period>
  </x:context>
  <x:unit id="money"><x:measure>currency:USD</x:measure></x:unit>
  <ix:nonFraction name="g:RevenueFromContractWithCustomerExcludingAssessedTax"
    contextRef="year" unitRef="money" format="ixt:num-dot-decimal" scale="6">1,200.5</ix:nonFraction>
  <ix:nonFraction name="g:CostOfGoodsAndServicesSold"
    contextRef="year" unitRef="money" scale="3">720300</ix:nonFraction>
  <ix:nonFraction name="g:Assets" contextRef="closing" unitRef="money">92000</ix:nonFraction>
  <ix:nonFraction name="g:Assets" contextRef="year" unitRef="money">1</ix:nonFraction>
  <ix:nonFraction name="g:NetCashProvidedByUsedInInvestingActivities"
    contextRef="year" unitRef="money" sign="-" scale="3">60</ix:nonFraction>
  <ix:nonFraction name="g:OperatingIncomeLoss"
    contextRef="closing" unitRef="money">2</ix:nonFraction>
</html>
"""
PERIOD = {"cik": "0000000123", "start": "2023-01-01", "end": "2023-12-31"}


def test_reported_amounts_and_calculated_margin():
    sales = read_sales(FILING, **PERIOD)
    assert sales.revenue == 1_200_500_000
    assert sales.cost_of_revenue == 720_300_000
    assert gross_margin(*sales) == Decimal("0.4")


@pytest.mark.parametrize(
    "before, after",
    [
        (b"</html>", b'<x:context id="year"/></html>'),
        (b"</html>", b'<x:unit id="money"/></html>'),
        (b"0000000123", b"0000000456"),
        (b"2023-01-01", b"2023-10-01"),
        (b"</x:entity>", b"<x:segment/></x:entity>"),
        (b"currency:USD", b"currency:EUR"),
        (b"fasb.org", b"example.org"),
        (b"num-dot-decimal", b"fixed-zero"),
        (b"1,200.5", b"12,00.5"),
        (b'scale="3"', b'scale="3" sign="-"'),
        (
            b"</html>",
            b'<ix:nonFraction name="g:CostOfGoodsAndServicesSold" contextRef="year" unitRef="money">1</ix:nonFraction></html>',
        ),
    ],
)
def test_incompatible_or_ambiguous_facts(before, after):
    with pytest.raises(ValueError):
        read_sales(FILING.replace(before, after, 1), **PERIOD)


def test_facts_match_their_period_type():
    assert read_facts(FILING, **PERIOD) == {
        "revenue": 1_200_500_000,
        "cost_of_revenue": 720_300_000,
        "total_assets": 92_000,
        "investing_cash_flow": -60_000,
    }
    quarter = {**PERIOD, "start": "2023-10-01"}
    assert read_facts(FILING, **quarter) == {"total_assets": 92_000}


def test_conflicting_balance_does_not_block_sales():
    conflict = b'<ix:nonFraction name="g:Assets" contextRef="closing" unitRef="money">1</ix:nonFraction>'
    filing = FILING.replace(b"</html>", conflict + b"</html>")
    with pytest.raises(ValueError, match="total_assets"):
        read_facts(filing, **PERIOD)
    assert read_sales(filing, **PERIOD).revenue == 1_200_500_000


COVER = FILING.replace(
    b"</html>",
    b"""
    <div xmlns:d="http://xbrl.sec.gov/dei/2023">
      <ix:nonNumeric name="d:EntityCentralIndexKey" contextRef="year">0000000123</ix:nonNumeric>
      <ix:nonNumeric name="d:DocumentPeriodEndDate" contextRef="year"
        format="ixt:date-monthname-day-year-en"><span>December 31, 2023</span></ix:nonNumeric>
    </div></html>""",
)


def _short_context():
    short = COVER[
        COVER.index(b'<x:context id="year">') : COVER.index(b'<x:context id="closing">')
    ]
    short = short.replace(b'"year"', b'"short"').replace(b"2023-01", b"2023-10")
    return short


def test_cover_selects_the_reported_duration():
    other = b'<ix:nonFraction name="g:Revenues" contextRef="short" unitRef="money">123</ix:nonFraction>'
    filing = read_filing(
        COVER.replace(b"</html>", _short_context() + other + b"</html>")
    )
    assert (filing.cik, filing.start, filing.end) == (
        "0000000123",
        "2023-01-01",
        "2023-12-31",
    )
    assert filing.facts == read_facts(FILING, **PERIOD)


@pytest.mark.parametrize(
    "document",
    [
        FILING,
        COVER.replace(b"December 31", b"December 30"),
        COVER.replace(b"0000000123</ix", b"0000000124</ix"),
        COVER.replace(b"xbrl.sec.gov", b"example.org"),
        COVER.replace(b"</x:entity>", b"<x:segment/></x:entity>"),
        COVER.replace(
            b"</div>",
            b'<ix:nonNumeric name="d:DocumentPeriodEndDate" contextRef="year">2023-12-30</ix:nonNumeric></div>',
        ),
    ],
)
def test_unverified_cover(document):
    with pytest.raises(ValueError):
        read_filing(document)


def test_same_end_date_with_conflicting_cover_starts():
    other = b'<ix:nonNumeric name="d:DocumentPeriodEndDate" contextRef="short">2023-12-31</ix:nonNumeric>'
    document = COVER.replace(b"</div>", _short_context() + other + b"</div>")
    with pytest.raises(ValueError, match="Conflicting cover"):
        read_filing(document)


def test_numeric_date_and_explicit_zero():
    doc = COVER.replace(b"date-monthname-day-year-en", b"date-month-day-year").replace(
        b"December 31, 2023", b"12/31/2023"
    )
    zero = b'<ix:nonFraction name="g:ShortTermBorrowings" format="ixt:fixed-zero" unitRef="money" contextRef="closing"><span>no</span></ix:nonFraction>'
    doc = doc.replace(b"</html>", zero + b"</html>")
    assert read_filing(doc).facts["short_term_borrowings"] == 0
    with pytest.raises(ValueError):
        read_filing(doc.replace(b">no<", b">52<"))


def test_legacy_cover_continuation():
    doc = (
        COVER.replace(b"2020-02-12", b"2015-02-26")
        .replace(b"num-dot-decimal", b"numdotdecimal")
        .replace(
            b'date-monthname-day-year-en"',
            b'datemonthdayyearen" continuedAt="year-end"',
        )
        .replace(b"December 31, 2023", b"December 31")
    )
    tail = b'<ix:continuation id="year-end">, 2023</ix:continuation>'
    assert (
        read_filing(doc.replace(b"</html>", tail + b"</html>")).facts["revenue"]
        == 1200500000
    )
    chain = b'<ix:continuation id="year-end" continuedAt="last">, </ix:continuation><ix:continuation id="last">2023</ix:continuation>'
    linked = doc.replace(b"</html>", chain + b"</html>")
    assert read_filing(linked).end == "2023-12-31"
    with pytest.raises(ValueError, match="continuation"):
        read_filing(linked.replace(b'id="last"', b'id="last" continuedAt="year-end"'))
    iso = doc.replace(
        b'datemonthdayyearen" continuedAt="year-end"', b'dateyearmonthday"'
    ).replace(b"December 31", b"2023-12-31")
    assert read_filing(iso).end == "2023-12-31"
    with pytest.raises(ValueError):
        read_filing(doc)
    with pytest.raises(ValueError):
        read_filing(doc.replace(b"</html>", tail + tail + b"</html>"))


def test_rounded_balance_is_consistent_in_both_orders():
    precise = b'<ix:nonFraction name="g:CashAndCashEquivalentsAtCarryingValue" contextRef="closing" decimals="-3" unitRef="money">70810000</ix:nonFraction>'
    rounded = precise.replace(b"-3", b"-5").replace(b"70810000", b"70800000")
    midpoint = precise.replace(b"70810000", b"70850000")
    higher = rounded.replace(b"70800000", b"70900000")
    for pair in (higher + midpoint, midpoint + rounded):
        assert (
            read_filing(COVER.replace(b"</html>", pair + b"</html>")).facts[
                "cash_and_equivalents"
            ]
            == 70850000
        )
    with pytest.raises(ValueError, match="Conflicting"):
        read_filing(COVER.replace(b"</html>", midpoint + higher + rounded + b"</html>"))
    for pair in (precise + rounded, rounded + precise):
        assert (
            read_filing(COVER.replace(b"</html>", pair + b"</html>")).facts[
                "cash_and_equivalents"
            ]
            == 70810000
        )
    with pytest.raises(ValueError, match="Conflicting"):
        read_filing(
            COVER.replace(
                b"</html>",
                precise + rounded.replace(b"70800000", b"71000000") + b"</html>",
            )
        )


def test_total_revenue_and_joint_registrant():
    extra = b"""
    <x:context id="subsidiary" xmlns:m="http://xbrl.org/2006/xbrldi">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
      <x:segment><m:explicitMember dimension="d:LegalEntityAxis">d:OtherMember</m:explicitMember></x:segment>
      </x:entity><x:period><x:startDate>2023-01-01</x:startDate><x:endDate>2023-12-31</x:endDate></x:period>
    </x:context>
    <ix:nonNumeric name="d:EntityCentralIndexKey" contextRef="subsidiary">0000000321</ix:nonNumeric>
    <ix:nonNumeric name="d:DocumentPeriodEndDate" contextRef="subsidiary">2023-12-31</ix:nonNumeric>
    <ix:nonFraction name="g:Revenues" contextRef="subsidiary" unitRef="money">100</ix:nonFraction>
    <table><tr><td>Total operating revenues</td><td>
    <ix:nonFraction name="g:Revenues" contextRef="year" unitRef="money">1300000000</ix:nonFraction>
    </td></tr></table>
    """
    doc = COVER.replace(b"</div>", extra + b"</div>")
    filing = read_filing(doc)
    assert filing.cik == PERIOD["cik"]
    assert filing.facts["revenue"] == 1300000000
    assert read_sales(doc, **PERIOD).revenue == 1300000000
    assert (
        read_filing(
            doc.replace(
                b"Total operating revenues", b"Sales and other operating revenues"
            )
        ).facts["revenue"]
        == 1300000000
    )
    with pytest.raises(ValueError, match="Conflicting"):
        read_filing(doc.replace(b"Total operating revenues", b"Rental revenue"))
    with pytest.raises(ValueError, match="cover"):
        read_filing(doc.replace(b"LegalEntityAxis", b"OtherAxis"))


def test_nested_zero_in_two_periods():
    tag = b'<ix:nonFraction name="g:ShortTermBorrowings" format="ixt:fixed-zero" unitRef="money" contextRef="closing">'
    nested = (
        tag
        + tag.replace(b"closing", b"prior")
        + b"no</ix:nonFraction></ix:nonFraction>"
    )
    assert (
        read_filing(COVER.replace(b"</html>", nested + b"</html>")).facts[
            "short_term_borrowings"
        ]
        == 0
    )


def test_revenue_including_tax_is_a_fallback():
    gross = b'<ix:nonFraction name="g:RevenueFromContractWithCustomerIncludingAssessedTax" contextRef="year" unitRef="money">1310000000</ix:nonFraction>'
    both = FILING.replace(b"</html>", gross + b"</html>")
    assert read_sales(both, **PERIOD).revenue == 1200500000
    assert (
        read_sales(both.replace(b"ExcludingAssessedTax", b"Other"), **PERIOD).revenue
        == 1310000000
    )


def test_linked_report_uses_primary_contexts_and_units():
    primary = COVER.replace(b"</html>", b'<a href="report-2023.htm"/></html>')
    report = (
        FILING[: FILING.index(b"<x:context")]
        + b"""<title>report-2023</title>
    <ix:nonFraction name="g:Liabilities" contextRef="closing" unitRef="money">42</ix:nonFraction></html>"""
    )
    assert read_filing(primary, annual_report=report).facts == {
        **read_filing(primary).facts,
        "total_liabilities": 42,
    }
    assert (
        read_facts(primary, annual_report=report, **PERIOD)["total_liabilities"] == 42
    )
    for token in (b"report-2023", b"closing", b"money"):
        with pytest.raises(ValueError, match="Annual report"):
            read_filing(primary, annual_report=report.replace(token, b"wrong"))


SHARE_UNITS = b"""
<x:unit id="stock"><x:measure>x:shares</x:measure></x:unit>
<x:unit id="per"><x:divide>
<x:unitNumerator><x:measure>currency:USD</x:measure></x:unitNumerator>
<x:unitDenominator><x:measure>x:shares</x:measure></x:unitDenominator>
</x:divide></x:unit>"""


def test_eps_and_shares_are_separate_from_dollars():
    extra = (
        SHARE_UNITS
        + b"""
    <ix:nonFraction name="g:EarningsPerShareBasic" unitRef="per" contextRef="year" sign="-"><ix:nonFraction name="g:EarningsPerShareDiluted" unitRef="per" contextRef="year" sign="-">.83</ix:nonFraction></ix:nonFraction>
    <ix:nonFraction name="g:WeightedAverageNumberOfDilutedSharesOutstanding" unitRef="stock" contextRef="year" scale="6">3.2</ix:nonFraction>"""
    )
    doc = COVER.replace(b"</html>", extra + b"</html>")
    values = read_filing(doc).facts
    assert values["diluted_eps"] == values["basic_eps"] == Decimal("-0.83")
    assert values["diluted_shares"] == 3200000
    assert (
        read_filing(doc.replace(b"x:shares", b"currency:USD")).facts
        == read_filing(COVER).facts
    )


def test_eps_follows_the_only_listed_class():
    context = COVER[
        COVER.index(b'<x:context id="year">') : COVER.index(b'<x:context id="closing">')
    ]
    member = b'<x:segment><dim:explicitMember xmlns:dim="http://xbrl.org/2006/xbrldi" dimension="g:StatementClassOfStockAxis">g:CommonClassBMember</dim:explicitMember></x:segment>'
    extra = (
        SHARE_UNITS
        + context.replace(b'"year"', b'"class"').replace(
            b"</x:entity>", member + b"</x:entity>"
        )
        + b"""
    <ix:nonNumeric xmlns:d="http://xbrl.sec.gov/dei/2023" name="d:Security12bTitle" contextRef="year">Class B Common Stock</ix:nonNumeric>
    <ix:nonFraction name="g:EarningsPerShareBasic" unitRef="per" contextRef="class">2.31</ix:nonFraction>"""
    )
    doc = COVER.replace(b"</html>", extra + b"</html>")
    assert read_filing(doc).facts["basic_eps"] == Decimal("2.31")
    previous = context.replace(b'"year"', b'"previous"').replace(b"2023-", b"2022-")
    shares = previous.replace(b'"previous"', b'"priorclass"').replace(
        b"</x:entity>", member + b"</x:entity>"
    )
    prior_eps = b'<ix:nonFraction name="g:EarningsPerShareBasic" unitRef="per" contextRef="priorclass">2.10</ix:nonFraction>'
    both = doc.replace(b"</html>", previous + shares + prior_eps + b"</html>")
    assert read_comparatives(both)[1].facts["basic_eps"] == Decimal("2.10")
    assert (
        "basic_eps"
        not in read_comparatives(both.replace(b"Class B", b"Class A"))[1].facts
    )
    assert (
        read_filing(doc.replace(b"Class B", b"Class C")).facts
        == read_filing(COVER).facts
    )


def test_reported_quarter_keeps_closing_balance_and_excludes_cumulative_sales():
    extra = (
        _short_context()
        + SHARE_UNITS
        + b'<ix:nonFraction name="g:EarningsPerShareDiluted" unitRef="per" contextRef="short">2.61</ix:nonFraction>'
    )
    doc = COVER.replace(b"</html>", extra + b"</html>")
    quarter = read_filing(doc, quarter=True)
    assert (quarter.start, quarter.end) == ("2023-10-01", "2023-12-31")
    assert quarter.facts == {"diluted_eps": Decimal("2.61"), "total_assets": 92000}
    assert read_filing(doc).facts == read_filing(COVER).facts
    with pytest.raises(ValueError, match="unique reported quarter"):
        read_filing(COVER, quarter=True)
    with pytest.raises(ValueError, match="directly reported"):
        read_filing(
            COVER.replace(b"</html>", _short_context() + b"</html>"), quarter=True
        )


def test_product_service_cost_requires_both_matching_revenue_components():
    context = FILING[
        FILING.index(b"<x:context") : FILING.index(b'<x:context id="closing"')
    ]
    doc = FILING.replace(b"g:CostOfGoodsAndServicesSold", b"g:Other")
    rows = b""
    for label, sales, cost in [
        (b"Product", 900500000, 600000000),
        (b"Service", 300000000, 120300000),
    ]:
        segment = (
            b'<x:segment xmlns:d="http://xbrl.org/2006/xbrldi" xmlns:s="http://fasb.org/srt/2023">'
            b'<d:explicitMember dimension="s:ProductOrServiceAxis">g:'
            + label
            + b"Member</d:explicitMember></x:segment>"
        )
        doc = doc.replace(
            b"</html>",
            context.replace(b"year", label).replace(
                b"</x:entity>", segment + b"</x:entity>"
            )
            + b"</html>",
        )
        for tag, amount in [
            (b"Revenues", sales),
            (b"CostOfGoodsAndServicesSold", cost),
        ]:
            rows += (
                b'<tr><td><ix:nonFraction name="g:%s" contextRef="%s" unitRef="money">%d</ix:nonFraction></td></tr>'
                % (tag, label, amount)
            )
    doc = doc.replace(b"</html>", b"<table>" + rows + b"</table></html>")
    assert read_sales(doc, **PERIOD).cost_of_revenue == 720300000
    for old, new in [
        (b">300000000", b">300000001"),
        (b"<tr><td>", b"<tr><td>Cost exclusive of depreciation "),
        (b"ProductOrServiceAxis", b"OtherAxis"),
        (
            b'contextRef="Service" unitRef="money">120300000',
            b'contextRef="closing" unitRef="money">120300000',
        ),
    ]:
        bad = doc.replace(old, new)
        facts = read_facts(bad, **PERIOD)
        assert facts["revenue"] == 1200500000 and "cost_of_revenue" not in facts


def test_nested_concepts_share_one_displayed_number():
    inner = b'<ix:nonFraction name="g:IncomeLossFromContinuingOperationsAttributableToNoncontrollingEntity" contextRef="year" unitRef="money" format="ixt:num-dot-decimal">1,107</ix:nonFraction>'
    outer = b'<ix:nonFraction name="g:NetIncomeLossAttributableToNoncontrollingInterest" contextRef="year" unitRef="money" format="ixt:num-dot-decimal" scale="6">'

    def nested(value):
        return read_filing(
            COVER.replace(b"</html>", outer + value + b"</ix:nonFraction></html>")
        )

    assert nested(inner).facts["noncontrolling_income"] == 1_107_000_000
    for invalid in (
        inner + inner,
        b"5" + inner,
        inner.replace(b"num-dot-decimal", b"fixed-zero"),
    ):
        with pytest.raises(ValueError):
            nested(invalid)


def test_legacy_dash_requires_a_dash():
    doc = (
        COVER.replace(b"2020-02-12", b"2015-02-26")
        .replace(b"num-dot-decimal", b"numdotdecimal")
        .replace(b"date-monthname-day-year-en", b"datemonthdayyearen")
    )
    doc = doc.replace(b"720300", b"&#8212;").replace(
        b'scale="3">&#8212;', b'format="ixt:zerodash">&#8212;'
    )
    assert read_filing(doc).facts["cost_of_revenue"] == 0
    with pytest.raises(ValueError):
        read_filing(doc.replace(b"&#8212;", b"42"))


def test_reconciliation_difference_is_not_a_cost_total():
    row = b'<table><tr><td>Inventory/cost of sales</td><td><ix:nonFraction name="g:CostOfGoodsAndServicesSold" contextRef="year" unitRef="money">33</ix:nonFraction></td></tr></table>'
    doc = COVER.replace(b"</html>", row + b"</html>")
    assert read_filing(doc).facts["cost_of_revenue"] == 720300000
    with pytest.raises(ValueError, match="cost_of_revenue"):
        read_filing(doc.replace(b"Inventory/cost of sales", b"Cost of sales"))


def test_continuing_eps_requires_a_total_earnings_presentation():
    table = b"""
    <table><tr><td>Net earnings</td><td><ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money">350</ix:nonFraction></td></tr>
    <tr><td>Earnings per share</td></tr>
    <tr><td>Basic</td><td><ix:nonFraction name="g:IncomeLossFromContinuingOperationsPerBasicShare" contextRef="year" unitRef="per">3.50</ix:nonFraction></td></tr>
    <tr><td>Diluted net income per share</td><td><ix:nonFraction name="g:IncomeLossFromContinuingOperationsPerDilutedShare" contextRef="year" unitRef="per">3.44</ix:nonFraction></td></tr>
    </table>"""
    doc = COVER.replace(b"</html>", SHARE_UNITS + table + b"</html>")
    f = read_filing(doc).facts
    assert (f["basic_eps"], f["diluted_eps"]) == (Decimal("3.50"), Decimal("3.44"))
    for changed in (
        doc.replace(
            b"Earnings per share", b"Earnings per share from continuing operations"
        ),
        doc.replace(b"NetIncomeLoss", b"IncomeLossFromContinuingOperations"),
    ):
        assert {"basic_eps", "diluted_eps"}.isdisjoint(read_filing(changed).facts)


def test_scaled_eps_must_reconcile_with_earnings_and_shares():
    table = b"""
    <table>
    <tr><td>Net income</td><td><ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money" scale="6">234</ix:nonFraction></td></tr>
    <tr><td>Diluted net income per share</td><td><ix:nonFraction name="g:IncomeLossFromContinuingOperationsPerDilutedShare" contextRef="year" unitRef="per" scale="6" decimals="2">2.39</ix:nonFraction></td></tr>
    <tr><td>Diluted shares</td><td><ix:nonFraction name="g:WeightedAverageNumberOfDilutedSharesOutstanding" contextRef="year" unitRef="stock" scale="6">98</ix:nonFraction></td></tr>
    </table>"""
    doc = COVER.replace(b"</html>", SHARE_UNITS + table + b"</html>")
    assert read_filing(doc).facts["diluted_eps"] == Decimal("2.39")
    for claim in (
        b'<ix:nonFraction name="g:NetIncomeLossAvailableToCommonStockholdersBasic" contextRef="year" unitRef="money" scale="6">100</ix:nonFraction>',
        b'<ix:nonFraction name="g:PreferredStockDividendsIncomeStatementImpact" contextRef="year" unitRef="money" scale="6">134</ix:nonFraction>',
    ):
        distinct_income = doc.replace(b"</html>", claim + b"</html>")
        assert "diluted_eps" not in read_filing(distinct_income).facts
    for changed in (
        doc.replace(b">98<", b">70<"),
        doc.replace(b"WeightedAverageNumberOfDilutedSharesOutstanding", b"OtherShares"),
    ):
        facts = read_filing(changed).facts
        assert "diluted_eps" not in facts and facts["parent_net_income"] == 234000000
    scaled = (
        doc.replace(
            b"IncomeLossFromContinuingOperationsPerDilutedShare",
            b"EarningsPerShareDiluted",
        )
        .replace(b'unitRef="stock" scale="6"', b'unitRef="stock" scale="0"')
        .replace(b">234<", b">234.22<")
    )
    assert read_filing(scaled).facts["diluted_eps"] == 2390000
