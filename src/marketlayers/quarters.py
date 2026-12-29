from datetime import date, timedelta
from decimal import Decimal
from typing import NamedTuple

from .facts import _DURATION, _INSTANT, _PER_SHARE, _PLANT, _PROPERTY, Filing

_ADDITIVE = (set(_DURATION.values()) - set(_PER_SHARE.values()) - {"da"}) | {
    *_PLANT.values(),
    *_PROPERTY.values(),
    "cash_flow_da",
    "income_da",
    "note_da",
}
_BALANCES = set(_INSTANT.values()) | {
    "other_current_leases",
    "other_noncurrent_leases",
    "combined_current",
    "combined_noncurrent",
    "unclassified_borrowings",
    "additional_noncurrent_debt",
    "cash_including_restricted",
    "restricted_cash",
}


class Quarter(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]
    calculated: frozenset[str]
    estimates: dict[str, str]


def standalone_quarter(
    current: Filing, previous: Filing, *, reported: Filing | None = None
) -> Quarter:
    """Combine comparable cumulative filings, preferring directly reported quarterly values."""
    start = date.fromisoformat(previous.end) + timedelta(days=1)
    days = (date.fromisoformat(current.end) - start).days + 1
    elapsed = (start - date.fromisoformat(current.start)).days
    if (
        current.cik != previous.cik
        or current.start != previous.start
        or not 84 <= days <= 112
        or not (84 <= elapsed <= 112 or 168 <= elapsed <= 203 or 252 <= elapsed <= 294)
        or elapsed + days > 371
    ):
        raise ValueError(
            "Expected adjacent fiscal periods for the same issuer and fiscal year"
        )
    period = current.cik, start.isoformat(), current.end
    if reported is not None and reported[:3] != period:
        raise ValueError("Reported quarter does not match the calculated period")

    facts = {k: v for k, v in current.facts.items() if k in _BALANCES}
    if reported is not None:
        facts.update(reported.facts)
    calculated = {}
    for key in sorted(
        _ADDITIVE.intersection(current.facts, previous.facts).difference(facts)
    ):
        amount = current.facts[key]
        prior = previous.facts[key]
        if key in {
            "ppe_purchases",
            "productive_asset_purchases",
            "utility_plant",
            "nonutility_plant",
            "capital_improvements",
            "property_purchases",
        } and (amount * prior < 0 or abs(amount) < abs(prior)):
            continue
        calculated[key] = amount - prior

    estimates = {}
    for basis in ("basic", "diluted"):
        key = basis + "_eps"
        if key in facts:
            continue
        if key in current.facts and key in previous.facts:
            calculated[key] = current.facts[key] - previous.facts[key]
            estimates[key] = "difference of cumulative EPS"
    return Quarter(*period, facts | calculated, frozenset(calculated), estimates)
