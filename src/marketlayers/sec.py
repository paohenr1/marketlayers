import gzip
import json
import os
import re
import time
import urllib.request
import zlib
from contextlib import contextmanager, nullcontext, suppress
from datetime import date
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .reader import read_report

_SEC = "https://www.sec.gov"
_INDEX = "https://data.sec.gov/submissions"
_TICKERS = f"{_SEC}/files/company_tickers.json"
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
            return response.read()


@contextmanager
def _cached(root, url, ttl=_WEEK, *, page=None):
    key = url if page is None else url + json.dumps(page, sort_keys=True)
    path = root / (sha256(key.encode()).hexdigest()[:32] + ".gz")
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
    if data.startswith(b"\x1f\x8b"):
        yield gzip.decompress(data)
    else:
        yield data
        data = gzip.compress(data, compresslevel=1)
    root.mkdir(parents=True, exist_ok=True)
    if url == _TICKERS:
        expiry = time.time() - _WEEK
        with suppress(FileNotFoundError), os.scandir(root) as files:
            for entry in files:
                if not re.fullmatch(r"[0-9a-f]{32}\.gz", entry.name):
                    continue
                with suppress(FileNotFoundError):
                    if (
                        entry.is_file(follow_symlinks=False)
                        and entry.stat().st_mtime < expiry
                    ):
                        os.unlink(entry.path)
    with TemporaryDirectory(dir=root) as folder:
        staged = Path(folder) / "download"
        staged.write_bytes(data)
        staged.replace(path)


class Filings:
    def __init__(self, ticker, cache_dir):
        ticker = ticker.strip().upper().replace(".", "-")
        if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", ticker):
            raise ValueError("Invalid ticker")
        self.root = (
            Path(cache_dir or os.getenv("LOCALAPPDATA") or Path.home() / ".cache")
            / "marketlayers"
            / "sec"
        )
        self.ticker = ticker
        self.rows = []
        self.files = None
        self.loaded = {}

    @cached_property
    def cik(self):
        with _cached(self.root, _TICKERS, 86400) as raw:
            matches = {
                str(entry["cik_str"]).zfill(10)
                for entry in json.loads(raw).values()
                if entry["ticker"] == self.ticker
            }
        if len(matches) != 1:
            raise ValueError(f"Unknown or ambiguous SEC ticker {self.ticker}")
        return matches.pop()

    def _extend(self, block):
        self.rows += [
            (date.fromisoformat(end), form, number, name)
            for form, end, number, name in zip(
                block["form"],
                block["reportDate"],
                block["accessionNumber"],
                block["primaryDocument"],
                strict=True,
            )
            if form in ("10-K", "10-Q") and end
        ]

    def reports(self, years, *, annual_only=False, endpoints=False):
        cik = self.cik
        if self.files is None:
            with _cached(self.root, f"{_INDEX}/CIK{cik}.json", 3600) as raw:
                company = json.loads(raw)
                if str(company["cik"]).zfill(10) != cik:
                    raise ValueError("SEC submissions do not match ticker")
                filings = company["filings"]
                self._extend(filings["recent"])
                self.files = list(reversed(filings["files"]))
                self.files.sort(key=lambda page: page.get("filingTo", ""))
        needed = years if annual_only else years + 1
        while True:
            ends = sorted({end for end, form, _, _ in self.rows if form == "10-K"})
            enough = (
                ends and (ends[-1] - ends[0]).days >= 364 * (years - 1)
                if endpoints
                else len(ends) >= needed
            )
            if enough or not self.files:
                break
            page = self.files[-1]
            filename = page["name"]
            if not re.fullmatch(rf"CIK{cik}-submissions-[0-9]+\.json", filename):
                raise ValueError("Invalid SEC submissions filename")
            with _cached(self.root, f"{_INDEX}/{filename}", 3600, page=page) as raw:
                self._extend(json.loads(raw))
            self.files.pop()
        if annual_only:
            selected = ends[-years:]
            if endpoints:
                if not ends:
                    return
                last = ends[-1]
                selected = [
                    end
                    for end in ends[:-1]
                    if 364 * (years - 1) <= (last - end).days <= 371 * (years - 1)
                ]
                if len(selected) != 1:
                    return
            entries = (r for r in self.rows if r[1] == "10-K" and r[0] in selected)
        else:
            entries = (
                r for r in self.rows if len(ends) <= years or r[0] > ends[-years - 1]
            )
        for entry in sorted(entries):
            yield self._report(entry)

    def _report(self, entry):
        if entry in self.loaded:
            return self.loaded[entry]
        root, cik = self.root, self.cik
        end, form, number, name = entry
        if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", number) or not re.fullmatch(
            r"[\w.-]+\.html?", name, re.IGNORECASE
        ):
            raise ValueError("Invalid SEC filing location")
        base = f"{_SEC}/Archives/edgar/data/{int(cik)}/{number.replace('-', '')}/"
        with _cached(root, base + name) as document:
            stem = Path(name).stem
            linked = (stem[:-3] if stem.endswith("_d2") else stem + "_d2") + ".htm"
            extra = form == "10-K" and re.search(
                rb"""href\s*=\s*['"]""" + re.escape(linked.encode()) + rb"""['"]""",
                document,
            )
            with _cached(root, base + linked) if extra else nullcontext(None) as report:
                row = read_report(document, report)
                if row.filing.cik != cik or row.filing.end != end.isoformat():
                    raise ValueError("Filing does not match SEC issuer and report date")
        self.loaded[entry] = row
        return row
