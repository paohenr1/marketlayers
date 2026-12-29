from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median

from .metrics import (
    calculate_metrics,
    cash,
    debt,
    operating_income,
    parent_equity,
    parent_income,
    pretax_income,
)
from .models import Period, Report, is_annual, quarter_span
from .reader import BALANCE_TAGS, FLOW_TAGS

_BALANCES = BALANCE_TAGS.keys() | {
    "crypto_assets",
    "licenses",
    "trademarks",
    "residual_intangibles",
    "short_term_bank_loans",
    "additional_noncurrent_debt",
    "combined_current",
    "combined_noncurrent",
    "other_current_leases",
    "other_noncurrent_leases",
    "unclassified_borrowings",
    "converted_common_shares",
    "pooled_common_shares",
    "closing_price",
}
_EPS = {"basic_eps", "diluted_eps"}
_FLOWS = (
    (
        FLOW_TAGS.keys()
        | {
            "net_interest_income",
            "common_dividends_with_equivalents",
            "ordinary_dividends_paid",
            "income_da",
            "note_da",
            "property_purchases",
            "capital_improvements",
            "property_deposits",
            "construction_in_progress",
        }
    )
    - _EPS
    - {
        "basic_shares",
        "diluted_shares",
        "statutory_tax_rate",
        "stock_split_ratio",
        "dividend_per_share",
        "declared_dividend_per_share",
    }
)
_GROWTH = _EPS | {
    "revenue",
    "gross_profit",
    "operating_income",
    "parent_net_income",
    "ebit",
    "ebitda",
    "operating_cash_flow",
    "free_cash_flow",
}


def _next(day):
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def _days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _quarter_span(start, end):
    return quarter_span(date.fromisoformat(start), date.fromisoformat(end))


def _one_issuer(periods):
    if len({p.cik for p in periods}) > 1:
        raise ValueError("Mixed issuers")


def standalone_quarter(current, previous, reported=None):
    if previous is None and _quarter_span(current.start, current.end):
        if reported and reported[:3] != current[:3]:
            raise ValueError("Reported quarter does not match")
        return Period(
            *current[:3], current.facts | (reported.facts if reported else {})
        )
    start = _next(previous.end) if previous else reported and reported.start
    if not start or start < current.start or not _quarter_span(start, current.end):
        raise ValueError("Expected one fiscal quarter")
    if reported and reported[:3] != (current.cik, start, current.end):
        raise ValueError("Reported quarter does not match")
    amounts = {k: v for k, v in current.facts.items() if k in _BALANCES}
    if reported:
        amounts.update(reported.facts)
    derived = {}
    if previous:
        if previous[:2] != current[:2] or previous.end < current.start:
            raise ValueError("Expected matching cumulative periods")
        for key in (
            (_FLOWS | _EPS) & current.facts.keys() & previous.facts.keys()
        ) - amounts.keys():
            prior = previous.facts[key]
            if key in _EPS and "stock_split_ratio" in current.facts:
                ratio = current.facts["stock_split_ratio"]
                if ratio <= 0:
                    continue
                if previous.facts.get("stock_split_ratio") != ratio:
                    shares = previous.facts.get("common_shares")
                    if not (
                        reported
                        and reported.facts.get("stock_split_ratio") == ratio
                        or shares
                        and shares * ratio == current.facts.get("common_shares")
                    ):
                        continue
                    prior /= ratio
            derived[key] = current.facts[key] - prior
    return Period(
        current.cik, start, current.end, amounts | derived, frozenset(derived)
    )


