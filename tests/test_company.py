import time
from decimal import Decimal
from io import BytesIO
from json import dumps
from types import SimpleNamespace

import pytest

from marketlayers import Company, calculate_metrics
from marketlayers.collect import main

ANNUAL = b"""
<html xmlns:x="http://www.xbrl.org/2003/instance"
      xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
      xmlns:g="http://fasb.org/us-gaap/2025"
      xmlns:dei="http://xbrl.sec.gov/dei/2025"
      xmlns:i="http://www.xbrl.org/2003/iso4217">
<x:unit id="usd"><x:measure>i:USD</x:measure></x:unit>
<x:context id="y"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">123</x:identifier></x:entity>
<x:period><x:startDate>2025-01-01</x:startDate><x:endDate>2025-12-31</x:endDate></x:period></x:context>
<ix:nonNumeric name="dei:DocumentPeriodEndDate" contextRef="y">2025-12-31</ix:nonNumeric>
<ix:nonFraction name="g:Revenues" contextRef="y" unitRef="usd">100</ix:nonFraction>
<ix:nonFraction name="g:GrossProfit" contextRef="y" unitRef="usd">40</ix:nonFraction>
<ix:nonFraction name="g:CostOfRevenue" contextRef="y" unitRef="usd">59</ix:nonFraction>
<x:context id="close"><x:entity><x:identifier>123</x:identifier></x:entity>
<x:period><x:instant>2025-12-31</x:instant></x:period></x:context>
<ix:nonFraction name="g:NetIncomeLoss" contextRef="y" unitRef="usd">10</ix:nonFraction>
<ix:nonFraction name="g:OperatingIncomeLoss" contextRef="y" unitRef="usd">20</ix:nonFraction>
<ix:nonFraction name="g:Assets" contextRef="close" unitRef="usd">200</ix:nonFraction>
<ix:nonFraction name="g:StockholdersEquity" contextRef="close" unitRef="usd">80</ix:nonFraction>
<ix:nonFraction name="g:DebtCurrent" contextRef="close" unitRef="usd">20</ix:nonFraction>
</html>"""


def test_collection_retries_failed_filings_and_skips_archived_ones(
    tmp_path, monkeypatch
):
    roster = tmp_path / "roster.csv"
    roster.write_text("ticker,cik,currency\nEX,0000000123,USD\n")
    archive = tmp_path / "history"
    archive.mkdir()
    old = archive / "0000000123-25-000001.htm"
    old.write_bytes(b"existing original")
    recent = {
        "form": ["10-K", "10-Q", "10-K"],
        "filingDate": ["2026-02-01", "2025-11-01", "2025-02-01"],
        "reportDate": ["2025-12-31", "2025-09-30", "2024-12-31"],
        "accessionNumber": [
            "0000000123-26-000001",
            "0000000123-25-000002",
            "0000000123-25-000001",
        ],
        "primaryDocument": ["annual.htm", "quarter.htm", "older.htm"],
    }
    index = dumps({"cik": 123, "filings": {"recent": recent}}).encode()
    responses = {
        "CIK0000000123.json": index,
        "annual.htm": ANNUAL.replace(b">123<", b">999<"),
    }
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(
        "marketlayers.sec._download", lambda url: responses.pop(url.split("/")[-1])
    )
    monkeypatch.setattr(
        "sys.argv", ["collect", str(roster), str(archive), "--since", "2025-01-01"]
    )
    assert main() == 1
    assert list(archive.glob("*.htm")) == [old]
    assert not list(archive.glob("*/annual.htm"))
    original = b"<html><body>Unaudited quarterly results</body></html>"
    responses["quarter.htm"] = original
    responses["annual.htm"] = ANNUAL
    assert main() == 0
    (quarter,) = archive.glob("*/quarter.htm")
    assert quarter.read_bytes() == original
    assert "quarter.htm" in (quarter.parent / "extraction.txt").read_text()
    (saved,) = archive.glob("*/annual.htm")
    assert saved.read_bytes() == ANNUAL
    assert Company(saved).gross_margin() == Decimal("0.40")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "fresh"))
    responses["CIK0000000123.json"] = index
    assert main() == 0
    assert old.read_bytes() == b"existing original"


