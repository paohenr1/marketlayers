from collections.abc import Iterable
from datetime import date, timedelta

from .facts import (
    Period,
    _cover,
    _parse,
    _prior_period,
    _quarter_period,
    _reported,
    _year_apart,
)
from .quarters import standalone_quarter, trailing_year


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
    if _days(current) < 364:
        period = _quarter_period(contexts, selected)
        if period:
            direct = current if period == selected else _reported(parsed, period, True)
    return current, previous, direct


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
        years = {}
        for current, prior, _ in reversed(ordered):
            for f in (prior, current):
                if f and 364 <= _days(f) <= 371:
                    years[f.end] = f
        self._annual = []
        self._quarters = []
        self._trailing = []
        previous = None
        for current, prior, direct in ordered:
            days = _days(current)
            if 364 <= days <= 371:
                annual = trailing_year(current)
                self._annual.append(annual)
                self._trailing.append(annual)
            else:
                opening = (
                    date.fromisoformat(current.start) - timedelta(days=1)
                ).isoformat()
                year = years.get(opening)
                if year and prior is None:
                    prior = next(
                        (
                            f
                            for f, _, _ in ordered
                            if f.start == year.start and _year_apart(current.end, f.end)
                        ),
                        None,
                    )
                if year and prior and prior.start == year.start:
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
