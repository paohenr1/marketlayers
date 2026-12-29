import io
import json
import os

import pytest
from test_company import filing

from marketlayers import Company, calculate_metrics


def fake_sec(monkeypatch):
    monkeypatch.setattr("marketlayers.sec.time.sleep", lambda _: None)
    calls = []
    documents = {
        "company_tickers.json": {"0": {"ticker": "ABC", "cik_str": 123}},
        "CIK0000000123.json": {
            "cik": "123",
            "filings": {
                "recent": {
                    "form": ["10-Q", "10-K/A", "10-K", "8-K"],
                    "reportDate": [
                        "2024-03-31",
                        "2023-12-31",
                        "2023-12-31",
                        "2023-10-31",
                    ],
                    "accessionNumber": [
                        f"0000000123-24-00000{i}" for i in range(4, 0, -1)
                    ],
                    "primaryDocument": ["q.htm", "cover.htm", "year.htm", "other.htm"],
                },
                "files": [{"name": "CIK0000000123-submissions-001.json"}],
            },
        },
        "CIK0000000123-submissions-001.json": {
            "form": ["10-Q", "10-K"],
            "reportDate": ["2023-09-30", "2022-12-31"],
            "accessionNumber": ["0000000123-23-000003", "0000000123-23-000001"],
            "primaryDocument": ["nine.htm", "old.htm"],
        },
        "nine.htm": filing("2023-09-30", 750, 65),
        "year.htm": filing("2023-12-31", 1000, 100),
        "q.htm": filing("2023-03-31", 260, 20).replace(b"2023-", b"2024-"),
        "old.htm": filing("2023-12-31", 850, 80).replace(b"2023-", b"2022-"),
    }

    def serve(req, timeout):
        assert "user@example.org" in req.get_header("User-agent")
        calls.append(req.full_url)
        data = documents[req.full_url.split("/")[-1]]
        return io.BytesIO(
            data if isinstance(data, bytes) else json.dumps(data).encode()
        )

    monkeypatch.setenv("SEC_CONTACT_EMAIL", "user@example.org")
    monkeypatch.setattr("urllib.request.urlopen", serve)
    return calls, documents


def test_history_downloads_once_and_refreshes_only_the_index(tmp_path, monkeypatch):
    calls, _ = fake_sec(monkeypatch)
    company = Company("abc", cache_dir=tmp_path)
    assert not calls and not list(tmp_path.iterdir())
    assert company.cik == "0000000123"
    assert len(calls) == 1
    assert company.gross_margin() is not None
    assert [url.split("/")[-1] for url in calls[1:]] == [
        "CIK0000000123.json",
        "year.htm",
    ]
    assert company.free_cash_flow() is None
    assert len(calls) == 3
    assert [y.end for y in company.annual()] == ["2023-12-31"]
    assert [q.facts["operating_cash_flow"] for q in company.quarterly()] == [35, 20]
    assert (
        "https://www.sec.gov/Archives/edgar/data/123/000000012324000002/year.htm"
        in calls
    )
    assert len(calls) == 6
    calls.clear()
    assert Company("ABC", cache_dir=tmp_path).quarterly() == company.quarterly()
    assert not calls
    for file in tmp_path.rglob("*.gz"):
        os.utime(file, (file.stat().st_mtime - 3700,) * 2)
    Company("ABC", cache_dir=tmp_path).quarterly()
    assert len(calls) == 2 and all("/submissions/" in u for u in calls)
    calls.clear()
    older = Company("ABC", years=2, cache_dir=tmp_path)
    assert len(older.annual()) == 2
    assert len(calls) == 1 and calls[0].endswith("/old.htm")
    assert calculate_metrics(older.annual()[-1]) == calculate_metrics(
        company.annual()[-1]
    )


def test_bad_filing_cannot_poison_cache(tmp_path, monkeypatch):
    _, documents = fake_sec(monkeypatch)
    company = Company("ABC", cache_dir=tmp_path)
    correct = documents["year.htm"]
    for bad in (
        correct.replace(b"0000000123", b"0000000999"),
        filing("2023-06-30", 500, 50),
    ):
        documents["year.htm"] = bad
        with pytest.raises(ValueError, match="match"):
            company.annual()
    documents["year.htm"] = correct
    assert company.annual()[0].facts["revenue"] == 1_000_000_000


def test_invalid_input_makes_no_filing_requests(tmp_path, monkeypatch):
    calls, _ = fake_sec(monkeypatch)
    with pytest.raises(ValueError, match="years"):
        Company("ABC", years=0, cache_dir=tmp_path)
    for ticker in ("../bad", "", "a/b"):
        with pytest.raises(ValueError):
            Company(ticker, cache_dir=tmp_path)
    assert not calls
    with pytest.raises(ValueError, match="ticker"):
        Company("UNKNOWN", cache_dir=tmp_path).annual()
    assert len(calls) == 1
    monkeypatch.delenv("SEC_CONTACT_EMAIL")
    with pytest.raises(ValueError, match="SEC_CONTACT_EMAIL"):
        Company("ABC", cache_dir=tmp_path).annual()
    assert len(calls) == 1


