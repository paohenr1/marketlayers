from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from .facts import (
    _INSTANT,
    _PER_SHARE,
    _QUARTER_TOTALS,
    Filing,
    Period,
    _cover,
    _parse,
    _prior_period,
    _quarter_period,
    _reported,
    _values,
    _year_apart,
)
from .quarters import _ADDITIVE, standalone_quarter, trailing_year
from .ratios import calculate_metrics
from .sec import reports

_BASIS = {
    tag: field
    for tag, field in _INSTANT.items()
    if field in {"total_assets", "noncurrent_disposal_assets"}
}


class _Report(NamedTuple):
    filing: Filing
    prior: Filing | None
    quarter: Filing | None
    prior_quarter: Filing | None
    opening: dict[str, Decimal]


def _read(item):
    document, report = (item, None) if isinstance(item, bytes) else item
    parsed = _parse(document, report)
    contexts = parsed[1]
    selected = _cover(parsed[0], contexts, False)
    current = _reported(parsed, selected, False)
    if not current.facts:
        raise ValueError(
            f"No financial facts for {current.end}. Check for a linked annual report."
        )
    prior = _prior_period(contexts, selected)
    previous = _reported(parsed, prior, False, current.end) if prior else None
    opening = {}
    if _days(current) < 364:
        day = _opening(current)
        opening = _values(*parsed, current.cik, day, day, {}, _BASIS)
    direct = _quarter(parsed, current, current.end)
    comparative = _quarter(parsed, previous, current.end) if previous else None
    return _Report(current, previous, direct, comparative, opening)


def _quarter(parsed, filing, cover_end):
    period = _quarter_period(parsed[1], filing[:3])
    if not period or period == filing[:3]:
        return filing if period else None
    candidate = _reported(parsed, period, False, cover_end)
    return None if _QUARTER_TOTALS.isdisjoint(candidate.facts) else candidate


def _opening(period):
    return (date.fromisoformat(period.start) - timedelta(days=1)).isoformat()


def _changed(a, b):
    precision = max(a.as_tuple().exponent, b.as_tuple().exponent)
    return abs(a - b) > Decimal("0.5").scaleb(precision)


def _matches(year, opening):
    if not year:
        return False
    if "total_assets" not in opening:
        return True
    if "total_assets" in year.facts and _changed(
        year.facts["total_assets"], opening["total_assets"]
    ):
        return False
    key = "noncurrent_disposal_assets"
    a, b = year.facts.get(key), opening.get(key)
    return not (a or b) if a is None or b is None else not _changed(a, b)


def _comparable_year(original, revised, opening, prior, earlier):
    if not _matches(original, opening):
        return revised if _matches(revised, opening) else None
    if not _matches(revised, opening):
        revised = None
    if not earlier:
        if not revised:
            return original
        facts = {
            k: v
            for k, v in original.facts.items()
            if k in revised.facts and not _changed(v, revised.facts[k])
        }
        return original._replace(facts=facts)
    changes = {
        k
        for k in prior.facts.keys() & earlier.facts.keys()
        if _changed(prior.facts[k], earlier.facts[k])
    }
    if not changes:
        return original
    facts = {k: v for k, v in original.facts.items() if k not in changes}
    if revised:
        facts.update({k: v for k, v in revised.facts.items() if k in changes})
    return original._replace(facts=facts)


def _days(period):
    return (date.fromisoformat(period.end) - date.fromisoformat(period.start)).days + 1


def _revise(original, later, fields):
    if not later or not fields:
        return original
    facts = original.facts.copy()
    for key in fields & later.facts.keys():
        value = later.facts[key]
        old = facts.get(key)
        if (
            old is not None
            and value.as_tuple().exponent > old.as_tuple().exponent
            and abs(value - old) <= Decimal(1).scaleb(value.as_tuple().exponent)
        ):
            continue
        facts[key] = value
    return original._replace(facts=facts)


