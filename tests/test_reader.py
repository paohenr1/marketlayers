from decimal import Decimal

import pytest

from marketlayers import (
    Company,
    calculate_metrics,
    growth,
    read_comparatives,
    read_facts,
    read_filing,
    read_sales,
    read_with_opening,
)


def _document(extra=""):
    return f"""
    <html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
          xmlns:xbrli="http://www.xbrl.org/2003/instance"
          xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
          xmlns:us-gaap="http://fasb.org/us-gaap/2025"
          xmlns:cover="http://xbrl.sec.gov/dei/2025"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
      <xbrli:unit id="s"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
      {_context("ytd", "2025-01-01", "2025-06-30")}
      {_context("q", "2025-04-01", "2025-06-30")}
      {_context("prev", "2024-04-01", "2024-06-30")}
      {_context("opening", None, "2024-12-31")}
      {_context("part", "2025-01-01", "2025-06-30", "<xbrli:segment/>")}
      <ix:nonNumeric name="cover:DocumentPeriodEndDate" contextRef="ytd">June 30, 2025</ix:nonNumeric>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="ytd" unitRef="u" scale="3">1,234</ix:nonFraction>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="q" unitRef="u">700000</ix:nonFraction>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="prev" unitRef="u">400000</ix:nonFraction>
      <ix:nonFraction name="us-gaap:Assets" contextRef="opening" unitRef="u">100</ix:nonFraction>
      <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="ytd" unitRef="u" sign="-" scale="3">1.23</ix:nonFraction>
      <ix:nonFraction name="us-gaap:CostOfRevenue" contextRef="ytd" unitRef="u" format="ixt:fixed-zero">—</ix:nonFraction>
      {extra}
    </html>""".encode()


def _context(key, start, end, segment=""):
    period = (
        f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
        if start
        else f"<xbrli:instant>{end}</xbrli:instant>"
    )
    return f'<xbrli:context id="{key}"><xbrli:entity><xbrli:identifier>1234</xbrli:identifier>{segment}</xbrli:entity><xbrli:period>{period}</xbrli:period></xbrli:context>'


def test_duration_balance_and_signed_amounts():
    document = _document("""
      <p>We had <ix:nonFraction name="us-gaap:ShortTermBorrowings" contextRef="opening" unitRef="u" format="ixt:fixed-zero">no</ix:nonFraction>
      borrowings under the credit facility.</p>
    """)
    filing, opening = read_with_opening(document)
    assert filing.facts == {
        "revenue": 1234000,
        "parent_net_income": -1230,
        "cost_of_revenue": 0,
    }
    assert opening.end == "2024-12-31"
    assert opening.facts == {"total_assets": 100, "short_term_borrowings": 0}
    assert calculate_metrics(opening)["total_debt"] == 0
    assert "total_debt" not in calculate_metrics(filing)
    period = {"cik": "1234", "start": "2025-04-01", "end": "2025-06-30"}
    assert read_facts(document, **period) == {"revenue": 700000}
    assert read_sales(document, **period) == (Decimal(700000), None)
    current, prior = read_comparatives(document, quarter=True)
    assert current == read_filing(document, quarter=True)
    assert prior.start == "2024-04-01" and prior.facts == {"revenue": 400000}


def test_current_maturities_are_separate_from_noncurrent_notes():
    document = _document(
        _context("close", None, "2025-06-30")
        + """
        <table>
          <tr><td>Assets</td><td><ix:nonFraction name="us-gaap:Assets" contextRef="close" unitRef="u">200</ix:nonFraction></td></tr>
          <tr><td>Current maturities</td><td><ix:nonFraction name="us-gaap:LongTermDebtCurrent" contextRef="close" unitRef="u">10</ix:nonFraction></td></tr>
          <tr><td>Total current liabilities</td><td><ix:nonFraction name="us-gaap:LiabilitiesCurrent" contextRef="close" unitRef="u">30</ix:nonFraction></td></tr>
          <tr><td>Notes payable</td><td><ix:nonFraction name="us-gaap:LongTermDebt" contextRef="close" unitRef="u">90</ix:nonFraction></td></tr>
        </table>"""
    )
    split = calculate_metrics(read_filing(document))
    assert split["long_term_debt"] == 90
    assert split["total_debt"] == 100
    total = document.replace(b"Notes payable", b"Total debt")
    combined = calculate_metrics(read_filing(total))
    assert combined["total_debt"] == 90
    assert "long_term_debt" not in combined


