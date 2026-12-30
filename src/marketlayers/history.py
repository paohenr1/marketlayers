from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from statistics import median

from .metrics import (
    OPERATING_BREAKDOWN,
    _decimal_facts,
    _income_amounts,
    amortization,
    cash,
    cost_of_revenue,
    debt,
    operating_expenses,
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
    "additional_current_debt",
    "additional_noncurrent_debt",
    "combined_noncurrent",
    "other_current_leases",
    "other_noncurrent_leases",
    "conflicting_lease_locations",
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
_SPLIT_FIELDS = {
    *_SHARES,
    *_EPS,
    "declared_dividend_per_share",
    "dividend_per_share",
    "closing_price",
}
_FLOWS = (
    FLOW_TAGS.keys() - _SPLIT_FIELDS - {"statutory_tax_rate", "stock_split_ratio"}
) | {
    "net_interest_income",
    "product_cost",
    "service_cost",
    "common_dividends_with_equivalents",
    "ordinary_dividends_paid",
    "da_excluding_intangible_amortization",
    "income_da",
    "note_da",
    "property_purchases",
    "property_deposits",
}
_QUARTER_FLOWS = _FLOWS | _EPS
_CONTINUING_OPERATIONS = {
    "revenue",
    "cost_of_revenue",
    "product_cost",
    "service_cost",
    "gross_profit",
    "operating_income",
    *OPERATING_BREAKDOWN,
    "operating_expenses",
    "costs_and_expenses",
    "pretax_income",
    "pretax_before_affiliates",
    "equity_method_income",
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


def _flows(*periods):
    net = "interest_income_expense_net"
    use_net = any(net in p.facts for p in periods)
    use_cost = any("cost_of_revenue" in p.facts for p in periods)
    for period in periods:
        facts = period.facts
        if (
            "selling_general_administrative" in facts
            and "operating_expenses" not in facts
        ):
            facts = facts | {"operating_expenses": operating_expenses(facts)}
        if (
            use_cost
            and "cost_of_revenue" not in facts
            and (cost := cost_of_revenue(facts)) is not None
        ):
            facts = facts | {"cost_of_revenue": cost}
        if (
            "software_amortization" in facts
            and "intangible_amortization" not in facts
            and (amount := amortization(facts)) is not None
        ):
            facts = facts | {"intangible_amortization": amount}
        if (
            use_net
            and net not in facts
            and "interest_income" in facts
            and "interest_expense" in facts
        ):
            facts = facts | {net: facts["interest_income"] - facts["interest_expense"]}
        yield facts


def _missing_quarter_fields(available, facts):
    missing = available.difference(facts)
    gross = {"interest_income", "interest_expense"}
    if "interest_income_expense_net" in facts or gross <= facts.keys():
        missing -= gross | {"interest_income_expense_net"}
    return missing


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
    calculated = set(reported.calculated) if isinstance(reported, Period) else set()
    if previous:
        if previous[:2] != current[:2] or previous.end < current.start:
            raise ValueError("Expected matching cumulative periods")
        now, before = _flows(current, previous)
        for key in _missing_quarter_fields(
            _QUARTER_FLOWS.intersection(now, before), amounts
        ):
            if (
                key == "operating_expenses"
                and "selling_general_administrative" in amounts
            ):
                continue
            prior = before[key]
            if key in _EPS and "stock_split_ratio" in current.facts:
                ratio = current.facts["stock_split_ratio"]
                earlier = previous.facts.get("stock_split_ratio", 1)
                if min(earlier, ratio) <= 0:
                    continue
                prior = prior * earlier / ratio
            amounts[key] = now[key] - prior
            calculated.add(key)
    return Period(current.cik, start, current.end, amounts, frozenset(calculated))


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
    flows = list(_flows(*periods))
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
        self.reports = reports
        self.periods = periods = {}
        self.revised = defaultdict(dict)
        self.confirmed = defaultdict(dict)
        applied = set()
        currency_basis = None
        for report in reports:
            filing = report.filing
            basis = filing[1:3]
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
            for p in filter(None, (filing, report.quarter, *report.comparatives)):
                if p.cik != reports[0].filing.cik:
                    if p is filing:
                        raise ValueError("Mixed issuers")
                    raise ValueError("Comparative issuer mismatch")
                dates = p[1:3]
                previous = periods.get(dates)
                old = previous.facts if previous else {}
                adjusted = previous.calculated if previous else frozenset()
                merged = old | p.facts
                if "selling_general_administrative" in p.facts:
                    for k in OPERATING_BREAKDOWN.intersection(old).difference(p.facts):
                        del merged[k]
                if report.splits:
                    merged.pop("stock_split_ratio", None)
                if p.end < filing.end:
                    self.confirmed[dates].update(dict.fromkeys(p.facts, filing.end))
                changes = {}
                for k in (old.keys() & p.facts.keys()) - adjusted:
                    prior, value = Decimal(old[k]), Decimal(p.facts[k])
                    if prior == value and prior.same_quantum(value):
                        continue
                    if (
                        k == "total_assets"
                        and p.end < filing.start
                        and "total_liabilities" in old
                        and p.facts.keys().isdisjoint(
                            {
                                "total_liabilities",
                                "consolidated_equity",
                                "parent_equity",
                            }
                        )
                    ):
                        merged[k] = prior
                        continue
                    unit = Decimal(1).scaleb(value.as_tuple().exponent)
                    prior_unit = Decimal(1).scaleb(prior.as_tuple().exponent)
                    difference = abs(prior - value)
                    if unit > prior_unit and difference < unit:
                        merged[k] = prior
                    elif difference > prior_unit / 2:
                        changes[k] = basis
                periods[dates] = Period(*p[:3], merged, adjusted.difference(p.facts))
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
                        added = p.facts.keys() - old.keys()
                        for k in added & _CONTINUING_OPERATIONS:
                            changes[k] = basis
                if (
                    p.start < filing.start
                    and "exchange_rate_effect" not in old
                    and (effect := p.facts.get("exchange_rate_effect"))
                ):
                    shared = _CASH_FLOWS.intersection(old, p.facts)
                    delta = {k: old[k] - p.facts[k] for k in shared}
                    if not currency_basis and filing.facts.get("exchange_rate_effect"):
                        currency_basis = basis
                        changed = {k for k in shared if delta[k]}
                        if not shared and any(
                            a == filing.start and b < filing.end for a, b in periods
                        ):
                            changed = _CASH_FLOWS
                        self.revised[basis].update(dict.fromkeys(changed, basis))
                    if (
                        currency_basis
                        and shared == _CASH_FLOWS
                        and sum(delta.values()) == effect
                    ):
                        for k in changes.keys() & shared:
                            changes[k] = currency_basis
                if not changes:
                    continue
                self.revised[dates].update(changes)
                if (
                    p.end < filing.start
                    and "net_interest_income" in p.facts
                    and {"noninterest_income", "revenue"} <= changes.keys()
                    and is_annual(p)
                ):
                    self.revised[basis].update(
                        (k, v)
                        for k, v in changes.items()
                        if v == basis and k in _QUARTER_FLOWS
                    )
        self.annual = tuple(
            periods[r.filing[1:3]] for r in reports if is_annual(r.filing)
        )

    def _compatible(self, first, *others):
        dates = [p[1:3] for p in (first, *others)]
        changes = [self.revised[d] for d in dates if d in self.revised]
        blocked = {}
        for key in set().union(*changes).intersection(first.facts):
            updates = [c[key] for c in changes if key in c]
            latest_year = max(updates)[0]
            basis = min(event for event in updates if event[0] == latest_year)
            if any(self.confirmed[d].get(key, d[1]) < basis[1] for d in dates):
                blocked[key] = basis
        if not blocked:
            return first, blocked
        rejected = blocked.keys()
        if not OPERATING_BREAKDOWN.isdisjoint(blocked):
            rejected = rejected | OPERATING_BREAKDOWN
        facts = {k: v for k, v in first.facts.items() if k not in rejected}
        return first._replace(facts=facts), blocked

    @cached_property
    def _calendar(self):
        by_start, quarters, years = defaultdict(list), {}, {}
        for p in self.periods.values():
            by_start[p.start].append(p)
            if _quarter_span(p.start, p.end):
                quarters[p.end] = None if p.end in quarters else p
            elif is_annual(p):
                years[_next(p.end)] = p
        return by_start, quarters, years

    def _earlier_quarter(self, current, previous, quarter, blocked):
        missing = _missing_quarter_fields(_FLOWS.intersection(blocked), quarter.facts)
        if not missing:
            return quarter
        revisions = self.revised.get(current[1:3], {})
        totals = {}
        derived = set()
        for report in reversed(self.reports):
            cycle = report.filing.start
            for p in (report.filing, *report.comparatives):
                if p[1:3] == current[1:3]:
                    totals[cycle] = p.facts
                elif p[1:3] == previous[1:3] and cycle in totals:
                    for key in missing.intersection(totals[cycle], p.facts):
                        if cycle >= blocked[key][0] or (
                            cycle == current.start
                            and revisions.get(key) == current[1:3]
                        ):
                            continue
                        quarter.facts[key] = totals[cycle][key] - p.facts[key]
                        self.revised[quarter[1:3]][key] = blocked[key]
                        missing.remove(key)
                        derived.add(key)
            if not missing:
                break
        return quarter._replace(calculated=quarter.calculated | derived)

    @cached_property
    def quarterly(self) -> tuple[Period, ...]:
        by_start, quarters, _ = self._calendar
        result = []
        for report in self.reports:
            dates = report.filing[1:3]
            current = self.periods[dates]
            if _quarter_span(*dates):
                result.append(current)
                continue
            blocked = {}
            for previous in by_start[current.start]:
                start = _next(previous.end)
                if not _quarter_span(start, current.end):
                    continue
                reported = self.periods.get((start, current.end))
                previous, blocked = self._compatible(previous, current)
                if reported and (changes := self.revised.get(dates)):
                    seen = self.confirmed[reported[1:3]]
                    facts = reported.facts.copy()
                    available = _BALANCES | _QUARTER_FLOWS.intersection(previous.facts)
                    for key in changes.keys() & available:
                        if changes[key][1] > seen.get(key, current.end):
                            facts.pop(key, None)
                    reported = reported._replace(facts=facts)
                break
            else:
                previous = None
                if report.quarter:
                    reported = self.periods[report.quarter[1:3]]
                elif not (reported := quarters.get(current.end)):
                    continue
            quarter = standalone_quarter(current, previous, reported)
            if blocked:
                quarter = self._earlier_quarter(current, previous, quarter, blocked)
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
                for prior in by_start[year.start]:
                    if 364 <= _days(prior.end, current.end) - 1 <= 371:
                        compatible, blocked = self._compatible(prior, year, current)
                        baseline = trailing_year(compatible, year, current)
                        result.append(baseline)
                        break
            if index < 3 or (baseline and not blocked):
                continue
            if quarter_ends is None:
                quarter_ends = {q.end: i for i, q in enumerate(self.quarterly, 1)}
            stop = quarter_ends.get(current.end, 0)
            if stop < 4:
                continue
            four = self.quarterly[stop - 4 : stop]
            if 364 <= _days(four[0].start, current.end) <= 371 and all(
                _next(a.end) == b.start for a, b in pairwise(four)
            ):
                first, _ = self._compatible(*four)
                summed = trailing_year(first, *four[1:])
                if baseline is None:
                    result.append(summed)
                elif baseline.start == summed.start:
                    result[-1] = baseline._replace(
                        facts=summed.facts | baseline.facts,
                        calculated=baseline.calculated | summed.calculated,
                    )
        return tuple(result)
