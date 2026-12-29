from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from .debt import DEBT_FIELDS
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
from .quarters import _ADDITIVE, compound_growth, standalone_quarter, trailing_year
from .ratios import calculate_metrics
from .returns import returns
from .sec import Filings

_EQUITY = {"parent_equity", "consolidated_equity"}
_CAPITAL = _EQUITY | {"cash_and_equivalents", *DEBT_FIELDS.values()}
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
    day = _opening(current)
    if _days(current) < 364:
        opening = _values(*parsed, current.cik, day, day, {}, _BASIS)
    elif previous and previous.end == day:
        opening = previous.facts
    else:
        opening = _values(*parsed, current.cik, day, day, {}, _INSTANT)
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


def _ordered(history):
    rows = {}
    cik = None
    for row in history:
        current = row.filing
        if rows and current.cik != cik:
            raise ValueError("Expected filings from one issuer")
        cik = current.cik
        if rows.setdefault(current.end, row) != row:
            raise ValueError(f"Conflicting filings ending {current.end}")
    return tuple(rows[end] for end in sorted(rows))


class Company:
    """Read one issuer's SEC ticker history or local filings."""

    def __init__(
        self,
        filings: str | Iterable[bytes | tuple[bytes, bytes]],
        *,
        years: int = 1,
        cache_dir: str | Path | None = None,
    ):
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        self._years = years
        self._source = None
        if isinstance(filings, str):
            self._source = Filings(filings, cache_dir, _read)
            return
        if isinstance(filings, bytes):
            raise TypeError("Pass an iterable of filing documents")
        if years != 1 or cache_dir is not None:
            raise ValueError("years and cache_dir apply only to ticker lookups")
        self._local = _ordered(map(_read, filings))
        if not self._local:
            raise ValueError("Expected at least one filing")

    @property
    def cik(self) -> str:
        return self._source.cik if self._source else self._local[0].filing.cik

    @cached_property
    def _history(self):
        if not self._source:
            return self._local
        return _ordered(self._source.reports(self._years))

    def _annual_reports(self, years, *, endpoints=False):
        rows = (
            _ordered(self._source.reports(years, annual_only=True, endpoints=endpoints))
            if self._source
            else self._local
        )
        return tuple(r for r in rows if 364 <= _days(r.filing) <= 371)

    def annual(self) -> tuple[Period, ...]:
        """Fiscal years, oldest first."""
        return tuple(trailing_year(r.filing) for r in self._annual_reports(self._years))

    def quarterly(self) -> tuple[Period, ...]:
        """Standalone quarters, including available fourth quarters."""
        rows = self._history
        revised = {r.prior[:3]: r.prior for r in rows if r.prior}
        return tuple(_quarters(rows, self.annual(), revised))

    def trailing(self) -> tuple[Period, ...]:
        """Full years ending at each supported reporting date."""
        ordered = self._history
        revised = {r.prior[:3]: r.prior for r in ordered if r.prior}
        filed = {r.filing.end: r.filing for r in ordered}
        trailing = []
        for current, prior, _, _, opening in ordered:
            days = _days(current)
            if 364 <= days <= 371:
                annual = trailing_year(current)
                trailing.append(annual)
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
                        trailing.append(trailing_year(prior, year, current))
        return tuple(trailing)

    @cached_property
    def _latest(self):
        reports = self._annual_reports(1)
        return reports[-1] if reports else None

    @cached_property
    def _latest_metrics(self):
        return (
            calculate_metrics(trailing_year(self._latest.filing))
            if self._latest
            else {}
        )

    @cached_property
    def _annual_returns(self):
        if not self._latest:
            return {}
        current = self._latest.filing
        day = _opening(current)
        opening = Filing(current.cik, day, day, self._latest.opening)
        return returns(current, opening)

    @cached_property
    def _prior_returns(self):
        current = self._latest.filing
        day = _opening(current)
        for report in self._annual_reports(2):
            prior = report.filing
            if prior.end == day and _matches(prior, self._latest.opening):
                values = returns(current, prior)
                opening = self._latest.opening
                if any(
                    _changed(opening[k], prior.facts[k])
                    for k in _CAPITAL & opening.keys() & prior.facts.keys()
                ):
                    values.pop("return_on_invested_capital", None)
                return values
        return {}

    def roa(self) -> Decimal | None:
        """Latest annual return on average assets."""
        key = "return_on_assets"
        if (
            self._latest
            and "total_assets" not in self._latest.opening
            and "total_assets" in self._latest.filing.facts
        ):
            return self._prior_returns.get(key)
        return self._annual_returns.get(key)

    def roe(self) -> Decimal | None:
        """Latest annual return on average equity."""
        key = "return_on_equity"
        if self._latest and key not in self._annual_returns and self._missing_equity():
            return self._prior_returns.get(key)
        return self._annual_returns.get(key)

    def _missing_equity(self):
        keys = _EQUITY & self._latest.filing.facts.keys()
        return bool(keys) and keys.isdisjoint(self._latest.opening)

    def roic(self) -> Decimal | None:
        """Latest annual return on invested capital, estimated after tax."""
        key = "return_on_invested_capital"
        result = self._annual_returns.get(key)
        if result is not None and (
            self._missing_equity()
            or "total_debt" not in calculate_metrics(self._latest.opening)
        ):
            return self._prior_returns.get(key, result)
        return result

    def free_cash_flow(self) -> Decimal | None:
        """Free cash flow for the latest fiscal year, if available."""
        return self._latest_metrics.get("free_cash_flow")

    def gross_margin(self) -> Decimal | None:
        """Gross margin for the latest fiscal year, as a fraction."""
        return self._latest_metrics.get("gross_margin")

    def revenue_cagr(self, years: int) -> Decimal | None:
        """Annualized growth between the two reported fiscal-year revenues."""
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        annual = [r.filing for r in self._annual_reports(years + 1, endpoints=True)]
        if len(annual) < 2:
            return None
        last = annual[-1]
        end_date = date.fromisoformat(last.end)
        candidates = [
            f
            for f in annual[:-1]
            if 364 * years <= (end_date - date.fromisoformat(f.end)).days <= 371 * years
        ]
        if len(candidates) != 1:
            return None
        first = candidates[0]
        start = first.facts.get("revenue")
        end = last.facts.get("revenue")
        if start is None or end is None or start <= 0 or end <= 0:
            return None
        return compound_growth(end, start, years)
