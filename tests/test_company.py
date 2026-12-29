from decimal import Decimal

import pytest
from test_sales import COVER, SHARE_UNITS, _short_context

from marketlayers import Company, calculate_metrics


def filing(end, sales, cash, direct=None):
    doc = (
        COVER.replace(b"2023-12-31", end.encode())
        .replace(b"December 31, 2023", end.encode())
        .replace(b'format="ixt:date-monthname-day-year-en"', b"")
    )
    doc = (
        doc.replace(b"1,200.5", str(sales).encode())
        .replace(
            b"NetCashProvidedByUsedInInvestingActivities",
            b"NetCashProvidedByUsedInOperatingActivities",
        )
        .replace(b'sign="-" scale="3">60', b">" + str(cash).encode())
    )
    if direct:
        pos = doc.index(b'<x:context id="closing">')
        row = (
            doc[doc.index(b'<x:context id="year">') : pos]
            .replace(b'"year"', b'"q"')
            .replace(b"2023-01-01", b"2023-04-01")
        )
        doc = doc[:pos] + row + doc[pos:]
        doc = doc.replace(
            b"</html>",
            f'<ix:nonFraction name="g:Revenues" contextRef="q" unitRef="money">{direct}</ix:nonFraction></html>'.encode(),
        )
    return doc


def test_company_aligns_periods_and_prefers_reported_quarters():
    first = filing("2023-03-31", 100, 19)
    half = filing("2023-06-30", 251, 42, 150_000_000)
    nine = filing("2023-09-30", 400, 67)
    year = filing("2023-12-31", 600, 114)
    next_q = first.replace(b"2023-", b"2024-").replace(b">19<", b">25<")
    company = Company([half, next_q, year, first, nine, half])
    assert company.cik == "0000000123"
    (annual,) = company.annual()
    assert annual.facts["revenue"] == 600_000_000
    assert calculate_metrics(annual)["gross_margin"] == Decimal("-0.2005")
    quarters = company.quarterly()
    assert [q.facts["operating_cash_flow"] for q in quarters] == [19, 23, 25, 47, 25]
    assert quarters[1].facts["revenue"] == 150_000_000
    assert "revenue" not in quarters[1].calculated
    assert quarters[3].facts["revenue"] == 200_000_000
    assert quarters[3].start == "2023-10-01"
    assert "revenue" in quarters[3].calculated
    assert [p.facts["operating_cash_flow"] for p in company.trailing()] == [114, 120]
    assert company.quarterly() == quarters


def test_reported_fourth_quarter_supplements_the_annual_difference():
    nine = filing("2023-09-30", 400, 67)
    year = filing("2023-12-31", 600, 114)
    tagged = (
        _short_context()
        + SHARE_UNITS
        + b'<ix:nonFraction name="g:EarningsPerShareDiluted" unitRef="per" contextRef="short">1.67</ix:nonFraction>'
    )
    annual = year.replace(b"</html>", tagged + b"</html>")
    (direct,) = Company([annual]).quarterly()
    assert (direct.start, direct.end) == ("2023-10-01", "2023-12-31")
    assert direct.facts["diluted_eps"] == Decimal("1.67")
    assert "revenue" not in direct.facts
    (complete,) = Company([nine, annual]).quarterly()
    assert complete.facts["diluted_eps"] == Decimal("1.67")
    assert "diluted_eps" not in complete.calculated
    assert complete.facts["operating_cash_flow"] == 47
    note = annual.replace(
        b"g:EarningsPerShareDiluted", b"g:IncomeTaxExpenseBenefit"
    ).replace(b'unitRef="per"', b'unitRef="money"')
    assert not Company([note]).quarterly()
    assert "income_tax" not in Company([nine, note]).quarterly()[0].facts


def test_missing_predecessor_preserves_direct_quarter():
    half = filing("2023-06-30", 251, 42, 150_000_000)
    company = Company([half, filing("2023-12-31", 600, 114)])
    (q,) = company.quarterly()
    assert q.start == "2023-04-01" and q.facts["revenue"] == 150_000_000
    assert "operating_cash_flow" not in q.facts


def test_company_rejects_mixed_or_conflicting_inputs():
    with pytest.raises(ValueError, match="issuer"):
        Company([COVER, COVER.replace(b"0000000123", b"0000000124")])
    with pytest.raises(ValueError, match="Conflicting"):
        Company([COVER, COVER.replace(b"1,200.5", b"1,100.5")])
    with pytest.raises(ValueError, match="filing"):
        Company([])