def trailing_year(*periods):
    _one_issuer(periods)
    if len(periods) == 1 and is_annual(periods[0]):
        year = periods[0]
        return Period(*year[:4])
    if len(periods) == 3:
        prior, year, current = periods
        start = _next(prior.end)
        if not (
            is_annual(year)
            and prior.start == year.start
            and prior.end < year.end
            and current.start == _next(year.end)
        ):
            raise ValueError("Expected comparable fiscal periods")
        signs = (-1, 1, 1)
    elif len(periods) == 4 and all(_quarter_span(p.start, p.end) for p in periods):
        if any(_next(a.end) != b.start for a, b in pairwise(periods)):
            raise ValueError("Expected consecutive quarters")
        current = periods[-1]
        start = periods[0].start
        signs = (1, 1, 1, 1)
    else:
        raise ValueError(
            "Expected a fiscal year, two comparable YTDs and a year, or four quarters"
        )
    if not 364 <= _days(start, current.end) <= 371:
        raise ValueError("Trailing window must span a year")
    keys = _FLOWS.intersection(*(p.facts for p in periods))
    derived = {
        k: sum(sign * p.facts[k] for sign, p in zip(signs, periods)) for k in keys
    }
    closing = {k: v for k, v in current.facts.items() if k in _BALANCES}
    return Period(
        current.cik, start, current.end, closing | derived, frozenset(derived)
    )


def growth(current, previous):
    _one_issuer((current, previous))
    if (
        not 364 <= _days(previous.end, current.end) - 1 <= 371
        or not 364 <= _days(previous.start, current.start) - 1 <= 371
    ):
        raise ValueError("Expected comparable periods one year apart")
    now = current.facts | calculate_metrics(current)
    old = previous.facts | calculate_metrics(previous)
    return {
        f"{k}_growth": (now[k] - old[k]) / abs(old[k])
        for k in _GROWTH & now.keys() & old.keys()
        if old[k]
    }


def compound_growth(current, previous, years):
    if type(years) is not int or years < 1:
        raise ValueError("Expected a positive whole number of years")
    if current is None or previous is None or min(current, previous) <= 0:
        return None
    return (Decimal(current) / Decimal(previous)) ** (Decimal(1) / years) - 1


def _effective(facts):
    income = pretax_income(facts)
    if income and income > 0 and "income_tax" in facts:
        rate = facts["income_tax"] / income
        if 0 <= rate <= 1:
            return rate


def _capital(facts):
    equity = facts.get("consolidated_equity", parent_equity(facts))
    borrowed = debt(facts).get("total_debt")
    if equity is not None and borrowed is not None:
        return equity + borrowed


def returns(current, opening=None, *, history=()):
    facts = current.facts
    if opening and (opening.cik != current.cik or _next(opening.end) != current.start):
        raise ValueError("Expected the preceding balance sheet")
    history = [p for p in history if p.cik == current.cik and p.end < current.start]
    prior = next(
        (p.facts for p in history if is_annual(p) and _next(p.end) == current.start), {}
    )
    before = prior | (opening.facts if opening else {})
    parent = parent_income(facts)
    group = facts.get("consolidated_net_income")
    if group is None and parent is not None and "noncontrolling_income" in facts:
        group = parent + facts["noncontrolling_income"]
    result = {}
    income = parent if group is None else group
    if income is not None and "total_assets" in facts and "total_assets" in before:
        assets = (facts["total_assets"] + before["total_assets"]) / 2
        if assets:
            result["return_on_assets"] = income / assets
    for earnings, first, last in (
        (parent, parent_equity(before), parent_equity(facts)),
        (group, before.get("consolidated_equity"), facts.get("consolidated_equity")),
    ):
        if None not in (earnings, first, last):
            if first + last > 0:
                result["return_on_equity"] = earnings / ((first + last) / 2)
            break
    operating = operating_income(facts)
    capital = _capital(facts)
    if operating is None or capital is None:
        return result
    initial = _capital(before)
    if initial is not None:
        capital = (initial + capital) / 2
        funds = cash(before), cash(facts)
        if None not in funds:
            capital -= sum(funds) / 2
    rate = _effective(facts)
    if rate is None:
        rate = facts.get("statutory_tax_rate")
    if rate is None or not 0 <= rate <= 1:
        rates = [r for p in history if (r := _effective(p.facts)) is not None]
        rate = median(rates) if rates else facts.get("national_tax_rate")
    if capital > 0 and rate is not None and 0 <= rate <= 1:
        result["return_on_invested_capital"] = operating * (1 - rate) / capital
    return result


