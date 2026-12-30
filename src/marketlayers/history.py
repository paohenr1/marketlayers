from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from statistics import median

from .metrics import (
    _decimal_facts,
    _income_amounts,
    amortization,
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
    "combined_noncurrent",
    "other_current_leases",
    "other_noncurrent_leases",
    "unclassified_borrowings",
    "total_borrowings",
    "converted_common_shares",
    "pooled_common_shares",
    "closing_price",
}
_CASH_FLOWS = {"operating_cash_flow", "investing_cash_flow", "financing_cash_flow"}
_EPS = {"basic_eps", "diluted_eps"}
_SHARES = {
    "basic_shares",
    "diluted_shares",
    "common_shares",
    "issued_shares",
    "treasury_shares",
}
_PER_SHARE = _EPS | {
    "declared_dividend_per_share",
    "dividend_per_share",
    "closing_price",
}
_SPLIT_FIELDS = _SHARES | _PER_SHARE
_FLOWS = (
    FLOW_TAGS.keys() - _SPLIT_FIELDS - {"statutory_tax_rate", "stock_split_ratio"}
) | {
    "net_interest_income",
    "common_dividends_with_equivalents",
    "ordinary_dividends_paid",
    "income_da",
    "note_da",
    "property_purchases",
    "property_deposits",
}
_QUARTER_FLOWS = _FLOWS | _EPS
_CONTINUING_OPERATIONS = {
    "revenue",
    "cost_of_revenue",
    "gross_profit",
    "operating_income",
    "operating_expenses",
    "costs_and_expenses",
    "pretax_income",
    "pretax_before_affiliates",
    "income_tax",
}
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


def _flows(facts):
    if (
        "software_amortization" in facts
        and "intangible_amortization" not in facts
        and (amount := amortization(facts)) is not None
    ):
        return facts | {"intangible_amortization": amount}
    return facts


def standalone_quarter(current, previous, reported=None):
    if previous is None and _quarter_span(current.start, current.end):
        start, amounts = current.start, current.facts.copy()
    else:
        start = _next(previous.end) if previous else reported and reported.start
        if not start or start < current.start or not _quarter_span(start, current.end):
            raise ValueError("Expected one fiscal quarter")
        amounts = {k: v for k, v in current.facts.items() if k in _BALANCES}
    if reported:
        if reported[:3] != (current.cik, start, current.end):
            raise ValueError("Reported quarter does not match")
        amounts.update(reported.facts)
    derived = {}
    if previous:
        if previous[:2] != current[:2] or previous.end < current.start:
            raise ValueError("Expected matching cumulative periods")
        now, before = _flows(current.facts), _flows(previous.facts)
        for key in _QUARTER_FLOWS.intersection(now, before).difference(amounts):
            prior = before[key]
            if key in _EPS and "stock_split_ratio" in current.facts:
                ratio = current.facts["stock_split_ratio"]
                earlier = previous.facts.get("stock_split_ratio", 1)
                if min(earlier, ratio) <= 0:
                    continue
                prior = prior * earlier / ratio
            derived[key] = now[key] - prior
    return Period(
        current.cik, start, current.end, amounts | derived, frozenset(derived)
    )


