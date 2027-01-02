import argparse
import gzip
import os
import re
import sys
from collections import Counter
from datetime import date
from hashlib import sha256

from lxml import etree

from . import reader
from .collect import _ACCESSION, _roster

_BUCKET = "marketlayers-filings"
_CATEGORIES = {
    "10-K": "Annual",
    "20-F": "Annual",
    "40-F": "Annual",
    "10-Q": "Quarterly",
    "6-K": "Quarterly",
    "8-K": "Earnings",
    "S-1": "Registration",
    "F-1": "Registration",
    "424B4": "Registration",
}
_NUMBER = r"[0-9]{10}-[0-9]{2}-[0-9]{6}"
_FILING = re.compile(
    rf"([0-9]{{10}})_((?:filed-)?[0-9-]+)_([A-Z0-9-]+)_({_NUMBER})(.*)"
)


def _identity(path):
    root = etree.parse(
        str(path), etree.XMLParser(resolve_entities=False, collect_ids=False)
    )
    contexts = {}
    headers, _ = reader._resources(root, contexts, {})
    cover, _ = reader._cover([headers], contexts)
    forms = {
        "".join(node.itertext()).strip()
        for name, node in headers
        if name == "DocumentType"
    }
    if len(forms) != 1:
        raise ValueError("Missing or conflicting SEC form")
    return cover.cik, cover.end.isoformat(), forms.pop()


def _documents(root, tickers):
    paths = sorted(root.iterdir())
    occurrences = Counter(m[1] for p in paths if (m := _ACCESSION.search(p.name)))
    for path in paths:
        if path.is_symlink():
            continue
        if match := _FILING.fullmatch(path.name):
            cik, end, form, number, tail = match.groups()
            if cik not in tickers or form not in _CATEGORIES:
                continue
            date.fromisoformat(end.removeprefix("filed-"))
            if not tail and path.is_dir():
                files = sorted(
                    f
                    for f in path.iterdir()
                    if f.suffix.lower() in {".htm", ".html"}
                    and not f.is_symlink()
                    and f.is_file()
                )
                for f in files:
                    yield cik, end, form, number, f, f.stem if len(files) > 1 else ""
            elif path.is_file() and re.fullmatch(r"(?:-report|_[\w.-]+)?\.html?", tail):
                if form in {"6-K", "8-K", "S-1", "F-1", "424B4"} and not end.startswith(
                    "filed-"
                ):
                    end = "filed-" + end
                extra = "exhibit" if tail.startswith("-report") else ""
                if tail.startswith("_") and occurrences[number] > 1:
                    extra = path.stem.partition(number)[2].lstrip("_")
                yield cik, end, form, number, path, extra
        elif re.fullmatch(_NUMBER, path.stem) and path.suffix == ".htm":
            try:
                cik, end, form = _identity(path)
            except (ValueError, etree.XMLSyntaxError) as error:
                print(path.name, error, file=sys.stderr)
                continue
            if cik in tickers and form in _CATEGORIES:
                yield cik, end, form, path.stem, path, ""
                linked = path.with_name(path.stem + "-report.htm")
                if linked.is_file() and not linked.is_symlink():
                    yield cik, end, form, path.stem, linked, "exhibit"


def _upload(client, key, path, cik, number):
    raw = path.read_bytes()
    metadata = {
        "cik": cik,
        "accession": number,
        "filename": path.name,
        "sha256": sha256(raw).hexdigest(),
    }

    def check_existing():
        stored = client.head_object(Bucket=_BUCKET, Key=key)["Metadata"]
        if any(stored.get(k) != metadata[k] for k in ("cik", "accession", "sha256")):
            raise ValueError(f"Existing object differs: {key}")

    try:
        check_existing()
        return False
    except client.exceptions.ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
    try:
        client.put_object(
            Bucket=_BUCKET,
            Key=key,
            Body=gzip.compress(raw, compresslevel=6, mtime=0),
            ContentType="application/gzip",
            Metadata=metadata,
            IfNoneMatch="*",
        )
    except client.exceptions.ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
        check_existing()
        return False
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Preview filing keys or upload originals to R2"
    )
    parser.add_argument("--upload", action="store_true")
    args, roster = _roster(parser)
    tickers = {r["cik"]: r["ticker"] for r in roster}
    if len(set(tickers.values())) != len(tickers):
        parser.error("Each ticker must identify one issuer")
    if args.upload:
        import boto3

        account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
        if not re.fullmatch("[0-9a-f]{32}", account):
            parser.error("Set CLOUDFLARE_ACCOUNT_ID")
        client = boto3.client(
            "s3",
            endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
            region_name="auto",
        )
    keys = set()
    counts = Counter()
    uploaded = 0
    for cik, end, form, number, path, extra in _documents(args.archive, tickers):
        category = _CATEGORIES[form]
        stem = f"{tickers[cik]}/{category}/{end}_{form}"
        if extra:
            stem += "_" + extra
        key = stem + ".htm.gz"
        if key in keys:
            key = f"{stem}_{number}.htm.gz"
        if key in keys:
            raise ValueError(f"Duplicate filing key: {key}")
        keys.add(key)
        counts[category] += 1
        if args.upload:
            uploaded += _upload(client, key, path, cik, number)
        elif args.ticker:
            print(key)
    print(f"{len(keys)} documents, {uploaded} uploaded", dict(counts))


if __name__ == "__main__":
    main()
