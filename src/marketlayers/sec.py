import gzip
import json
import os
import re
import time
import urllib.request
import zlib
from collections import defaultdict
from contextlib import contextmanager, nullcontext, suppress
from contextvars import ContextVar
from datetime import date, timedelta
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode

from lxml import etree

from .history import interim_windows
from .interim import (
    DISCOVERY_DAYS,
    InterimMismatch,
    complete_interim,
    currency_codes,
    needs_cover,
    read_interim,
    read_offering,
)
from .models import is_annual
from .reader import FilingMismatch, read_report

_SEC = "https://www.sec.gov"
_INDEX = "https://data.sec.gov/submissions"
_TICKERS = f"{_SEC}/files/company_tickers.json"
_ANNUAL = {"10-K", "20-F", "40-F"}
_WEEK = 7 * 86400
_lock = Lock()
_last = 0.0
_before_request = ContextVar("before_sec_request", default=None)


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
        if check := _before_request.get():
            check()
        time.sleep(max(0, _last + 0.2 - time.monotonic()))
        _last = time.monotonic()
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()


@contextmanager
def _cached(root, url, ttl=_WEEK, *, page=None, fetch=None):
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
    data = fetch() if fetch else _download(url)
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


def _statement_exhibit(index, cover):
    exhibits = []
    for row in etree.HTML(index).iter("tr"):
        cells = [" ".join(cell.itertext()).strip() for cell in row.findall("td")]
        if len(cells) != 5 or not cells[3].startswith("EX-") or "iXBRL" not in cells[2]:
            continue
        name = cells[2].split()[0]
        if re.fullmatch(r"[\w.-]+\.html?", name, re.IGNORECASE):
            exhibits.append((int(cells[4].replace(",", "")), name, cells[1], cells[3]))
    if len(exhibits) > 1:
        text = b" ".join(re.sub(rb"<[^>]+>|&#\d+;", b" ", cover).split()).lower()
        for _, name, label, kind in sorted(exhibits, reverse=True):
            number = re.escape(kind.removeprefix("EX-").encode())
            if "financial statements" in label.lower() or re.search(
                rb"\b"
                + number
                + rb",? (?:[0-9]{4} )?(?:audited )?(?:consolidated )?financial statements",
                text,
            ):
                return name
    return max(exhibits)[1] if exhibits else None


def _location(cik, number, name):
    if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", number) or not re.fullmatch(
        r"[\w.-]+\.html?", name, re.IGNORECASE
    ):
        raise ValueError("Invalid SEC filing location")
    return f"{_SEC}/Archives/edgar/data/{int(cik)}/{number.replace('-', '')}/"


def _search(root, cik, start, today):
    def url(first, last):
        return "https://efts.sec.gov/LATEST/search-index?" + urlencode(
            {
                "ciks": cik,
                "forms": "6-K",
                "dateRange": "custom",
                "startdt": first,
                "enddt": last,
                "q": '"three months" OR "quarter ended" OR "cash flows" OR "three-month"',
            }
        )

    def collect(first, last):
        query = url(first, last)
        split = (last - first).days > 90
        for attempt in range(3):
            try:
                raw = _download(query)
                if raw.startswith(b"\x1f\x8b"):
                    raw = gzip.decompress(raw)
                page = json.loads(raw)["hits"]
                rows = page["hits"]
                total = page.get("total", {})
                if (
                    total.get("value", len(rows)) <= len(rows)
                    and total.get("relation") != "gte"
                ):
                    return rows
                if first == last:
                    raise ValueError(f"Incomplete SEC search for {cik} on {first}")
                break
            except HTTPError as exc:
                if exc.code != 500 or attempt == 2 and not split:
                    raise
        middle = first + (last - first) // 2
        return collect(first, middle) + collect(middle + timedelta(days=1), last)

    with _cached(
        root,
        url(start, today),
        3600,
        page={"complete_search": 1},
        fetch=lambda: json.dumps(collect(start, today)).encode(),
    ) as raw:
        return json.loads(raw)


