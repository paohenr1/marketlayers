import itertools
from datetime import date, timedelta
from decimal import Decimal

from .earnings import OPERATING_COSTS, OTHER_ITEMS, Metrics
from .facts import (
    _DURATION,
    _INSTANT,
    _PER_SHARE,
    _PLANT,
    _PROPERTY,
    _SPLIT_FLOWS,
    Filing,
    Period,
    _year_apart,
)
from .ratios import calculate_metrics, cash_flow_totals

_ADDITIVE = (
    set(_DURATION.values())
    - set(_PER_SHARE.values())
    - set(_SPLIT_FLOWS.values())
    - {"da", "statutory_tax_rate"}
) | {
    *OPERATING_COSTS.values(),
    *OTHER_ITEMS.values(),
    "total_expenses",
    "net_expenses",
    "operating_credits",
    "investment_income_and_other",
    *_PLANT.values(),
    *_PROPERTY.values(),
    "estimated_common_dividends_paid",
    "common_dividends_with_equivalents",
    "operating_net_interest_income",
    "cash_flow_da",
    "income_da",
    "note_da",
}
_PURCHASES = {
    "ppe_purchases",
    "productive_asset_purchases",
    "utility_plant",
    "nonutility_plant",
    "capital_improvements",
    "construction_in_progress",
    "property_purchases",
}
_BALANCES = set(_INSTANT.values()) | {
    "closing_price",
    "converted_common_shares",
    "pooled_common_shares",
    "other_current_leases",
    "other_noncurrent_leases",
    "combined_current",
    "combined_noncurrent",
    "unclassified_borrowings",
    "additional_noncurrent_debt",
    "debt_discount",
    "conflicting_lease_locations",
    "cash_including_restricted",
    "restricted_cash",
}


Quarter = Period


def _period_inputs(facts):
    if totals := cash_flow_totals(facts):
        facts = {**facts, **totals}
    if (
        "operating_net_interest_income" not in facts
        and "interest_income_expense_net" not in facts
        and {"interest_income", "interest_expense"} <= facts.keys()
    ):
        return {
            **facts,
            "interest_income_expense_net": facts["interest_income"]
            - facts["interest_expense"],
        }
    return facts


def _matches_split(now, before, factor):
    if factor < 1:
        now, before, factor = before, now, 1 / Decimal(factor)
    return 2 * abs(now - before * factor) < min(now, before)


def _share_basis(current, previous):
    split = current.get("stock_split_ratio")
    candidates = [1]
    if (
        split
        and split > 0
        and split != 1
        and split != previous.get("stock_split_ratio")
    ):
        candidates.append(split)
    for k in ("basic_shares", "diluted_shares"):
        if k in current and k in previous and current[k] > 0 and previous[k] > 0:
            candidates = [
                n for n in candidates if _matches_split(current[k], previous[k], n)
            ]
    return candidates[0] if len(candidates) == 1 else None


def standalone_quarter(
    current: Filing, previous: Filing, *, reported: Filing | None = None
) -> Period:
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
    calculated = cash_flow_totals(facts)
    now, before = _period_inputs(current.facts), _period_inputs(previous.facts)
    eligible = _ADDITIVE.intersection(now, before).difference(facts, calculated)
    if (
        "interest_income_expense_net" in facts
        or {
            "interest_income",
            "interest_expense",
        }
        <= facts.keys()
    ):
        eligible -= {
            "interest_income_expense_net",
            "interest_income",
            "interest_expense",
        }
    for key in sorted(eligible):
        amount = now[key]
        prior = before[key]
        if key in _PURCHASES and (amount * prior < 0 or abs(amount) < abs(prior)):
            continue
        calculated[key] = amount - prior

    estimates = {}
    factor = _share_basis(current.facts, previous.facts)
    for basis in ("basic", "diluted"):
        key = basis + "_eps"
        if key in facts:
            continue
        if factor and key in current.facts and key in previous.facts:
            amount = Decimal(current.facts[key])
            difference = amount - Decimal(previous.facts[key]) / factor
            calculated[key] = difference if factor == 1 else difference.quantize(amount)
            estimates[key] = (
                "difference of cumulative EPS"
                if factor == 1
                else "difference of split-adjusted cumulative EPS"
            )
    return Period(*period, facts | calculated, frozenset(calculated), estimates)