def _history(reports: tuple[Report, ...]):
    _one_issuer(r.filing for r in reports)
    by_end = {}
    revised = {}
    compared = {}
    for report in sorted(reports, key=lambda r: r.filing.end):
        for p in (report.filing, *report.comparatives):
            if p.cik != report.filing.cik:
                raise ValueError("Comparative issuer mismatch")
            previous = by_end.setdefault(p.end, p)
            if previous.start != p.start:
                continue
            facts = previous.facts.copy()
            changes = revised.setdefault(p.end, set())
            if p is not report.filing:
                compared.setdefault(p.end, set()).update(p.facts)
            for key, value in p.facts.items():
                if key in facts and facts[key] != value:
                    old, value = Decimal(facts[key]), Decimal(value)
                    if abs(old - value) <= Decimal(5).scaleb(
                        max(old.as_tuple().exponent, value.as_tuple().exponent) - 1
                    ):
                        if old.as_tuple().exponent < value.as_tuple().exponent:
                            continue
                    else:
                        changes.add(key)
                facts[key] = value
            by_end[p.end] = p._replace(facts=facts)
    return by_end, revised, compared


def _compatible(previous, current, revised, compared):
    missing = (revised[current.end] - compared.get(previous.end, set())) | (
        revised[previous.end] - compared.get(current.end, set())
    )
    return previous._replace(
        facts={k: v for k, v in previous.facts.items() if k not in missing}
    )


def quarterly(reports: tuple[Report, ...]) -> tuple[Period, ...]:
    return _quarters(reports, *_history(reports))


def _quarters(reports, periods, revised, compared):
    result = []
    for report in sorted(reports, key=lambda r: r.filing.end):
        current = periods[report.filing.end]
        reported = report.quarter
        if _quarter_span(current.start, current.end):
            result.append(standalone_quarter(current, None))
            continue
        previous = next(
            (
                p
                for p in periods.values()
                if p.start == current.start and _quarter_span(_next(p.end), current.end)
            ),
            None,
        )
        if not previous and not reported:
            continue
        if previous:
            if revised[previous.end] & _EPS and "stock_split_ratio" in current.facts:
                current = current._replace(
                    facts={
                        k: v
                        for k, v in current.facts.items()
                        if k != "stock_split_ratio"
                    }
                )
            previous = _compatible(previous, current, revised, compared)
        if reported:
            changes = revised[current.end] | (
                revised[previous.end] if previous else set()
            )
            reported = reported._replace(
                facts={k: v for k, v in reported.facts.items() if k not in changes}
            )
        result.append(standalone_quarter(current, previous, reported))
    return tuple(result)


def trailing(reports: tuple[Report, ...]) -> tuple[Period, ...]:
    periods, revised, compared = _history(reports)
    quarters = None
    result = []
    for report in sorted(reports, key=lambda r: r.filing.end):
        current = periods[report.filing.end]
        if is_annual(current):
            result.append(trailing_year(current))
            continue
        year = periods.get(
            (date.fromisoformat(current.start) - timedelta(days=1)).isoformat()
        )
        if year and is_annual(year):
            prior = next(
                (
                    p
                    for p in periods.values()
                    if p.start == year.start
                    and 364 <= _days(p.end, current.end) - 1 <= 371
                ),
                None,
            )
            if prior:
                result.append(
                    trailing_year(
                        _compatible(prior, year, revised, compared), year, current
                    )
                )
                continue
        if quarters is None:
            quarters = _quarters(reports, periods, revised, compared)
        four = [q for q in quarters if q.end <= current.end][-4:]
        if (
            len(four) == 4
            and four[-1].end == current.end
            and 364 <= _days(four[0].start, current.end) <= 371
            and all(_next(a.end) == b.start for a, b in pairwise(four))
        ):
            result.append(trailing_year(*four))
    return tuple(result)