def _candidates(hits, cik, windows, currency, interims):
    choices = defaultdict(list)
    for i, hit in enumerate(hits):
        meta = hit["_source"]
        if cik not in meta["ciks"] or meta["form"] != "6-K":
            continue
        number, _, name = hit["_id"].partition(":")
        if number != meta["adsh"] or not re.fullmatch(
            r"[\w.-]+\.html?", name, re.IGNORECASE
        ):
            continue
        filed = date.fromisoformat(meta["file_date"])
        if windows:
            end = next(
                (e for e in windows if 0 <= (filed - e).days <= DISCOVERY_DAYS), None
            )
        else:
            end = (filed.year, (filed.month - 1) // 3)
        if not end:
            continue
        label = (meta.get("file_description") or "").lower()
        codes = currency_codes(label)
        if codes and currency not in codes:
            continue
        description = name.lower() + " " + label
        statement = re.search(
            r"financial[ _-]*(?:stat|rep)|interim[ _-]*rep|consolidated(?:f|rep)|(?:^|[^a-z])fs(?:[^a-z]|$)",
            description,
        )
        other = re.search(
            r"present|mda|md&a|management.?s?\s*disc|certif|slides|transcript|investor|meeting|unconsolidated|standalone|supplement",
            description,
        )
        primary, tagged = interims.get(number, (None, False))
        rank = bool(other), not statement, not codes, not tagged, i
        choices[end].append((rank, filed, primary, number, name))
    return choices


class Filings:
    def __init__(self, ticker, cache_dir, currency):
        ticker = ticker.strip().upper().replace(".", "-")
        if not re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", ticker):
            raise ValueError("Invalid ticker")
        self.root = (
            Path(cache_dir or os.getenv("LOCALAPPDATA") or Path.home() / ".cache")
            / "marketlayers"
            / "sec"
        )
        self.ticker = ticker
        self.currency = currency
        self.rows = []
        self.interims = {}
        self.offerings = {}
        self.domestic_registrations = set()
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
        inline = block.get("isInlineXBRL")
        for i, (form, end, number, name) in enumerate(
            zip(
                block["form"],
                block["reportDate"],
                block["accessionNumber"],
                block["primaryDocument"],
                strict=True,
            )
        ):
            if form == "6-K":
                self.interims[number] = name, bool(inline and inline[i] in (1, "1"))
            elif form in {"424B4", "S-1/A", "F-1/A", "S-1", "F-1"}:
                registration = (
                    block["fileNumber"][i] if block.get("fileNumber") else None
                )
                if registration and form.startswith("S-1"):
                    self.domestic_registrations.add(registration)
                entry = (
                    date.fromisoformat(block["filingDate"][i]),
                    number,
                    name,
                    registration,
                )
                if form not in self.offerings or entry > self.offerings[form]:
                    self.offerings[form] = entry
            elif (form in _ANNUAL or form == "10-Q") and end:
                self.rows.append((date.fromisoformat(end), form, number, name))

    @cached_property
    def _offering(self):
        candidates = sorted(
            self.offerings,
            key=lambda form: (form == "424B4", self.offerings[form]),
            reverse=True,
        )
        periodic = {row[0] for row in self.rows}
        for form in candidates:
            filed, number, name, registration = self.offerings[form]
            domestic = form.startswith("S-1") or (
                form == "424B4" and registration in self.domestic_registrations
            )
            url = _location(self.cik, number, name) + name
            with _cached(self.root, url) as document:
                reports = read_offering(
                    document,
                    self.cik,
                    self.issuer,
                    self.currency,
                    filed,
                    periodic,
                    domestic,
                )
            if any(is_annual(r.filing) for r in reports.values()):
                return reports
        return {}

    def recent(self):
        cik = self.cik
        with _cached(self.root, f"{_INDEX}/CIK{cik}.json", 3600) as raw:
            company = json.loads(raw)
            if str(company["cik"]).zfill(10) != cik:
                raise ValueError("SEC submissions do not match ticker")
            self.issuer = company.get("name", "")
            return company["filings"]

    def reports(self, years, *, annual_only=False, endpoints=False):
        cik = self.cik
        if self.files is None:
            filings = self.recent()
            self._extend(filings["recent"])
            self.files = list(reversed(filings["files"]))
            self.files.sort(key=lambda page: page.get("filingTo", ""))
        needed = years if annual_only else years + 1
        while True:
            ends = sorted({end for end, form, _, _ in self.rows if form in _ANNUAL})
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
        offering = self._offering if not ends and self.offerings and self.issuer else {}
        if offering:
            ends = [d for d, r in offering.items() if is_annual(r.filing)]
        if annual_only:
            selected = ends[-years:]
            if endpoints:
                selected = [
                    end
                    for end in ends[:-1]
                    if 364 * (years - 1) <= (ends[-1] - end).days <= 371 * (years - 1)
                ]
                if len(selected) != 1:
                    return
            if offering:
                yield from (offering[end] for end in selected)
            else:
                for entry in sorted(self.rows):
                    if entry[1] in _ANNUAL and entry[0] in selected:
                        yield self._report(entry)
            return
        cutoff = ends[-years - 1] if len(ends) > years else date.min
        reports = [self._report(row) for row in self.rows if row[0] > cutoff]
        reports.extend(r for d, r in offering.items() if d > cutoff)
        reports.sort(key=lambda r: r.filing.end)
        yield from reports
        if self.interims:
            yield from self._interims(reports, years)

    def _interims(self, reports, years):
        today = date.today()
        windows = interim_windows(reports, today)
        if not windows and any(is_annual(r.filing) for r in reports):
            return
        since = min(windows) if windows else date(today.year - years, today.month, 1)
        hits = _search(self.root, self.cik, since, today)
        seen = {r.filing.end for r in reports}
        yield from self._select_interims(hits, windows, seen)

    def _select_interims(self, hits, windows, seen, capture=None):
        for end, choices in _candidates(
            hits, self.cik, windows, self.currency, self.interims
        ).items():
            start, year = windows.get(end, (None, None))
            paired_cover = None
            selected = accession = None
            for (other, *_), filed, primary, number, name in sorted(choices)[:2]:
                if selected and number != accession:
                    break
                if paired_cover == (number, name):
                    continue
                base = _location(self.cik, number, name)
                with _cached(self.root, base + name) as document:
                    if primary and primary != name and needs_cover(document):
                        paired_cover = number, primary
                        url = _location(self.cik, number, primary) + primary
                        source = _cached(self.root, url)
                    else:
                        source = nullcontext(None)
                    with source as cover:
                        issue = None
                        try:
                            row = read_interim(
                                document,
                                self.cik,
                                self.currency,
                                end if start else filed,
                                cover,
                                start=start,
                                year=year,
                            )
                        except InterimMismatch:
                            if capture is not None:
                                raise
                            continue
                        except (ValueError, etree.XMLSyntaxError) as error:
                            if capture is not None and not isinstance(
                                error, FilingMismatch
                            ):
                                issue = str(error)
                                row = None
                            elif selected:
                                break
                            else:
                                raise
                        if capture is not None and (row or not other):
                            if not row and not issue:
                                issue = "No usable interim period"
                            capture(name, document, primary, cover, issue)
                if not row or row.filing.end in seen:
                    continue
                if selected:
                    selected = complete_interim(selected, row)
                    break
                selected, accession = row, number
                if "total_assets" in row.filing.facts:
                    break
            if selected:
                seen.add(selected.filing.end)
                yield selected

    def _report(self, entry, capture=None):
        if entry in self.loaded:
            return self.loaded[entry]
        root, cik = self.root, self.cik
        end, form, number, name = entry
        base = _location(cik, number, name)
        with _cached(root, base + name) as document:
            linked = None
            if form == "10-K":
                stem = Path(name).stem
                other = (stem[:-3] if stem.endswith("_d2") else stem + "_d2") + ".htm"
                if re.search(
                    rb"""href\s*=\s*['"]""" + re.escape(other.encode()) + rb"""['"]""",
                    document,
                ):
                    linked = other
            elif form in _ANNUAL and not re.search(rb""":Assets['"]""", document):
                with _cached(root, base + number + "-index.htm") as index:
                    linked = _statement_exhibit(index, document)
            with (
                _cached(root, base + linked) if linked else nullcontext(None) as report
            ):
                try:
                    row = read_report(document, report, currency=self.currency)
                except FilingMismatch:
                    raise
                except (ValueError, etree.XMLSyntaxError) as error:
                    if capture is None:
                        raise
                    capture(name, document, linked, report, str(error))
                    return
                if row.filing.cik != cik or row.filing.end != end.isoformat():
                    raise ValueError("Filing does not match SEC issuer and report date")
        if capture is not None:
            capture(
                name,
                document,
                linked,
                report,
                None if row.filing.facts else "No extracted facts",
            )
        self.loaded[entry] = row
        return row