def compound_growth(
    current: int | Decimal, previous: int | Decimal, years: int
) -> Decimal:
    """Annualized growth over a whole number of years, with positive endpoints."""
    if type(years) is not int or years < 1 or current <= 0 or previous <= 0:
        raise ValueError("Expected positive amounts and a positive whole year count")
    return (Decimal(current) / previous) ** (Decimal(1) / years) - 1


def growth(current: Filing | Period, previous: Filing | Period) -> Metrics:
    """Return year-over-year changes as fractions of absolute prior amounts."""
    if (
        current.cik != previous.cik
        or not _year_apart(current.start, previous.start)
        or not _year_apart(current.end, previous.end)
    ):
        raise ValueError("Expected matching year-over-year periods for one issuer")
    result = Metrics()
    now, before = calculate_metrics(current.facts), calculate_metrics(previous.facts)
    for period, values in ((current, now), (previous, before)):
        if "revenue" in period.facts and "cost_of_revenue" in period.facts:
            values["gross_profit"] = (
                period.facts["revenue"] - period.facts["cost_of_revenue"]
            )
    for key in (
        "revenue",
        "gross_profit",
        "operating_income",
        "parent_net_income",
        "basic_eps",
        "diluted_eps",
        "ebit",
        "ebitda",
        "operating_cash_flow",
        "free_cash_flow",
    ):
        a = current.facts.get(key, now.get(key))
        b = previous.facts.get(key, before.get(key))
        if a is None or not b:
            continue
        field = key + "_growth"
        result[field] = (Decimal(a) - b) / abs(b)
        if any(
            key in item.estimates
            for item in (now, before, current, previous)
            if isinstance(item, (Metrics, Period))
        ):
            result.estimates[field] = "estimated input"
    return result


def trailing_year(*periods: Filing | Period) -> Period:
    """Use one annual, prior YTD/annual/current YTD, or four consecutive quarters."""
    if len(periods) not in (1, 3, 4) or len({p.cik for p in periods}) != 1:
        raise ValueError(
            "Expected one annual, three cumulative inputs or four quarters for one issuer"
        )
    last = periods[-1]
    start = periods[0].start

    def days(p):
        return (date.fromisoformat(p.end) - date.fromisoformat(p.start)).days + 1

    if len(periods) == 3:
        prior, annual, current = periods
        if (
            annual.start != prior.start
            or not 364 <= days(annual) <= 371
            or not 84 <= days(prior) <= 294
            or not 84 <= days(current) <= 294
            or not _year_apart(current.end, prior.end)
            or date.fromisoformat(annual.end) + timedelta(days=1)
            != date.fromisoformat(current.start)
        ):
            raise ValueError(
                "Expected matching year-to-date periods and intervening fiscal year-end"
            )
        start = (date.fromisoformat(prior.end) + timedelta(days=1)).isoformat()
    elif len(periods) == 4 and (
        any(not 84 <= days(p) <= 112 for p in periods)
        or any(
            date.fromisoformat(a.end) + timedelta(days=1) != date.fromisoformat(b.start)
            for a, b in itertools.pairwise(periods)
        )
    ):
        raise ValueError("Expected consecutive quarters")
    if (
        not 364
        <= (date.fromisoformat(last.end) - date.fromisoformat(start)).days + 1
        <= 371
    ):
        raise ValueError("Expected a full fiscal year")
    if len(periods) == 1:
        return last if isinstance(last, Period) else Period(*last, frozenset(), {})
    inputs = [_period_inputs(p.facts) for p in periods]
    common = _ADDITIVE.intersection(*inputs)
    for key in common & _PURCHASES:
        amounts = [f[key] for f in inputs]
        if min(amounts) < 0 < max(amounts) or (
            len(amounts) == 3 and abs(amounts[1]) < abs(amounts[0])
        ):
            common.remove(key)
    facts = {k: v for k, v in last.facts.items() if k in _BALANCES}
    for key in sorted(common):
        if len(periods) == 3:
            facts[key] = inputs[1][key] - inputs[0][key] + inputs[2][key]
        else:
            facts[key] = sum(f[key] for f in inputs)
    return Period(last.cik, start, last.end, facts, frozenset(common), {})
