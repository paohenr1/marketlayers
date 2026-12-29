import gzip
import json
import os
import re
import time
import urllib.request
import zlib
from contextlib import contextmanager, nullcontext
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

_SEC = "https://www.sec.gov"
_INDEX = "https://data.sec.gov/submissions"
_WEEK = 7 * 86400
_lock = Lock()
_last = 0.0


def _download(url):
    global _last
    contact = os.getenv("SEC_CONTACT_EMAIL", "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", contact):
        raise ValueError("Set SEC_CONTACT_EMAIL to your contact email for SEC requests")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": f"MarketLayers {contact}", "Accept-Encoding": "gzip"},
    )
    with _lock:
        time.sleep(max(0, _last + 0.2 - time.monotonic()))
        _last = time.monotonic()
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    return gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw


@contextmanager
def _cached(root, url, ttl=_WEEK):
    path = root / (sha256(url.encode()).hexdigest()[:32] + ".gz")
    try:
        if time.time() - path.stat().st_mtime < ttl:
            data = gzip.decompress(path.read_bytes())
        else:
            data = None
    except (FileNotFoundError, gzip.BadGzipFile, EOFError, zlib.error):
        data = None
    if data:
        yield data
        return
    data = _download(url)
    yield data
    with TemporaryDirectory(dir=root) as folder:
        staged = Path(folder) / "download"
        staged.write_bytes(gzip.compress(data, compresslevel=1))
        staged.replace(path)


def _filings(root, cik, years):
    with _cached(root, f"{_INDEX}/CIK{cik}.json", 3600) as raw:
        company = json.loads(raw)
        if str(company["cik"]).zfill(10) != cik:
            raise ValueError("SEC submissions do not match ticker")
        filings = company["filings"]
    block = filings["recent"]
    rows = []
    files = iter(filings["files"])
    while True:
        rows.extend(
            (date.fromisoformat(end), form, number, name)
            for form, end, number, name in zip(
                block["form"],
                block["reportDate"],
                block["accessionNumber"],
                block["primaryDocument"],
                strict=True,
            )
            if form in ("10-K", "10-Q") and end
        )
        annual = sorted({end for end, form, _, _ in rows if form == "10-K"})
        if len(annual) > years:
            return sorted(row for row in rows if row[0] > annual[-years - 1])
        older = next(files, None)
        if older is None:
            break
        filename = older["name"]
        if not re.fullmatch(rf"CIK{cik}-submissions-[0-9]+\.json", filename):
            raise ValueError("Invalid SEC submissions filename")
        with _cached(root, f"{_INDEX}/{filename}", 3600) as raw:
            block = json.loads(raw)
    return sorted(rows)


def reports(ticker, years, cache_dir, read):
    ticker = ticker.strip().upper().replace(".", "-")
    if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", ticker):
        raise ValueError("Invalid ticker")
    if type(years) is not int or years < 1:
        raise ValueError("years must be a positive integer")
    root = (
        Path(cache_dir or os.getenv("LOCALAPPDATA") or Path.home() / ".cache")
        / "marketlayers"
        / "sec"
    )
    root.mkdir(parents=True, exist_ok=True)
    expiry = time.time() - _WEEK
    for path in root.glob("*.gz"):
        if re.fullmatch(r"[0-9a-f]{32}\.gz", path.name):
            try:
                if path.stat().st_mtime < expiry:
                    path.unlink()
            except FileNotFoundError:
                pass
    with _cached(root, f"{_SEC}/files/company_tickers.json", 86400) as raw:
        matches = {
            str(entry["cik_str"]).zfill(10)
            for entry in json.loads(raw).values()
            if entry["ticker"] == ticker
        }
    if len(matches) != 1:
        raise ValueError(f"Unknown or ambiguous SEC ticker {ticker}")
    cik = matches.pop()
    for end, form, number, name in _filings(root, cik, years):
        if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", number) or not re.fullmatch(
            r"[\w.-]+\.html?", name, re.IGNORECASE
        ):
            raise ValueError("Invalid SEC filing location")
        base = f"{_SEC}/Archives/edgar/data/{int(cik)}/{number.replace('-', '')}/"
        with _cached(root, base + name) as document:
            linked = Path(name).stem + "_d2.htm"
            extra = form == "10-K" and re.search(
                rb"""href\s*=\s*['"]""" + re.escape(linked.encode()) + rb"""['"]""",
                document,
            )
            with _cached(root, base + linked) if extra else nullcontext(None) as report:
                row = read((document, report) if report else document)
                if row.filing.cik != cik or row.filing.end != end.isoformat():
                    raise ValueError("Filing does not match SEC issuer and report date")
        yield row
