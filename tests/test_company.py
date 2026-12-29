from decimal import Decimal

import pytest
from test_sales import COVER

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