def test_collection_resumes_mid_issuer_without_rechecking_completed_issuers(
    tmp_path, monkeypatch
):
    roster = tmp_path / "roster.csv"
    roster.write_text("ticker,cik,currency\nAA,0000000122,USD\nEX,0000000123,USD\n")
    archive = tmp_path / "history"
    recent = {
        "form": ["10-K"],
        "filingDate": ["2026-02-01"],
        "reportDate": ["2025-12-31"],
        "accessionNumber": ["0000000123-26-000001"],
        "primaryDocument": ["annual.htm"],
    }
    empty = {key: [] for key in recent}
    index = dumps({"cik": 123, "filings": {"recent": recent}}).encode()
    responses = {
        "CIK0000000122.json": dumps(
            {"cik": 122, "filings": {"recent": empty}}
        ).encode(),
        "CIK0000000123.json": index,
        "annual.htm": ANNUAL,
    }

    def serve(request, timeout):
        return BytesIO(responses.pop(request.full_url.split("/")[-1]))

    monkeypatch.setattr("urllib.request.urlopen", serve)
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "test@example.org")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    command = [
        "collect",
        str(roster),
        str(archive),
        "--since",
        "2026-01-01",
        "--max-requests",
        "2",
    ]
    monkeypatch.setattr("sys.argv", command)
    assert main() == 3
    assert list(responses) == ["annual.htm"]
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cold"))
    responses["CIK0000000123.json"] = index
    command[-1] = "1"
    assert main() == 3
    assert list(responses) == ["annual.htm"]
    assert main() == 0
    (saved,) = archive.glob("*/annual.htm")
    assert saved.read_bytes() == ANNUAL


def test_local_and_ticker_results_share_one_cached_filing(tmp_path, monkeypatch):
    requests = []
    index = {
        "form": ["10-K", "40-F"],
        "reportDate": ["2025-12-31", "2024-12-31"],
        "accessionNumber": ["0000000123-26-000001", "0000000123-25-000001"],
        "primaryDocument": ["annual.htm", "older.htm"],
    }
    documents = {
        "company_tickers.json": dumps({"0": {"ticker": "EX", "cik_str": 123}}).encode(),
        "CIK0000000123.json": dumps(
            {"cik": 123, "filings": {"recent": index, "files": []}}
        ).encode(),
        "annual.htm": ANNUAL.replace(b">123<", b">456<"),
    }

    def serve(request, timeout):
        name = request.full_url.split("/")[-1]
        requests.append(name)
        return BytesIO(documents[name])

    clock = [10.0]

    def advance(delay):
        clock[0] += delay

    monkeypatch.setattr("marketlayers.sec._last", 0.0)
    monkeypatch.setattr(
        "marketlayers.sec.time",
        SimpleNamespace(monotonic=lambda: clock[0], sleep=advance, time=time.time),
    )
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "test@example.org")
    monkeypatch.setattr("urllib.request.urlopen", serve)
    path = tmp_path / "annual.htm"
    path.write_bytes(ANNUAL)
    local = Company(path)
    assert Company(tmp_path.glob("*.htm")).annual() == Company([ANNUAL]).annual()
    company = Company("EX", cache_dir=tmp_path)
    assert local.gross_margin() == Decimal("0.40")
    assert not requests
    with pytest.raises(ValueError, match="issuer"):
        company.annual()
    documents["annual.htm"] = ANNUAL.replace(
        b"</html>",
        b"""
        <x:unit id="other"><x:measure>i:CAD</x:measure></x:unit>
        <ix:nonFraction name="g:Revenues" contextRef="y" unitRef="other">120</ix:nonFraction>
        <ix:nonFraction name="g:GrossProfit" contextRef="y" unitRef="other">30</ix:nonFraction>
        </html>""",
    )
    assert company.gross_margin() == local.gross_margin()
    assert company.roa() == Decimal(".05")
    assert company.roe() == Decimal(".125")
    assert company.roic() == Decimal(".158")
    assert calculate_metrics(company.annual()[0])["gross_margin"] == Decimal("0.40")
    assert Company("EX", cache_dir=tmp_path).annual() == local.annual()
    cad = Company("EX", cache_dir=tmp_path, currency="cad")
    assert cad.currency == cad.annual()[0].currency == "CAD"
    assert cad.gross_margin() == Decimal("0.25")
    assert requests == [*documents, "annual.htm"]

    namespace = b'xmlns:ex="https://example.org/20241231"'
    cover = ANNUAL.split(b"<ix:nonFraction", 1)[0] + b"</html>"
    documents["older.htm"] = cover.replace(b"<html", b"<html " + namespace).replace(
        b"2025", b"2024"
    )
    documents["0000000123-25-000001-index.htm"] = b"""
    <table><tr><td>2</td><td>Management Discussion</td>
    <td><a>discussion.htm</a> iXBRL</td><td>EX-99.1</td><td>1400</td></tr>
    <tr><td>3</td><td>Financial Statements</td>
    <td><a>accounts.htm</a> iXBRL</td><td>EX-99.2</td><td>900</td></tr></table>"""
    documents["accounts.htm"] = b"""
    <html xmlns:ex="https://example.org/20241231"
          xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
          xmlns:f="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full">
      <ix:nonFraction name="f:Revenue" contextRef="y" unitRef="usd"
                      format="ixt:num-comma-decimal">80,50</ix:nonFraction>
      <ix:nonFraction name="f:CostOfSales" contextRef="y" unitRef="usd">60</ix:nonFraction>
    </html>"""
    prior, latest = Company("EX", years=2, cache_dir=tmp_path).annual()
    assert latest == local.annual()[0]
    assert prior.end == "2024-12-31"
    assert calculate_metrics(prior)["gross_profit"] == Decimal("20.50")