def _quarters(rows, years, revised):
    direct = {r.prior_quarter[:3]: r.prior_quarter for r in rows if r.prior_quarter}
    fields = {}
    for year in years:
        comparison = revised.get(year[:3])
        if comparison:
            fields[year.start] = {
                k
                for k in (_ADDITIVE | set(_PER_SHARE.values()))
                & year.facts.keys()
                & comparison.facts.keys()
                if not _changed(year.facts[k], comparison.facts[k])
            }
    previous = None
    for row in rows:
        current, quarter = row.filing, row.quarter
        allowed = fields.get(current.start, set())
        if quarter:
            quarter = _revise(quarter, direct.get(quarter[:3]), allowed)
        if (
            previous
            and previous.start == current.start
            and 84 <= _days(current) - _days(previous) <= 112
        ):
            if quarter is None:
                start = (
                    date.fromisoformat(previous.end) + timedelta(days=1)
                ).isoformat()
                later = direct.get((current.cik, start, current.end))
                if later:
                    facts = {k: v for k, v in later.facts.items() if k in allowed}
                    if not _QUARTER_TOTALS.isdisjoint(facts):
                        quarter = later._replace(facts=facts)
            a, b = revised.get(current[:3]), revised.get(previous[:3])
            common = allowed & a.facts.keys() & b.facts.keys() if a and b else set()
            yield standalone_quarter(
                _revise(current, a, common),
                _revise(previous, b, common),
                reported=quarter,
            )
        elif quarter:
            yield Period(*quarter, frozenset(), {})
        previous = current


class Company:
    """Read one issuer's SEC ticker history or local filings."""

    def __init__(
        self,
        filings: str | Iterable[bytes | tuple[bytes, bytes]],
        *,
        years: int = 1,
        cache_dir: str | Path | None = None,
    ):
        if isinstance(filings, str):
            history = reports(filings, years, cache_dir, _read)
        else:
            if isinstance(filings, bytes):
                raise TypeError("Pass an iterable of filing documents")
            if years != 1 or cache_dir is not None:
                raise ValueError("years and cache_dir apply only to ticker lookups")
            history = map(_read, filings)
        rows = {}
        for row in history:
            current = row.filing
            if rows and current.cik != self.cik:
                raise ValueError("Expected filings from one issuer")
            self.cik = current.cik
            if rows.setdefault(current.end, row) != row:
                raise ValueError(f"Conflicting filings ending {current.end}")
        if not rows:
            raise ValueError("Expected at least one filing")

        ordered = [rows[end] for end in sorted(rows)]
        revised = {r.prior[:3]: r.prior for r in ordered if r.prior}
        filed = {r.filing.end: r.filing for r in ordered}
        self._annual = []
        self._trailing = []
        for current, prior, _, _, opening in ordered:
            days = _days(current)
            if 364 <= days <= 371:
                annual = trailing_year(current)
                self._annual.append(annual)
                self._trailing.append(annual)
            else:
                end = _opening(current)
                original = filed.get(end)
                if original and not 364 <= _days(original) <= 371:
                    original = None
                if prior is None and _matches(original, opening):
                    prior = next(
                        (
                            f
                            for f in filed.values()
                            if f.start == original.start
                            and _year_apart(current.end, f.end)
                        ),
                        None,
                    )
                if prior:
                    year = _comparable_year(
                        original,
                        revised.get((current.cik, prior.start, end)),
                        opening,
                        prior,
                        filed.get(prior.end),
                    )
                    if year and prior.start == year.start:
                        self._trailing.append(trailing_year(prior, year, current))
        self._quarters = tuple(_quarters(ordered, self._annual, revised))

    def annual(self) -> tuple[Period, ...]:
        """Fiscal years, oldest first."""
        return tuple(self._annual)

    def quarterly(self) -> tuple[Period, ...]:
        """Standalone quarters, including available fourth quarters."""
        return self._quarters

    def trailing(self) -> tuple[Period, ...]:
        """Full years ending at each supported reporting date."""
        return tuple(self._trailing)

    def free_cash_flow(self) -> Decimal | None:
        """Free cash flow for the latest fiscal year, if available."""
        return (
            calculate_metrics(self._annual[-1]).get("free_cash_flow")
            if self._annual
            else None
        )
