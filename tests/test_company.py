from decimal import Decimal
from io import BytesIO
from json import dumps

import pytest

from marketlayers import Company, calculate_metrics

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
</html>"""


def test_local_and_ticker_results_share_one_cached_filing(tmp_path, monkeypatch):
    requests = []
    index = {
        "form": ["10-K"],
        "reportDate": ["2025-12-31"],
        "accessionNumber": ["0000000123-26-000001"],
        "primaryDocument": ["annual.htm"],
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

    monkeypatch.setenv("SEC_CONTACT_EMAIL", "test@example.org")
    monkeypatch.setattr("urllib.request.urlopen", serve)
    local = Company([ANNUAL])
    company = Company("EX", cache_dir=tmp_path)
    assert local.gross_margin() == Decimal("0.40")
    assert not requests
    with pytest.raises(ValueError, match="issuer"):
        company.annual()
    documents["annual.htm"] = ANNUAL
    assert company.gross_margin() == local.gross_margin()
    assert calculate_metrics(company.annual()[0])["gross_margin"] == Decimal("0.40")
    assert Company("EX", cache_dir=tmp_path).annual() == local.annual()
    assert requests == [*documents, "annual.htm"]
