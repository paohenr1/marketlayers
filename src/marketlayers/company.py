from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from .facts import (
    _INSTANT,
    Period,
    _cover,
    _parse,
    _prior_period,
    _quarter_period,
    _reported,
    _values,
    _year_apart,
)
from .quarters import standalone_quarter, trailing_year

_BASIS = {
    tag: field
    for tag, field in _INSTANT.items()
    if field in {"total_assets", "noncurrent_disposal_assets"}
}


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
    direct = None
    opening = {}
    if _days(current) < 364:
        day = _opening(current)
        opening = _values(*parsed, current.cik, day, day, {}, _BASIS)
        period = _quarter_period(contexts, selected)
        if period:
            direct = current if period == selected else _reported(parsed, period, True)
    return current, previous, direct, opening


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
        # Neither presentation is distinguishable from the opening balance;
        # only measures that agree are supported without a prior filing.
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


class Company:
    """Read one issuer's local filings once, in any order."""

    def __init__(self, filings: Iterable[bytes | tuple[bytes, bytes]]):
        if isinstance(filings, (bytes, str)):
            raise TypeError("Pass an iterable of filing documents")
        rows = {}
        for item in filings:
            row = _read(item)
            current = row[0]
            if rows and current.cik != self.cik:
                raise ValueError("Expected filings from one issuer")
            self.cik = current.cik
            if rows.setdefault(current.end, row) != row:
                raise ValueError(f"Conflicting filings ending {current.end}")
        if not rows:
            raise ValueError("Expected at least one filing")

        ordered = [rows[end] for end in sorted(rows)]
        comparatives = {
            p.end: p for _, p, _, _ in ordered if p and 364 <= _days(p) <= 371
        }
        filed = {f.end: f for f, _, _, _ in ordered}
        self._annual = []
        self._quarters = []
        self._trailing = []
        previous = None
        for current, prior, direct, opening in ordered:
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
                        comparatives.get(end),
                        opening,
                        prior,
                        filed.get(prior.end),
                    )
                    if year and prior.start == year.start:
                        self._trailing.append(trailing_year(prior, year, current))
            if (
                previous
                and previous.start == current.start
                and 84 <= days - _days(previous) <= 112
            ):
                self._quarters.append(
                    standalone_quarter(current, previous, reported=direct)
                )
            elif direct:
                self._quarters.append(Period(*direct, frozenset(), {}))
            previous = current

    def annual(self) -> tuple[Period, ...]:
        """Fiscal years, oldest first."""
        return tuple(self._annual)

    def quarterly(self) -> tuple[Period, ...]:
        """Standalone quarters, including available fourth quarters."""
        return tuple(self._quarters)

    def trailing(self) -> tuple[Period, ...]:
        """Full years ending at each supported reporting date."""
        return tuple(self._trailing)
