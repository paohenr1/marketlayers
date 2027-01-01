import re
from datetime import date
from decimal import Decimal
from typing import NamedTuple

NOTE_FIELDS = {"notes_payable", "unsecured_notes"}
LOAN_PARTS = {
    *NOTE_FIELDS,
    "secured_debt",
    "loans_payable",
    "drawn_credit",
    "other_borrowings",
}


def currency_code(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z]{3}", value.strip()):
        raise ValueError("Expected a three-letter currency code")
    return value.strip().upper()


def same_currency(first, *others):
    currency = first.currency
    if any(getattr(other, "currency", currency) != currency for other in others):
        raise ValueError("Mixed currencies")


class Metrics(dict[str, Decimal]):
    def __init__(self, values=(), /, *, currency=None, **fields):
        self._currency = (
            currency_code(currency)
            if currency is not None
            else getattr(values, "currency", "USD")
        )
        if currency is not None and hasattr(values, "currency"):
            same_currency(self, values)
        super().__init__(values, **fields)

    @property
    def currency(self):
        return self._currency

    def copy(self):
        return Metrics(self)

    def update(self, values=(), /, **fields):
        if hasattr(values, "currency"):
            same_currency(self, values)
        super().update(values, **fields)

    def __ior__(self, other):
        self.update(other)
        return self

    def __or__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        result = self.copy()
        result.update(other)
        return result

    def __ror__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        result = Metrics(other, currency=self.currency)
        result.update(self)
        return result


class Filing(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]

    @property
    def currency(self):
        return getattr(self.facts, "currency", "USD")


class EndDatedQuarter(Filing):
    __slots__ = ()


class Period(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]
    calculated: frozenset[str] = frozenset()

    @property
    def currency(self):
        return getattr(self.facts, "currency", "USD")


class Report(NamedTuple):
    filing: Filing
    quarter: Filing | None = None
    opening: Filing | None = None
    comparatives: tuple[Filing, ...] = ()
    splits: tuple[tuple[date, Decimal], ...] = ()


def is_annual(filing):
    days = (date.fromisoformat(filing.end) - date.fromisoformat(filing.start)).days + 1
    return 364 <= days <= 371


def quarter_start(end: date, count=1):
    year, month = divmod(end.year * 12 + end.month - 3 * count, 12)
    return date(year, month + 1, 1)


def quarter_span(start: date, end: date):
    days = (end - start).days + 1
    return 77 <= days <= 105 or days in (112, 119)


def reconciles(total, *parts):
    if total is None or None in parts:
        return False
    difference = abs(total - sum(parts))
    if difference <= abs(total) * Decimal("0.02"):
        return True
    rounding = sum(
        Decimal("0.5").scaleb(scale)
        for value in (total, *parts)
        if (scale := Decimal(value).as_tuple().exponent) > 0
    )
    return difference <= rounding
