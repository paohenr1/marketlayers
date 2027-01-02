import argparse
import csv
import errno
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from lxml import etree

from .models import currency_code
from .sec import _ANNUAL, Filings, _before_request, _search

_ACCESSION = re.compile(r"(?:^|_)([0-9]{10}-[0-9]{2}-[0-9]{6})(?=$|[_.])")


class _RequestLimit(Exception):
    pass


class _Capture:
    def __init__(self):
        self.files = {}
        self.issues = []

    def __call__(self, name, document, linked, companion, issue):
        if issue:
            for filename, data in ((name, document), (linked, companion)):
                if data is not None and not re.match(
                    rb"\s*(?:\xef\xbb\xbf)?\s*<", data
                ):
                    raise ValueError(f"Invalid SEC document: {filename}")
            files = f"{name} + {linked}" if companion is not None else name
            self.issues.append(f"{files}: {issue}")
        self.files[name] = document
        if companion is not None:
            self.files[linked] = companion


def _archive(root, name, originals):
    target = root / name

    def check_existing():
        if target.is_dir() and not target.is_symlink():
            files = list(target.iterdir())
            if (
                all(f.is_file() and not f.is_symlink() for f in files)
                and {f.name: f.read_bytes() for f in files} == originals
            ):
                return False
        raise ValueError(f"Existing archive differs: {target.name}")

    if target.exists() or target.is_symlink():
        return check_existing()
    with TemporaryDirectory(dir=root) as temp:
        bundle = Path(temp) / "filing"
        bundle.mkdir()
        for filename, data in originals.items():
            (bundle / filename).write_bytes(data)
        try:
            bundle.rename(target)
        except OSError as error:
            if error.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                raise
            return check_existing()
    return True


def _updates(source, since, known):
    recent = source.recent()["recent"]
    source._extend(recent)
    pending = {
        number
        for number, filed in zip(
            recent["accessionNumber"], recent["filingDate"], strict=True
        )
        if number not in known and date.fromisoformat(filed) >= since
    }
    undated = [
        number
        for form, end, number in zip(
            recent["form"], recent["reportDate"], recent["accessionNumber"], strict=True
        )
        if number in pending and (form in _ANNUAL or form == "10-Q") and not end
    ]
    for entry in source.rows:
        end, form, number, _ = entry
        if number in pending and number not in known:
            capture = _Capture()
            source._report(entry, capture)
            yield end, form, number, capture

    interims = pending & source.interims.keys()
    if interims:
        groups = defaultdict(list)
        for hit in _search(source.root, source.cik, since, date.today()):
            number = hit["_source"]["adsh"]
            if number in interims:
                groups[number].append(hit)
        for number, hits in groups.items():
            capture = _Capture()
            report = next(source._select_interims(hits, {}, set(), capture), None)
            if capture.files:
                end = (
                    report.filing.end
                    if report
                    else f"filed-{date.fromisoformat(hits[0]['_source']['file_date'])}"
                )
                yield end, "6-K", number, capture
    if undated:
        raise ValueError(f"Missing SEC reportDate: {', '.join(undated)}")


def _has_original(path):
    def original(file):
        return (
            file.suffix.lower() in {".htm", ".html"}
            and not file.is_symlink()
            and file.is_file()
            and file.stat().st_size > 0
        )

    if path.is_symlink():
        return False
    if path.is_dir():
        return any(original(file) for file in path.iterdir())
    return original(path)