@pytest.mark.parametrize(
    "day, expected",
    [(b"June 30", "2025-06-30"), (b"July 7", "2025-07-07"), (b"July 8", None)],
)
def test_interim_results_use_the_reported_quarter_and_selected_currency(
    tmp_path, monkeypatch, day, expected
):
    number = "0000000123-25-000002"
    recent = {
        "form": ["10-K", "6-K"],
        "reportDate": ["2025-12-31", "2025-08-15"],
        "accessionNumber": ["0000000123-26-000001", number],
        "primaryDocument": ["annual.htm", "cover.htm"],
    }
    hit = {
        "_id": number + ":results.htm",
        "_source": {
            "ciks": ["0000000123"],
            "adsh": number,
            "form": "6-K",
            "file_date": "2025-08-15",
        },
    }
    documents = {
        "company_tickers.json": dumps({"0": {"ticker": "EX", "cik_str": 123}}).encode(),
        "CIK0000000123.json": dumps(
            {"cik": 123, "filings": {"recent": recent, "files": []}}
        ).encode(),
        "annual.htm": ANNUAL,
        "search-index": dumps({"hits": {"hits": [hit]}}).encode(),
        "results.htm": b"""
        <p>Condensed consolidated statements of income (in millions)</p>
        <table>
        <tr><th></th><th colspan="2">Three months ended June 30</th><th colspan="2">Six months ended June 30</th></tr>
        <tr><th></th><th colspan="2">2025</th><th colspan="2">2025</th></tr>
        <tr><th></th><th>RMBm</th><th>USDm</th><th>RMB</th><th>US$</th></tr>
        <tr><td>Revenue</td><td>91</td><td>13</td><td>175</td><td>25</td></tr>
        <tr><td>Gross profit</td><td>35</td><td>5</td><td>63</td><td>9</td></tr>
        <tr><td>Operating (loss)/profit</td><td>(7)</td><td>(1)</td><td>14</td><td>2</td></tr>
        <tr><td>Basic earnings per share</td></tr>
        <tr><td>Profit for the period</td><td>0.70</td><td>0.10</td><td>1.40</td><td>0.20</td></tr>
        <tr><td>Total comprehensive income</td><td>21</td><td>3</td><td>28</td><td>4</td></tr>
        <tr><td>Owners of the company</td><td>14</td><td>2</td><td>21</td><td>3</td></tr>
        </table>
        <p>Consolidated statements of operations Three months ended
        June 30, June 30, (in millions US$) 2025 2024
        Revenue 13 11 Income tax expense 3 2 Net income 4</p>
        <p>Consolidated statements of operations Three months ended
        June 30, June 30, (in millions US$) 2025 2024
        Revenue 6 5 Net income 2 1</p>""".replace(b"June 30", day),
    }

    def download(url):
        return documents.pop(url.partition("?")[0].rsplit("/", 1)[1])

    monkeypatch.setattr("marketlayers.sec._download", download)
    company = Company("EX", cache_dir=tmp_path)
    assert company.annual()[0].facts["revenue"] == 100
    assert "search-index" in documents
    *interims, close = company.quarterly()
    assert (close.start, close.end) == ("2025-10-01", "2025-12-31")
    assert close.facts["total_assets"] == 200
    assert "revenue" not in close.facts
    if expected is None:
        assert not interims
        return
    (quarter,) = interims
    assert (quarter.start, quarter.end) == ("2025-04-01", expected)
    assert quarter.facts == {
        "revenue": 13000000,
        "gross_profit": 5000000,
        "operating_income": -1000000,
        "income_tax": 3000000,
    }
    assert not quarter.calculated