def test_missing_report_cannot_create_an_empty_year():
    primary = COVER.replace(
        b"http://fasb.org/us-gaap/2023", b"http://example.org"
    ).replace(b"</html>", b'<a href="annual.htm"/></html>')
    with pytest.raises(ValueError, match="linked annual"):
        Company([primary])
    report = (
        COVER[: COVER.index(b"<x:context")]
        + b'<title>annual</title><ix:nonFraction name="g:Revenues" contextRef="year" unitRef="money">50</ix:nonFraction></html>'
    )
    (year,) = Company([(primary, report)]).annual()
    assert year.facts["revenue"] == 50


def comparative(end, sales, last_sales, assets, disposal=None):
    doc = filing(end, sales, 50)
    period = doc[doc.index(b'<x:context id="year">') : doc.index(b"<x:unit")]
    period = period.replace(b'"year"', b'"prior"').replace(b'"closing"', b'"opening"')
    period = period.replace(b"<x:instant>" + end.encode(), b"<x:instant>2023-12-31")
    actual = doc.replace(b"2023-", b"2024-")
    rows = (
        f'<ix:nonFraction name="g:Revenues" contextRef="prior" unitRef="money" scale="6">{last_sales}</ix:nonFraction>'
        '<ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities" contextRef="prior" unitRef="money">50</ix:nonFraction>'
        f'<ix:nonFraction name="g:Assets" contextRef="opening" unitRef="money">{assets}</ix:nonFraction>'
    )
    if disposal:
        rows += f'<ix:nonFraction name="g:DisposalGroupIncludingDiscontinuedOperationAssetsNoncurrent" contextRef="opening" unitRef="money">{disposal}</ix:nonFraction>'
    return actual.replace(b"</html>", period + rows.encode() + b"</html>")


def test_trailing_requires_a_comparable_year_after_a_divestiture():
    original = filing("2023-12-31", 67954, 110)
    half = comparative("2023-06-30", 18048, 16591, 97000)
    later = comparative("2023-12-31", 39000, 35348, 97000)
    assert [p.end for p in Company([original, half]).trailing()] == ["2023-12-31"]
    annual, trailing, _ = Company([later, original, half]).trailing()
    assert annual.facts["revenue"] == 67_954_000_000
    assert (trailing.start, trailing.end) == ("2023-07-01", "2024-06-30")
    assert trailing.facts["revenue"] == 36_805_000_000


def test_trailing_matches_the_interim_presentation_when_total_assets_are_unchanged():
    year = filing("2023-12-31", 1000, 110)
    first = comparative("2023-03-31", 250, 240, 92000)
    half = comparative("2023-06-30", 411, 427, 92000, 1500)
    later = comparative("2023-12-31", 900, 850, 92000, 1500)
    _, q1, q2, _ = Company([first, half, year, later]).trailing()
    assert q1.facts["revenue"] == 1_010_000_000
    assert q2.facts["revenue"] == 834_000_000


def test_trailing_revisions_apply_to_the_changed_measure():
    old = filing("2023-06-30", 500, 50)
    year = filing("2023-12-31", 1000, 110)
    half = comparative("2023-06-30", 411, 427, 92000)
    later = comparative("2023-12-31", 900, 850, 92000)
    facts = Company([old, year, half]).trailing()[-1].facts
    assert "revenue" not in facts
    assert facts["operating_cash_flow"] == 110
    assert (
        Company([old, year, half, later]).trailing()[-2].facts["revenue"] == 834_000_000
    )


def test_rounded_comparative_does_not_force_an_unrelated_reclassification():
    old = filing("2023-06-30", 500.5, 50)
    year = filing("2023-12-31", 1000, 110)
    half = comparative("2023-06-30", 411, 500, 92000)
    later = comparative("2023-12-31", 900, 850, 92000)
    assert (
        Company([old, year, half, later]).trailing()[-2].facts["revenue"] == 911_000_000
    )


def test_trailing_withholds_ambiguous_annual_amounts_without_prior_comparison():
    year = filing("2023-12-31", 1000, 50)
    half = comparative("2023-06-30", 411, 427, 92000)
    later = comparative("2023-12-31", 900, 850, 92000)
    facts = Company([year, half, later]).trailing()[1].facts
    assert "revenue" not in facts
    assert facts["operating_cash_flow"] == 50