def _roster(parser):
    parser.add_argument("roster", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--ticker", action="append", type=str.upper)
    args = parser.parse_args()
    with args.roster.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not {"ticker", "cik", "currency"} <= set(reader.fieldnames or ()):
            parser.error("Expected ticker,cik,currency columns")
        roster = list(reader)
    if any(
        not re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", r["ticker"] or "")
        or not re.fullmatch("[0-9]{10}", r["cik"] or "")
        for r in roster
    ):
        parser.error("Each issuer needs a ticker and a ten-digit CIK")
    if args.ticker:
        missing = set(args.ticker) - {r["ticker"] for r in roster}
        if missing:
            parser.error(f"Unknown tickers: {sorted(missing)}")
        roster = [r for r in roster if r["ticker"] in args.ticker]
    if not roster or len({r["cik"] for r in roster}) != len(roster):
        parser.error("Expected one row per issuer")
    return args, roster


def main():
    parser = argparse.ArgumentParser(description="Collect recent SEC statements")
    parser.add_argument("--since", required=True, type=date.fromisoformat)
    parser.add_argument("--max-requests", type=int, default=1500)
    args, roster = _roster(parser)
    if args.max_requests < 1:
        parser.error("--max-requests must be positive")
    args.archive.mkdir(parents=True, exist_ok=True)
    requests = 0

    def count_request():
        nonlocal requests
        if requests >= args.max_requests:
            raise _RequestLimit
        requests += 1

    token = _before_request.set(count_request)
    try:
        with closing(
            sqlite3.connect(args.archive / ".collection.sqlite3", timeout=0)
        ) as db:
            return _collect(args, roster, db)
    except sqlite3.Error as error:
        print(f"Cannot update collection progress: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Rerun the same command to resume.", file=sys.stderr)
        return 130
    finally:
        _before_request.reset(token)
        print(f"{requests} of {args.max_requests} SEC requests used")


def _collect(args, roster, db):
    db.execute("PRAGMA locking_mode=EXCLUSIVE")
    db.execute("BEGIN EXCLUSIVE")
    db.execute(
        "CREATE TABLE IF NOT EXISTS progress (scan TEXT, cik TEXT, error TEXT, PRIMARY KEY (scan, cik))"
    )
    db.commit()
    selection = sorted((r["cik"], r["ticker"], r["currency"]) for r in roster)
    scan = sha256(f"{args.since}:{selection}".encode()).hexdigest()
    progress = dict(db.execute("SELECT cik, error FROM progress WHERE scan=?", (scan,)))
    known = {
        match[1]
        for path in args.archive.iterdir()
        if (match := _ACCESSION.search(path.name)) and _has_original(path)
    }
    added = incomplete = 0
    paused = None
    for row in sorted(roster, key=lambda r: r["cik"] in progress):
        ticker, cik = row["ticker"], row["cik"]
        if cik in progress and progress[cik] is None:
            continue
        failure = None
        try:
            source = Filings(ticker, None, currency_code(row["currency"] or "USD"))
            source.cik = cik
            for end, form, number, capture in _updates(source, args.since, known):
                name = f"{cik}_{end}_{form}_{number}"
                if capture.issues:
                    capture.files["extraction.txt"] = (
                        "\n".join(capture.issues) + "\n"
                    ).encode()
                saved = _archive(args.archive, name, capture.files)
                known.add(number)
                if saved:
                    added += 1
                    print(ticker, name, flush=True)
                    if capture.issues:
                        incomplete += 1
                        print(ticker, number, *capture.issues, file=sys.stderr)
        except _RequestLimit:
            paused = f"Request limit reached at {ticker}"
            break
        except (OSError, ValueError, etree.XMLSyntaxError, KeyError) as error:
            failure = str(error)
            print(ticker, error, file=sys.stderr)
            if isinstance(error, HTTPError) and error.code in {403, 429}:
                paused = f"SEC returned HTTP {error.code}. Wait before retrying"
        with db:
            db.execute(
                "INSERT OR REPLACE INTO progress VALUES (?, ?, ?)", (scan, cik, failure)
            )
        progress[cik] = failure
        if paused:
            break
    failed = sum(error is not None for error in progress.values())
    remaining = len(roster) - len(progress)
    print(
        f"{len(progress) - failed}/{len(roster)} issuers complete, {remaining} unchecked, "
        f"{failed} failed, {added} new filings, {incomplete} with extraction issues"
    )
    if paused:
        print(f"{paused}. Rerun the same command to resume.", file=sys.stderr)
        return 3
    if failed:
        return 1
    with db:
        db.execute("DELETE FROM progress WHERE scan=?", (scan,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