def test_cache_expires_unused_year_and_repairs_damaged_filing(tmp_path, monkeypatch):
    import gzip

    calls, docs = fake_sec(monkeypatch)
    docs["year.htm"] = docs["year.htm"].replace(
        b'<ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities"',
        b'<ix:nonFraction name="g:PaymentsToAcquirePropertyPlantAndEquipment" contextRef="year" unitRef="money">30</ix:nonFraction><ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities"',
    )
    company = Company("ABC", years=2, cache_dir=tmp_path)
    assert company.free_cash_flow() == 70
    assert len(calls) == 3
    assert company.gross_margin() is not None
    assert len(calls) == 3
    assert len(company.annual()) == 2
    assert len(calls) == 5
    cached = {gzip.decompress(f.read_bytes()): f for f in tmp_path.rglob("*.gz")}
    old = cached[docs["old.htm"]]
    os.utime(old, (1_600_000_000,) * 2)
    cached[docs["year.htm"]].write_bytes(b"damaged")
    calls.clear()
    assert Company("ABC", cache_dir=tmp_path).free_cash_flow() == 70
    assert not old.exists()
    assert len(calls) == 1 and calls[0].endswith("/year.htm")


def test_growth_fetches_only_annual_endpoints(tmp_path, monkeypatch):
    from decimal import Decimal

    calls, docs = fake_sec(monkeypatch)
    older = docs["CIK0000000123-submissions-001.json"]
    for field, value in zip(
        older, ["10-K", "2021-12-31", "0000000123-22-000001", "first.htm"], strict=True
    ):
        older[field].append(value)
    docs["first.htm"] = filing("2023-12-31", 640, 60).replace(b"2023-", b"2021-")
    company = Company("ABC", cache_dir=tmp_path)
    assert company.revenue_cagr(years=2) == Decimal("0.25")
    assert sorted(url.split("/")[-1] for url in calls if url.endswith(".htm")) == [
        "first.htm",
        "year.htm",
    ]
    assert company.revenue_cagr(years=3) is None
    local = Company([docs["first.htm"], docs["year.htm"]])
    assert local.revenue_cagr(2) == Decimal("0.25")
    assert local.revenue_cagr(1) is None
    with pytest.raises(ValueError, match="years"):
        company.revenue_cagr(0)
    assert len(company.annual()) == 1


def test_growth_needs_matching_endpoints_not_intervening_annual_filings(
    tmp_path, monkeypatch
):
    from decimal import Decimal

    calls, docs = fake_sec(monkeypatch)
    older = docs["CIK0000000123-submissions-001.json"]
    older["reportDate"][1] = "2021-12-31"
    docs["old.htm"] = filing("2023-12-31", 640, 60).replace(b"2023-", b"2021-")
    company = Company("ABC", cache_dir=tmp_path)
    assert company.revenue_cagr(years=2) == Decimal("0.25")
    assert sorted(url.split("/")[-1] for url in calls if url.endswith(".htm")) == [
        "old.htm",
        "year.htm",
    ]


@pytest.mark.parametrize("opening", [True, False])
def test_company_returns_reuse_the_opening_balance(tmp_path, monkeypatch, opening):
    from decimal import Decimal

    calls, docs = fake_sec(monkeypatch)

    def facts(context, values):
        return "".join(
            f'<ix:nonFraction name="g:{tag}" contextRef="{context}" unitRef="money">{value}</ix:nonFraction>'
            for tag, value in values.items()
        ).encode()

    income = facts(
        "year",
        {
            "OperatingIncomeLoss": 4000,
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": 4000,
            "IncomeTaxExpenseBenefit": 800,
            "ProfitLoss": 3200,
            "NetIncomeLoss": 3200,
        },
    )
    closing = facts(
        "closing",
        {
            "StockholdersEquity": 16000,
            "DebtCurrent": 1000,
            "LongTermDebtNoncurrent": 3000,
        },
    )
    start = {
        "StockholdersEquity": 14000,
        "DebtCurrent": 1000,
        "LongTermDebtNoncurrent": 1000,
    }
    comparative = b"""<x:context id="open">
        <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier></x:entity>
        <x:period><x:instant>2022-12-31</x:instant></x:period>
    </x:context>""" + facts("open", {"Assets": 68000, **start})
    docs["year.htm"] = docs["year.htm"].replace(
        b"</html>", income + closing + (comparative if opening else b"") + b"</html>"
    )
    docs["old.htm"] = (
        docs["old.htm"]
        .replace(b"92000", b"68000")
        .replace(b"</html>", facts("closing", start) + b"</html>")
    )
    company = Company("ABC", cache_dir=tmp_path)
    assert company.roic() == Decimal(3200) / 18000
    assert company.roe() == Decimal(3200) / 15000
    assert company.roa() == Decimal("0.04")
    assert company.roic() == Decimal(3200) / 18000
    assert [url.split("/")[-1] for url in calls if url.endswith(".htm")] == (
        ["year.htm"] if opening else ["year.htm", "old.htm"]
    )
    local = Company([docs["old.htm"], docs["year.htm"]])
    assert local.roic() == company.roic()
    if not opening:
        gap = Company([docs["old.htm"].replace(b"2022-", b"2021-"), docs["year.htm"]])
        assert gap.roa() is None and gap.roe() is None
        assert gap.roic() == Decimal("0.16")
    else:
        partial = docs["year.htm"].replace(
            facts("open", {"DebtCurrent": 1000, "LongTermDebtNoncurrent": 1000}), b""
        )
        assert Company([docs["old.htm"], partial]).roic() == company.roic()
        revised = Company([docs["old.htm"], partial.replace(b"14000", b"12000")])
        assert revised.roe() == Decimal(3200) / 14000
        assert revised.roic() == Decimal("0.16")
