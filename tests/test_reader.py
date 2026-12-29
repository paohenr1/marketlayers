from decimal import Decimal

import pytest

from marketlayers import (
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
    document = _document()
    filing, opening = read_with_opening(document)
    assert filing.facts == {
        "revenue": 1234000,
        "parent_net_income": -1230,
        "cost_of_revenue": 0,
    }
    assert opening.end == "2024-12-31"
    assert opening.facts == {"total_assets": 100}
    period = {"cik": "1234", "start": "2025-04-01", "end": "2025-06-30"}
    assert read_facts(document, **period) == {"revenue": 700000}
    assert read_sales(document, **period) == (Decimal(700000), None)
    current, prior = read_comparatives(document, quarter=True)
    assert current == read_filing(document, quarter=True)
    assert prior.start == "2024-04-01" and prior.facts == {"revenue": 400000}


def test_wrong_unit_segment_nil_and_conflicts_do_not_change_other_fields():
    document = _document("""
      <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="part" unitRef="u">7</ix:nonFraction>
      <ix:nonFraction name="us-gaap:NetIncomeLoss" contextRef="ytd" unitRef="s">1</ix:nonFraction>
      <ix:nonFraction name="us-gaap:ProfitLoss" contextRef="ytd" unitRef="u" xsi:nil="true">0</ix:nonFraction>
      <ix:nonFraction name="us-gaap:Revenues" contextRef="ytd" unitRef="u">1234001</ix:nonFraction>
    """)
    assert read_filing(document).facts == {
        "parent_net_income": -1230,
        "cost_of_revenue": 0,
    }
    with pytest.raises(ValueError, match="issuer"):
        read_facts(document, cik="9999", start="2025-01-01", end="2025-06-30")
    with pytest.raises(ValueError, match="annual report"):
        read_filing(document, annual_report=b"<html><title>other_issuer</title></html>")


def test_ambiguous_resource_or_cover_is_refused():
    with pytest.raises(ValueError, match="context"):
        read_filing(_document(_context("q", "2025-03-30", "2025-06-30")))
    with pytest.raises(ValueError, match="period"):
        read_filing(_document().replace(b"June 30", b"June 29"))


def test_statement_total_takes_precedence_over_partial_expense():
    document = _document("""
      <table>
        <tr><td>Depreciation and amortization excluding cost of sales</td>
          <td><ix:nonFraction name="us-gaap:DepreciationAndAmortization" contextRef="ytd" unitRef="u">30</ix:nonFraction></td></tr>
      </table>
      <table>
        <tr><td>Depreciation and amortization</td>
          <td><ix:nonFraction name="us-gaap:DepreciationDepletionAndAmortization" contextRef="ytd" unitRef="u">40</ix:nonFraction></td></tr>
        <tr><td><ix:nonFraction name="us-gaap:NetCashProvidedByUsedInOperatingActivities" contextRef="ytd" unitRef="u">75</ix:nonFraction></td></tr>
        <tr><td><ix:nonFraction name="us-gaap:NetCashProvidedByUsedInInvestingActivities" contextRef="ytd" unitRef="u">20</ix:nonFraction></td></tr>
      </table>
    """)
    assert read_filing(document).facts["cash_flow_da"] == 40
    mixed = document.replace(b"amortization</td>", b"amortization and impairment</td>")
    assert "cash_flow_da" not in read_filing(mixed).facts