def trailing_year(*periods):
    _one_issuer(periods)
    if len(periods) == 1 and is_annual(periods[0]):
        return Period(*periods[0])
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
    flows = [_flows(p.facts) for p in periods]
    derived = {
        k: sum(sign * f[k] for sign, f in zip(signs, flows))
        for k in _FLOWS.intersection(*flows)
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
    now = current.facts | _income_amounts(_decimal_facts(current.facts))
    old = previous.facts | _income_amounts(_decimal_facts(previous.facts))
    return {
        f"{k}_growth": (now[k] - old[k]) / abs(old[k])
        for k in _GROWTH & now.keys() & old.keys()
        if old[k] and now[k] is not None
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
    equity = facts.get("consolidated_equity", facts.get("parent_equity"))
    if equity is not None and (total := debt(facts).get("total_debt")) is not None:
        return equity + total


def returns(current, opening=None, *, history=()):
    return _calculate_returns(current, opening, history)[0]


def _calculate_returns(current, opening, history):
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
    result, missing = {}, set()
    income = parent if group is None else group
    if income is not None and "total_assets" in facts:
        if "total_assets" not in before:
            missing.add("return_on_assets")
        elif assets := (facts["total_assets"] + before["total_assets"]) / 2:
            result["return_on_assets"] = income / assets
    for earnings, first, last in (
        (parent, parent_equity(before), parent_equity(facts)),
        (group, before.get("consolidated_equity"), facts.get("consolidated_equity")),
    ):
        if earnings is None or last is None:
            continue
        if first is None:
            missing.add("return_on_equity")
            continue
        missing.discard("return_on_equity")
        if first + last > 0:
            result["return_on_equity"] = earnings / ((first + last) / 2)
        break
    operating = operating_income(facts)
    if operating is None or (capital := _capital(facts)) is None:
        return result, missing
    initial = _capital(before)
    if initial is None:
        missing.add("return_on_invested_capital")
    else:
        capital = (initial + capital) / 2
        funds = cash(before), cash(facts)
        if None not in funds:
            capital -= sum(funds) / 2
    if capital <= 0:
        return result, missing
    rate = _effective(facts)
    if rate is None:
        rate = facts.get("statutory_tax_rate")
    if rate is None or not 0 <= rate <= 1:
        rates = [r for p in history if (r := _effective(p.facts)) is not None]
        rate = median(rates) if rates else facts.get("national_tax_rate")
    if rate is not None and 0 <= rate <= 1:
        result["return_on_invested_capital"] = operating * (1 - rate) / capital
    else:
        missing.add("return_on_invested_capital")
    return result, missing


class History:
    def __init__(self, reports: tuple[Report, ...]):
        _one_issuer(r.filing for r in reports)
        self.reports = reports
        self.periods = periods = {}
        self.revised = {}
        self.confirmed = {}
        applied = set()
        currency_basis = None
        for report in reports:
            filing = report.filing
            for event, ratio in report.splits:
                if event in applied:
                    continue
                applied.add(event)
                for dates, prior in periods.items():
                    facts = prior.facts
                    adjusted = facts.keys() & _SPLIT_FIELDS
                    for key in adjusted:
                        value = facts[key]
                        facts[key] = value * ratio if key in _SHARES else value / ratio
                    if adjusted:
                        periods[dates] = prior._replace(
                            calculated=prior.calculated | adjusted
                        )
            for p in (filing, report.quarter, *report.comparatives):
                if p is None:
                    continue
                if p.cik != filing.cik:
                    raise ValueError("Comparative issuer mismatch")
                dates = p.start, p.end
                previous = periods.setdefault(dates, Period(*p[:3], {}))
                facts = previous.facts
                seen = self.confirmed.setdefault(dates, {})
                group = p.facts.get("consolidated_net_income")
                if (
                    p.end < filing.start
                    and group is not None
                    and p.facts.get("continuing_income", group) != group
                ):
                    end = date.fromisoformat(filing.start) - timedelta(days=1)
                    year = periods.get((p.start, end.isoformat()))
                    if (
                        year
                        and p.end < year.end
                        and "continuing_income" not in year.facts
                    ):
                        added = p.facts.keys() - facts.keys()
                        for key in added & _CONTINUING_OPERATIONS:
                            self.revised.setdefault(dates, {})[key] = filing[1:3]
                moved = ()
                if (
                    p.start < filing.start
                    and "exchange_rate_effect" not in facts
                    and (effect := p.facts.get("exchange_rate_effect"))
                ):
                    shared = _CASH_FLOWS.intersection(facts, p.facts)
                    changed = {k for k in shared if facts[k] != p.facts[k]}
                    if (
                        shared == _CASH_FLOWS
                        and sum(facts[k] - p.facts[k] for k in shared) == effect
                    ):
                        moved = changed
                    if not currency_basis and filing.facts.get("exchange_rate_effect"):
                        currency_basis = filing[1:3]
                        if not shared and any(
                            a == filing.start and b < filing.end for a, b in periods
                        ):
                            changed = _CASH_FLOWS
                        if changed:
                            self.revised.setdefault(currency_basis, {}).update(
                                dict.fromkeys(changed, currency_basis)
                            )
                for key, value in p.facts.items():
                    if key == "stock_split_ratio" and report.splits:
                        continue
                    seen[key] = filing.end
                    if key in facts and key not in previous.calculated:
                        old, value = Decimal(facts[key]), Decimal(value)
                        old_unit = Decimal(1).scaleb(old.as_tuple().exponent)
                        new_unit = Decimal(1).scaleb(value.as_tuple().exponent)
                        difference = abs(old - value)
                        if new_unit > old_unit and difference < new_unit:
                            continue
                        if difference > old_unit / 2:
                            self.revised.setdefault(dates, {})[key] = (
                                currency_basis
                                if currency_basis and key in moved
                                else filing[1:3]
                            )
                    facts[key] = value
                changes = self.revised.get(dates)
                if (
                    changes
                    and is_annual(p)
                    and p.end < filing.start
                    and "net_interest_income" in p.facts
                    and changes.get("noninterest_income")
                    == changes.get("revenue")
                    == filing[1:3]
                ):
                    self.revised.setdefault(filing[1:3], {}).update(
                        (k, v)
                        for k, v in changes.items()
                        if v == filing[1:3] and k in _QUARTER_FLOWS
                    )
                if previous.calculated:
                    periods[dates] = previous._replace(
                        calculated=previous.calculated.difference(p.facts)
                    )
        self.annual = tuple(
            periods[r.filing[1:3]] for r in reports if is_annual(r.filing)
        )

    def _compatible(self, first, *others):
        dates = [p[1:3] for p in (first, *others)]
        changes = [self.revised[d] for d in dates if d in self.revised]
        if not changes:
            return first
        facts = first.facts.copy()
        for key in set().union(*changes):
            updates = [c[key] for c in changes if key in c]
            latest_year = max(updates)[0]
            change = min(end for start, end in updates if start == latest_year)
            if any(self.confirmed.get(d, {}).get(key, d[1]) < change for d in dates):
                facts.pop(key, None)
        return first._replace(facts=facts)

    @cached_property
    def _calendar(self):
        by_start, quarters, years = {}, {}, {}
        for p in self.periods.values():
            by_start.setdefault(p.start, []).append(p)
            if _quarter_span(p.start, p.end):
                quarters[p.end] = None if p.end in quarters else p
            elif is_annual(p):
                years[_next(p.end)] = p
        return by_start, quarters, years

    def _earlier_quarter(self, current, previous, quarter):
        changes = self.revised.get(previous[1:3], {}) | self.revised.get(
            current[1:3], {}
        )
        missing = (changes.keys() & _FLOWS) - quarter.facts.keys()
        if not missing:
            return quarter
        totals = {}
        derived = set()
        for report in reversed(self.reports):
            cycle = report.filing.start
            for p in (report.filing, *report.comparatives):
                if p[1:3] == current[1:3]:
                    totals[cycle] = p.facts
                elif p[1:3] == previous[1:3] and cycle in totals:
                    for key in missing.intersection(totals[cycle], p.facts):
                        if cycle < changes[key][0]:
                            quarter.facts[key] = totals[cycle][key] - p.facts[key]
                            self.revised.setdefault(quarter[1:3], {})[key] = changes[
                                key
                            ]
                            missing.remove(key)
                            derived.add(key)
            if not missing:
                break
        return quarter._replace(calculated=quarter.calculated | derived)

    @cached_property
    def quarterly(self) -> tuple[Period, ...]:
        by_start, quarters, _ = self._calendar
        periods = self.periods
        result = []
        for report in self.reports:
            current = periods[report.filing[1:3]]
            if _quarter_span(current.start, current.end):
                result.append(current)
                continue
            for previous in by_start[current.start]:
                if _quarter_span(_next(previous.end), current.end):
                    break
            else:
                previous = None
            if previous:
                reported = periods.get((_next(previous.end), current.end))
            elif report.quarter:
                reported = periods[report.quarter[1:3]]
            else:
                reported = quarters.get(current.end)
                if reported is None:
                    continue
            changes = self.revised.get(current[1:3])
            if previous:
                previous = self._compatible(previous, current)
                if reported and changes:
                    seen = self.confirmed[reported[1:3]]
                    facts = reported.facts.copy()
                    available = _BALANCES | _QUARTER_FLOWS.intersection(previous.facts)
                    for key in changes.keys() & available:
                        if changes[key][1] > seen.get(key, current.end):
                            facts.pop(key, None)
                    reported = reported._replace(facts=facts)
            quarter = standalone_quarter(current, previous, reported)
            if previous:
                quarter = self._earlier_quarter(current, previous, quarter)
            if reported and reported.calculated:
                quarter = quarter._replace(
                    calculated=quarter.calculated | reported.calculated
                )
            result.append(quarter)
        return tuple(result)

    @cached_property
    def trailing(self) -> tuple[Period, ...]:
        by_start, _, years = self._calendar
        quarter_ends = None
        result = []
        for index, report in enumerate(self.reports):
            current = self.periods[report.filing[1:3]]
            if is_annual(current):
                result.append(current)
                continue
            year = years.get(current.start)
            baseline = None
            if year:
                prior = next(
                    (
                        p
                        for p in by_start[year.start]
                        if 364 <= _days(p.end, current.end) - 1 <= 371
                    ),
                    None,
                )
                if prior:
                    compatible = self._compatible(prior, year, current)
                    baseline = trailing_year(compatible, year, current)
                    result.append(baseline)
                    if prior.facts.keys() == compatible.facts.keys():
                        continue
            if quarter_ends is None:
                if index < 3:
                    continue
                quarter_ends = {q.end: i for i, q in enumerate(self.quarterly, 1)}
            stop = quarter_ends.get(current.end, 0)
            if stop < 4:
                continue
            four = self.quarterly[stop - 4 : stop]
            if 364 <= _days(four[0].start, current.end) <= 371 and all(
                _next(a.end) == b.start for a, b in pairwise(four)
            ):
                first = self._compatible(*four)
                summed = trailing_year(first, *four[1:])
                if baseline is None:
                    result.append(summed)
                elif baseline.start == summed.start:
                    result[-1] = baseline._replace(
                        facts=summed.facts | baseline.facts,
                        calculated=baseline.calculated | summed.calculated,
                    )
        return tuple(result)
