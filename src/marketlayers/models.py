from datetime import date
from decimal import Decimal
from typing import NamedTuple


class Filing(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]


class Period(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]
    calculated: frozenset[str] = frozenset()


class Report(NamedTuple):
    filing: Filing
    quarter: Filing | None = None
    opening: Filing | None = None
    comparatives: tuple[Filing, ...] = ()
    splits: tuple[tuple[date, Decimal], ...] = ()


def is_annual(filing):
    days = (date.fromisoformat(filing.end) - date.fromisoformat(filing.start)).days + 1
    return 364 <= days <= 371


def quarter_span(start: date, end: date):
    days = (end - start).days + 1
    return 77 <= days <= 105 or days in (112, 119)