def test_wrong_units_and_segments_are_ignored_and_first_equal_rank_wins():
    document = _document("""
      <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="part" unitRef="u">7</ix:nonFraction>
      <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="ytd" unitRef="s">1</ix:nonFraction>
      <ix:nonFraction name="us-gaap:ProfitLoss" contextRef="ytd" unitRef="u" xsi:nil="true">0</ix:nonFraction>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="ytd" unitRef="u">1234001</ix:nonFraction>
    """)
    assert read_filing(document).facts == {
        "revenue": 1234000,
        "parent_net_income": -1230,
        "cost_of_revenue": 0,
    }
    with pytest.raises(ValueError, match="issuer"):
        read_facts(document, cik="9999", start="2025-01-01", end="2025-06-30")


def test_interim_cover_and_statement_must_belong_together():
    cover = b"""
    <html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
          xmlns:dei="http://xbrl.sec.gov/dei/2025"
          xmlns:issuer="https://example.org/20250630">
      <ix:nonNumeric name="dei:DocumentType" contextRef="ytd">6-K</ix:nonNumeric>
    </html>"""
    statement = _document().replace(
        b"<html ", b'<html xmlns:issuer="https://example.org/20250630" '
    )
    (quarter,) = Company([(cover, statement)]).quarterly()
    assert quarter.facts == {"revenue": 700000}
    with pytest.raises(ValueError, match="Unmatched"):
        Company([(cover, statement.replace(b"example.org", b"other.org"))])


def test_ambiguous_resource_or_cover_is_refused():
    focus = '<ix:nonNumeric name="cover:DocumentFiscalPeriodFocus" contextRef="ytd">Q2</ix:nonNumeric>'
    with_focus = _document(focus)
    fallback = with_focus.replace(b"cover:DocumentPeriodEndDate", b"cover:Other")
    assert read_filing(fallback).end == "2025-06-30"
    with pytest.raises(ValueError, match="context"):
        read_filing(_document(_context("q", "2025-03-30", "2025-06-30")))
    with pytest.raises(ValueError, match="period"):
        read_filing(with_focus.replace(b"June 30", b"June 29"))


def test_currency_keeps_amounts_and_per_share_values_on_the_same_basis():
    document = _document("""
      <xbrli:unit id="m"><xbrli:measure>iso4217:CAD</xbrli:measure></xbrli:unit>
      <xbrli:unit id="eps"><xbrli:divide>
        <xbrli:unitNumerator><xbrli:measure>iso4217:CAD</xbrli:measure></xbrli:unitNumerator>
        <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator>
      </xbrli:divide></xbrli:unit>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="ytd" unitRef="m">500</ix:nonFraction>
      <ix:nonFraction name="us-gaap:EarningsPerShareBasic" contextRef="ytd" unitRef="eps">2</ix:nonFraction>
    """)
    usd = read_filing(document)
    cad = read_filing(document, currency="CAD")
    assert usd.currency == "USD" and "basic_eps" not in usd.facts
    assert cad.facts == {"revenue": 500, "basic_eps": 2}
    results = calculate_metrics(cad)
    assert results.currency == "CAD" and "gross_profit" not in results
    with pytest.raises(ValueError, match="currencies"):
        growth(cad, usd._replace(start="2024-01-01", end="2024-06-30"))


def test_adjusted_amount_precedes_calculation_but_yields_to_reported_total():
    document = _document("""
      <ix:nonFraction xmlns:x="urn:example" name="x:AdjustedGrossProfit" contextRef="ytd" unitRef="u">42</ix:nonFraction>
      <ix:nonFraction xmlns:x="urn:example" name="x:AdjustedEBITDA" contextRef="ytd" unitRef="u">21</ix:nonFraction>
    """)
    metrics = calculate_metrics(read_filing(document))
    assert metrics["gross_profit"] == 42
    assert metrics["ebitda"] == 21
    conventional = document.replace(
        b"</html>",
        b'<ix:nonFraction name="us-gaap:GrossProfit" contextRef="ytd" unitRef="u">40</ix:nonFraction></html>',
    )
    assert calculate_metrics(read_filing(conventional))["gross_profit"] == 40