@pytest.mark.parametrize("original_direct", [None, 260_000_000])
def test_quarters_use_revision_pairs_on_the_same_annual_basis(original_direct):
    first = filing("2023-03-31", 240, 20)
    half = filing("2023-06-30", 500, 40, original_direct)
    nine = filing("2023-09-30", 750, 70)
    year = filing("2023-12-31", 1000, 110)
    q1 = comparative("2023-03-31", 300, 220, 92000)
    q2 = comparative("2023-06-30", 570, 450, 92000)
    quarter = q2[
        q2.index(b'<x:context id="prior">') : q2.index(b'<x:context id="opening">')
    ]
    q2 = q2.replace(
        b"</html>",
        quarter.replace(b'"prior"', b'"second"').replace(b"2023-01-01", b"2023-04-01")
        + b'<ix:nonFraction name="g:Revenues" unitRef="money" contextRef="second" scale="6">229</ix:nonFraction></html>',
    )
    q3 = comparative("2023-09-30", 810, 700, 92000)
    filings = [first, half, nine, year, q1, q2, q3]
    revised = comparative("2023-12-31", 1100, 1000, 92000)
    quarters = Company([*filings, revised]).quarterly()[:4]
    assert [p.facts["revenue"] / 1_000_000 for p in quarters] == [220, 229, 250, 300]
    assert (
        "revenue" not in quarters[1].calculated and "revenue" in quarters[3].calculated
    )
    assert [p.facts["operating_cash_flow"] for p in quarters] == [20, 20, 30, 40]
    other = comparative("2023-12-31", 1100, 925, 92000)
    assert [
        p.facts["revenue"] / 1_000_000
        for p in Company([*filings, other]).quarterly()[:4]
    ] == [240, 260, 250, 250]


def test_quarter_preserves_precision_when_the_comparison_is_rounded():
    nine = filing("2023-09-30", 749.6, 70)
    year = filing("2023-12-31", 1000.4, 110)
    past = comparative("2023-09-30", 810, 750, 92000)
    later = comparative("2023-12-31", 1100, 1000, 92000)
    q4 = Company([year, nine, past, later]).quarterly()[0]
    assert q4.facts["revenue"] == 250_800_000


def with_eps(document, amount, shares):
    rows = "".join(
        f'<ix:nonFraction name="g:EarningsPerShare{kind}" unitRef="per" contextRef="year">{amount}</ix:nonFraction>'
        f'<ix:nonFraction name="g:WeightedAverageNumberOf{label}SharesOutstanding{suffix}" unitRef="stock" contextRef="year">{shares}</ix:nonFraction>'
        for kind, label, suffix in (("Basic", "", "Basic"), ("Diluted", "Diluted", ""))
    )
    return document.replace(b"</html>", SHARE_UNITS + rows.encode() + b"</html>")


def test_quarter_normalizes_a_disclosed_split_only_once():
    nine = with_eps(filing("2023-09-30", 750, 75), "19.67", 435)
    year = with_eps(filing("2023-12-31", 1000, 100), "2.53", 4344)
    event = b"""
    <x:unit id="ratio"><x:measure>x:pure</x:measure></x:unit>
    <x:context id="split"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
    <x:period><x:startDate>2023-11-14</x:startDate><x:endDate>2023-11-14</x:endDate></x:period></x:context>
    <ix:nonFraction name="g:StockholdersEquityNoteStockSplitConversionRatio1" unitRef="ratio" contextRef="split"
        xmlns:sec="http://www.sec.gov/inlineXBRL/transformation/2015-08-31" format="sec:numwordsen">ten</ix:nonFraction>"""
    adjusted = year.replace(b"</html>", event + b"</html>")
    q = Company([adjusted, nine]).quarterly()[0]
    assert q.facts["diluted_eps"] == Decimal("0.56")
    assert q.facts["basic_eps"] == Decimal("0.56")
    assert "diluted_eps" in q.estimates
    assert q.facts["operating_cash_flow"] == 25
    for invalid in (
        year,
        adjusted.replace(b'unitRef="ratio"', b'unitRef="money"'),
        adjusted.replace(b"2023-11-14", b"2024-01-15"),
        adjusted.replace(b">ten<", b">nine<"),
        adjusted.replace(b">4344<", b">435<", 1),
    ):
        q = Company([invalid, nine]).quarterly()[0]
        assert "diluted_eps" not in q.facts
        assert q.facts["operating_cash_flow"] == 25
    already = with_eps(filing("2023-09-30", 750, 75), "1.97", 4350)
    assert Company([adjusted, already]).quarterly()[0].facts["basic_eps"] == Decimal(
        "0.56"
    )
