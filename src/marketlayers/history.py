import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from statistics import median

from .metrics import (
    _CAPEX_PARTS,
    _COST_PARTS,
    _MARGINS,
    _da,
    _decimal_facts,
    _gross,
    _income_amounts,
    _share_counts,
    amortization,
    cash,
    cost_fields,
    debt,
    earnings,
    operating_cash_flow,
    parent_equity,
    parent_income,
    pretax_income,
    revenue,
)
from .models import (
    Metrics,
    Period,
    Report,
    is_annual,
    quarter_span,
    quarter_start,
    reconciles,
    same_currency,
)
from .reader import BALANCE_TAGS, CASH_PARTS, FINANCE_LABELS, FLOW_FIELDS

_BALANCES = BALANCE_TAGS.keys() | {
    "working_capital",
    "period_end_cash",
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
    "other_secured_financings",
    "additional_borrowings",
    "total_borrowings",
    "converted_common_shares",
    "closing_price",
}
_CASH_FLOWS = {"operating_cash_flow", "investing_cash_flow", "financing_cash_flow"}
_OWNERSHIP = {"parent_net_income", "consolidated_net_income", "noncontrolling_income"}
_DA_TOTALS = {"cash_flow_da", "income_da", "note_da", "depreciation_and_amortization"}
_EPS = {"basic_eps", "diluted_eps"}
_SHARES = {
    "pooled_common_shares",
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
_FLOWS = (FLOW_FIELDS - _SPLIT_FIELDS - {"statutory_tax_rate", "stock_split_ratio"}) | {
    *_COST_PARTS,
    "common_dividends_with_equivalents",
    "ordinary_dividends_paid",
    "income_da",
    "note_da",
    "depreciation_and_amortization",
    "property_purchases",
    "property_deposits",
}
_QUARTER_FLOWS = _FLOWS | _EPS
_CONTINUING_OPERATIONS = {
    "continuing_income",
    "ebit",
    "ebitda",
    "interest_expense",
    "interest_income",
    "interest_income_expense_net",
    *FINANCE_LABELS,
    "revenue",
    "cost_of_revenue",
    "gross_profit",
    "operating_income",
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


def _one_series(periods):
    if len({p.cik for p in periods}) > 1:
        raise ValueError("Mixed issuers")
    if periods:
        same_currency(*periods)


def _fields(names, allowed=_FLOWS):
    return {
        k for k in names if k in allowed or k.startswith(("capex:", "direct_cost:"))
    }


def _flows(*periods):
    net = "interest_income_expense_net"
    cash = "operating_cash_flow"
    needed = {k for k in (net, "cost_of_revenue") if any(k in p.facts for p in periods)}
    if any(cash in p.facts and not CASH_PARTS <= p.facts.keys() for p in periods):
        needed.add(cash)
    for period in periods:
        facts = period.facts
        missing = needed - facts.keys()
        extra = {}
        if (
            "cost_of_revenue" in missing
            and {"product_cost", "service_cost"} <= facts.keys()
        ):
            extra["cost_of_revenue"] = sum(facts[k] for k in cost_fields(facts))
        if cash in missing and (flow := operating_cash_flow(facts)) is not None:
            extra[cash] = flow
        if net in missing and {"interest_income", "interest_expense"} <= facts.keys():
            extra[net] = facts["interest_income"] - facts["interest_expense"]
        if (amort := amortization(facts)) is not None:
            if "intangible_amortization" not in facts:
                extra["intangible_amortization"] = amort
            base = facts.get("da_excluding_intangible_amortization")
            if base is not None and "cash_flow_da" not in facts:
                extra["cash_flow_da"] = base + amort
        yield {**facts, **extra} if extra else facts


def _missing_quarter_fields(names, facts, allowed=_FLOWS, *, calculated=()):
    missing = _fields(names - facts.keys(), allowed)
    gross = {"interest_income", "interest_expense"}
    if "interest_income_expense_net" in facts or gross <= facts.keys():
        missing -= gross | {"interest_income_expense_net"}
    if {"product_cost", "service_cost"} <= facts.keys() - calculated:
        missing -= cost_fields(missing) | {"cost_of_revenue"}
    return missing


def standalone_quarter(current, previous, reported=None):
    same_currency(current, previous, reported)
    if previous is None and _quarter_span(current.start, current.end):
        start, amounts = current.start, current.facts.copy()
    else:
        start = _next(previous.end) if previous else reported and reported.start
        if not start or start < current.start or not _quarter_span(start, current.end):
            raise ValueError("Expected one fiscal quarter")
        amounts = _closing(current)
    if reported:
        if reported[:3] != (current.cik, start, current.end):
            raise ValueError("Reported quarter does not match")
        if (
            "annual_basic_shares" in amounts
            and _share_counts(reported.facts)[1] is not None
        ):
            del amounts["annual_basic_shares"]
        amounts.update(reported.facts)
    calculated = set(reported.calculated) if isinstance(reported, Period) else set()
    if previous:
        if previous[:2] != current[:2] or previous.end < current.start:
            raise ValueError("Expected matching cumulative periods")
        now, before = _flows(current, previous)
        for key in _missing_quarter_fields(
            now.keys() & before.keys(), amounts, _QUARTER_FLOWS, calculated=calculated
        ):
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


def _consecutive(periods):
    return 364 <= _days(periods[0].start, periods[-1].end) <= 371 and all(
        _next(a.end) == b.start for a, b in pairwise(periods)
    )


def trailing_year(*periods):
    _one_series(periods)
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
            and 364 <= _days(start, current.end) <= 371
        ):
            raise ValueError("Expected comparable fiscal periods")
    elif len(periods) == 4 and all(_quarter_span(p.start, p.end) for p in periods):
        if not _consecutive(periods):
            raise ValueError("Expected consecutive quarters")
        start = periods[0].start
    else:
        raise ValueError(
            "Expected a fiscal year, two comparable YTDs and a year, or four quarters"
        )
    result = _trailing_amounts(periods, start)
    current = periods[-1]
    return (
        _with_quarter_shares(result, current)
        if _quarter_span(current.start, current.end)
        else result
    )


def _with_quarter_shares(period, quarter):
    if not quarter or "basic_shares" not in quarter.facts:
        return period
    if _share_counts(period.facts)[1] is not None:
        return period
    return period._replace(
        facts=period.facts | {"quarterly_basic_shares": quarter.facts["basic_shares"]}
    )


def _closing(period):
    balances = Metrics(
        ((k, v) for k, v in period.facts.items() if k in _BALANCES),
        currency=period.currency,
    )
    if (
        balances
        and "basic_shares" in period.facts
        and is_annual(period)
        and _share_counts(balances)[1] is None
    ):
        balances["annual_basic_shares"] = period.facts["basic_shares"]
    return balances


def _closing_period(period, years, quarters):
    if not (balances := _closing(period)):
        return
    start = date.fromisoformat(period.start)
    end = date.fromisoformat(period.end)
    after = end + timedelta(days=1)
    months = 12 * (after.year - start.year) + after.month - start.month
    if start.day == after.day == 1 and months in (3, 6, 9, 12):
        if any(
            year.start <= period.end <= year.end
            and _days(year.start, year.end) not in (365, 366)
            for year in years
        ):
            return
        first = quarter_start(end, quarters)
    elif (after - start).days in (91, 182, 273, 364) and any(
        year.start == period.start and _days(year.start, year.end) == 364
        for year in years
    ):
        first = after - timedelta(weeks=13 * quarters)
    else:
        return
    return Period(period.cik, first.isoformat(), period.end, balances)


def _trailing_amounts(periods, start, baseline=None):
    current = periods[-1]
    flows = list(_flows(*periods))
    amounts = _closing(current)
    keys = set(flows[0]).intersection(*flows[1:])
    if baseline:
        amounts.update(baseline.facts)
        keys.difference_update(amounts)
        if (costs := cost_fields(keys)) and cost_fields(baseline.facts):
            keys.difference_update(costs)
    keys = _fields(keys)
    if len(flows) == 3:
        prior, year, now = flows
        for key in keys:
            amounts[key] = sum((-prior[key], year[key], now[key]))
    else:
        for key in keys:
            amounts[key] = sum(f[key] for f in flows)
    return Period(current.cik, start, current.end, amounts, frozenset(keys))


def growth(current, previous):
    _one_series((current, previous))
    if (
        not 364 <= _days(previous.end, current.end) - 1 <= 371
        or not 364 <= _days(previous.start, current.start) - 1 <= 371
    ):
        raise ValueError("Expected comparable periods one year apart")
    now, old = (
        p.facts | _income_amounts(_decimal_facts(p.facts), allow_pretax=True)
        for p in (current, previous)
    )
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


def returns(current, opening=None, *, history=(), tax_domicile=None):
    facts = _decimal_facts(current.facts)
    if tax_domicile is not None:
        if not isinstance(tax_domicile, str) or not re.fullmatch(
            "[a-zA-Z]{2}", tax_domicile
        ):
            raise ValueError("Expected a two-letter tax domicile")
        tax_domicile = tax_domicile.upper()
    if opening and (opening.cik != current.cik or _next(opening.end) != current.start):
        raise ValueError("Expected the preceding balance sheet")
    history = [p for p in history if p.cik == current.cik and p.end < current.start]
    same_currency(current, opening, *history)
    prior = next(
        (p.facts for p in history if is_annual(p) and _next(p.end) == current.start), {}
    )
    before = _decimal_facts({**prior, **opening.facts} if opening else prior)
    parent = parent_income(facts)
    group = facts.get("consolidated_net_income")
    if group is None and parent is not None and "noncontrolling_income" in facts:
        group = parent + facts["noncontrolling_income"]
    result = {}
    income = parent if group is None else group
    if income is not None and "total_assets" in facts:
        assets = facts["total_assets"]
        if "total_assets" in before:
            assets = (assets + before["total_assets"]) / 2
        if assets:
            result["return_on_assets"] = Decimal(income) / assets
    equity = parent_equity(facts)
    if parent is not None and equity is not None:
        first = parent_equity(before)
        if (
            "noncontrolling_equity" not in before
            and "parent_equity" not in before
            and ("parent_equity" in facts or "noncontrolling_equity" in facts)
        ):
            first = None
        if first is not None:
            equity = (equity + first) / 2
        if equity > 0:
            result["return_on_equity"] = Decimal(parent) / equity
    sales = revenue(facts)
    operating, _ = earnings(facts, sales, _gross(facts, sales), allow_pretax=True)
    if operating is None or (capital := _capital(facts)) is None:
        return result
    initial = _capital(before)
    if initial is not None:
        capital = (initial + capital) / 2
        funds = cash(before), cash(facts)
        if None not in funds:
            capital -= sum(funds) / 2
    if capital <= 0:
        return result
    rate = _effective(facts)
    if rate is None:
        rate = facts.get("statutory_tax_rate")
    if rate is None or not 0 <= rate <= 1:
        rates = [
            r for p in history if (r := _effective(_decimal_facts(p.facts))) is not None
        ]
        rate = median(rates) if rates else facts.get("national_tax_rate")
    if rate is None or not 0 <= rate <= 1:
        if tax_domicile not in (None, "US"):
            return result
        rate = Decimal("0.21")
    result["return_on_invested_capital"] = operating * (1 - rate) / capital
    return result


_RECLASSIFICATIONS = (
    ("interest_expense", "operating_interest_expense"),
    ("interest_income_expense_net", "net_interest_income"),
    ("short_term_borrowings", "current_maturities"),
    ("current_maturities", "debt_noncurrent"),
    ("debt_current", "debt_noncurrent"),
    ("current_maturities_with_leases", "noncurrent_debt_with_leases"),
)
_BALANCE_TOTALS = {"total_liabilities", "consolidated_equity", "parent_equity"}
_GROSS_CAPEX = {"productive_asset_purchases", "ppe_purchases", "combined_capex"}
_SPENDING = _GROSS_CAPEX | _CAPEX_PARTS


def _combine(periods, target, parts):
    for dates, earlier in periods.items():
        values = earlier.facts
        if parts <= values.keys() and (target in parts or target not in values):
            values[target] = sum(values.pop(k) for k in parts)
            if len(parts) > 1:
                periods[dates] = earlier._replace(
                    calculated=earlier.calculated | {target}
                )


def _reclassify(periods, p, old, merged):
    facts = p.facts
    if "cash_flow_da" not in facts and (
        "da_excluding_intangible_amortization" in facts or "income_da" in facts
    ):
        merged.pop("cash_flow_da", None)
    if (
        "short_term_borrowings" in facts
        and "debt_current" not in facts
        and old.get("debt_current") == facts.get("current_maturities")
    ):
        merged.pop("debt_current", None)
    pairs = _RECLASSIFICATIONS
    if inputs := cost_fields(facts):
        prior = cost_fields(old)
        removed, added = prior - inputs, inputs - prior
        for key in removed:
            merged.pop(key)
        if (
            removed
            and len(added) == 1
            and all(k.startswith("direct_cost:") for k in removed | added)
        ):
            target = added.pop()
            if len(removed) == 1:
                pairs = (*pairs, (removed.pop(), target))
            elif set(target.partition(":")[2].split()) - {"and"} == {
                word
                for key in removed
                for word in key.partition(":")[2].split()
                if word != "and"
            } and reconciles(facts[target], *(old[k] for k in removed)):
                _combine(periods, target, removed)
    elif facts.get("cost_of_revenue") and "cost_of_revenue" not in old:
        prior = cost_fields(old)
        if len(prior) == 1 and (part := prior.pop()).startswith("direct_cost:"):
            pairs = (*pairs, (part, "cost_of_revenue"))
    removed = {
        k
        for k in old.keys() - facts.keys()
        if old[k] and (k in _SPENDING or k.startswith("capex:"))
    }
    if removed:
        changed = [
            k
            for k in facts
            if (k in _SPENDING or k.startswith("capex:"))
            and facts[k]
            and facts[k] != old.get(k)
        ]
        if len(changed) == 1:
            target = changed[0]
            parts = removed | ({target} if target in old else set())
            if (
                target in _GROSS_CAPEX
                or len(parts) > 1
                or parts.isdisjoint(_GROSS_CAPEX)
            ) and reconciles(facts[target], *(old[k] for k in parts)):
                for key in removed:
                    del merged[key]
                _combine(periods, target, parts)
    for source, target in pairs:
        if source in facts:
            source, target = target, source
        if source in facts or target not in facts or old.get(source) != facts[target]:
            continue
        if source in _BALANCES:
            if target not in old and facts[target] > 0:
                merged.pop(source)
            continue
        merged.pop(source, None)
        for (start, end), earlier in periods.items():
            if end > p.end or start < p.start and not source.startswith("direct_cost:"):
                continue
            if source in earlier.facts and target not in earlier.facts:
                if target == "cost_of_revenue" and len(cost_fields(earlier.facts)) != 1:
                    continue
                earlier.facts[target] = earlier.facts.pop(source)


def interim_windows(reports, today=None):
    years = {r.filing.start: r.filing for r in reports if is_annual(r.filing)}
    if not years:
        return {}
    if today:
        latest = next(reversed(years.values()))
        years[_next(latest.end)] = latest
    reported = {
        date.fromisoformat(r.filing.end)
        for r in reports
        if today or r.filing.start in years
    }
    windows = {}
    for first, year in years.items():
        start = date.fromisoformat(first)
        last = date.fromisoformat(year.end)
        weekly = (last - date.fromisoformat(year.start)).days == 363
        if not weekly and (start.day != 1 or (last + timedelta(days=1)).day != 1):
            continue
        for q in (1, 2, 3):
            if weekly:
                end = start + timedelta(weeks=13 * q, days=-1)
            else:
                y, m = divmod(start.year * 12 + start.month - 1 + 3 * q, 12)
                end = date(y, m + 1, 1) - timedelta(days=1)
            if (not today or end <= today) and all(
                abs((day - end).days) > 7 for day in reported
            ):
                windows[end] = (start, year)
    return windows


def _pair_margins(period, prior, added):
    sales = revenue(period.facts)
    if sales is None or not prior["revenue"]:
        return
    revised = not reconciles(sales, prior["revenue"])
    for margin, key in _MARGINS.items():
        if key in added and (
            margin in period.calculated or revised and margin not in period.facts
        ):
            added[margin] = added[key] / prior["revenue"]


def _discontinued(facts):
    return (
        "continuing_income" in facts
        and "consolidated_net_income" in facts
        and facts["continuing_income"] != facts["consolidated_net_income"]
    )


def _continuing(keys):
    return _CONTINUING_OPERATIONS.intersection(keys) | cost_fields(keys)


class History:
    def __init__(self, reports: tuple[Report, ...]):
        self.reports = reports
        self.periods = periods = {}
        self.revised = defaultdict(dict)
        self.confirmed = defaultdict(dict)
        self._recasts = defaultdict(set)
        self._earlier = {}
        applied = set()
        currency_basis = None
        restated = defaultdict(dict)
        year = None
        for index, report in enumerate(reports):
            filing = report.filing
            same_currency(
                reports[0].filing,
                filing,
                report.quarter,
                report.opening,
                *report.comparatives,
            )
            basis = filing[1:3]
            annual = is_annual(filing)
            if annual:
                recast = set()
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
                old, adjusted = previous[3:] if previous else ({}, frozenset())
                changes = {}
                if old:
                    merged = old | p.facts
                    _reclassify(periods, p, old, merged)
                    for k in (old.keys() & p.facts.keys()) - adjusted:
                        prior, value = Decimal(old[k]), Decimal(p.facts[k])
                        if prior == value and prior.same_quantum(value):
                            continue
                        if (
                            k == "total_assets"
                            and p.end < filing.start
                            and "total_liabilities" in old
                            and _BALANCE_TOTALS.isdisjoint(p.facts)
                        ):
                            merged[k] = prior
                            continue
                        scale = value.as_tuple().exponent
                        if scale > prior.as_tuple().exponent and abs(
                            prior - value
                        ) < Decimal(1).scaleb(scale):
                            merged[k] = prior
                        elif k not in _BALANCES and not reconciles(value, prior):
                            changes[k] = basis
                else:
                    merged = p.facts.copy()
                if (
                    "revenue" in changes
                    and "continuing_income" in p.facts
                    and _discontinued(merged)
                ):
                    changes.update(dict.fromkeys(_continuing(merged), basis))
                    self._earlier[p.end] = index
                    for k in _continuing(old) - p.facts.keys():
                        merged.pop(k, None)
                if report.splits:
                    merged.pop("stock_split_ratio", None)
                if p.end < filing.end:
                    self.confirmed[dates].update(dict.fromkeys(p.facts, filing.end))
                    if changed_balances := p.facts.keys() & _BALANCES:
                        restated[p.end].update(dict.fromkeys(changed_balances, dates))
                periods[dates] = Period(*p[:3], merged, adjusted.difference(p.facts))
                if _discontinued(p.facts):
                    if (
                        annual
                        and changes
                        and _next(p.end) == filing.start
                        and is_annual(p)
                        and _discontinued(filing.facts)
                    ):
                        recast = _continuing(changes)
                        if not _discontinued(old):
                            self._confirm_interims(p, filing, changes)
                        prior_report = reports[index - 1].filing if index else None
                        if (
                            prior_report
                            and prior_report.start == filing.start
                            and not _discontinued(prior_report.facts)
                        ):
                            self.revised[basis].update(dict.fromkeys(recast, basis))
                    elif (
                        not annual
                        and year
                        and year.start <= p.start <= p.end < year.end
                    ):
                        if "continuing_income" not in year.facts:
                            added = _continuing(p.facts.keys() - old.keys())
                            changes.update(dict.fromkeys(added, basis))
                        elif _discontinued(year.facts):
                            matched = _continuing(changes)
                            if "continuing_income" in old:
                                matched &= recast
                                if "revenue" in changes and _discontinued(old):
                                    self.revised[year[1:3]].update(
                                        dict.fromkeys(matched, year[1:3])
                                    )
                            self.confirmed[year[1:3]].update(
                                dict.fromkeys(matched, filing.end)
                            )
                if (
                    p.start < filing.start
                    and "exchange_rate_effect" not in old
                    and (effect := p.facts.get("exchange_rate_effect"))
                ):
                    delta = {
                        k: old[k] - p.facts[k]
                        for k in _CASH_FLOWS.intersection(old, p.facts)
                    }
                    if not currency_basis and filing.facts.get("exchange_rate_effect"):
                        currency_basis = basis
                        changed = {k for k, amount in delta.items() if amount}
                        if not delta and any(
                            a == filing.start and b < filing.end for a, b in periods
                        ):
                            changed = _CASH_FLOWS
                        self.revised[basis].update(dict.fromkeys(changed, basis))
                    if (
                        currency_basis
                        and delta.keys() == _CASH_FLOWS
                        and reconciles(effect, *delta.values())
                    ):
                        for k in changes.keys() & delta.keys():
                            changes[k] = currency_basis
                if changes:
                    self.revised[dates].update(changes)
                    self._recasts[index].add(p.end)
            if annual:
                year = filing
        for dates, p in periods.items():
            for k, source in restated.get(p.end, {}).items():
                if source != dates and k in p.facts:
                    p.facts[k] = periods[source].facts.get(k, p.facts[k])
        self.annual = tuple(
            periods[r.filing[1:3]] for r in reports if is_annual(r.filing)
        )

    def _confirm_interims(self, year, filing, changes):
        for dates, seen in self.confirmed.items():
            if dates[0] != year.start or dates[1] >= year.end:
                continue
            if seen.get("continuing_income", "") < filing.start or not _discontinued(
                self.periods[dates].facts
            ):
                continue
            for k in changes.keys() & seen.keys():
                if seen[k] >= filing.start:
                    seen[k] = filing.end

    def _compatible(self, first, *others):
        dates = [p[1:3] for p in (first, *others)]
        events = defaultdict(list)
        for d in dates:
            for key, event in self.revised.get(d, {}).items():
                if key in first.facts:
                    events[key].append(event)
        blocked = {}
        for key, updates in events.items():
            latest = max(updates)[0]
            basis = min(event for event in updates if event[0] == latest)
            if (
                len(dates) == 3
                and dates[2][0] == basis[0]
                and dates[2][1] < basis[1]
                and self.confirmed.get(dates[1], {}).get(key, dates[1][1]) >= basis[1]
                and key not in self.revised.get(dates[1], {})
            ):
                continue
            if any(self.confirmed.get(d, {}).get(key, d[1]) < basis[1] for d in dates):
                blocked[key] = basis
                if first.facts[key] and (key in _SPENDING or key.startswith("capex:")):
                    for name in first.facts:
                        if name in _CAPEX_PARTS or name.startswith("capex:"):
                            blocked.setdefault(name, basis)
        if blocked:
            facts = first.facts.copy()
            for key in blocked:
                del facts[key]
            if "operating_income" in blocked or "ebit" in blocked:
                for key in FINANCE_LABELS:
                    facts.pop(key, None)
            first = first._replace(facts=facts)
        return first, blocked

    @cached_property
    def _calendar(self):
        by_start, quarters, years = defaultdict(list), {}, {}
        for p in self.periods.values():
            by_start[p.start].append(p)
            if _quarter_span(p.start, p.end):
                quarters[p.end] = None if p.end in quarters else p
            elif is_annual(p):
                years[_next(p.end)] = p
        current = {}
        for r in self.reports:
            current[r.filing.end] = self.periods[r.filing[1:3]]
            if r.quarter:
                quarters[r.filing.end] = self.periods[r.quarter[1:3]]
        for end, (start, _) in interim_windows(self.reports).items():
            candidates = [
                p
                for p in (*by_start[start.isoformat()], *quarters.values())
                if p
                and abs((date.fromisoformat(p.end) - end).days) <= 7
                and p.facts.keys() & _FLOWS
            ]
            if len({p.end for p in candidates}) == 1:
                current[candidates[0].end] = candidates[0]
        return by_start, quarters, years, [current[k] for k in sorted(current)]

    def _earlier_quarter(self, current, previous, quarter, blocked):
        missing = _missing_quarter_fields(
            blocked, quarter.facts, calculated=quarter.calculated
        )
        if "revenue" in quarter.facts and _discontinued(quarter.facts):
            missing -= cost_fields(missing) | {"cost_of_revenue"}
            if "income_tax" in quarter.facts:
                missing.discard("pretax_income")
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

    def _fill_totals(self, period, *inputs):
        facts = period.facts
        missing = {}
        if "parent_net_income" not in facts and "consolidated_net_income" not in facts:
            missing["parent_net_income"] = _OWNERSHIP
        if _DA_TOTALS.isdisjoint(facts):
            missing["depreciation_and_amortization"] = _DA_TOTALS
        if not missing:
            return period
        added = set()
        for key, sources in missing.items():
            if any(
                not sources.isdisjoint(self.revised.get(p[1:3], ())) for p in inputs
            ):
                continue
            if key == "parent_net_income":
                values = [parent_income(p.facts) for p in inputs]
            else:
                values = [
                    _da(p.facts) if not sources.isdisjoint(p.facts) else None
                    for p in inputs
                ]
            if None in values:
                continue
            value = sum(values[1:]) - values[0]
            if key == "depreciation_and_amortization" and value < 0:
                continue
            facts[key] = value
            added.add(key)
        return (
            period._replace(calculated=period.calculated | added) if added else period
        )

    def _fill_quarter(self, current, quarter, quarters, blocked):
        count = 3 if is_annual(current) else 2
        if len(quarters) < count or quarters[-count].start != current.start:
            return quarter
        prior = quarters[-count:]
        facts = quarter.facts if quarter else {}
        missing = (
            _missing_quarter_fields(
                current.facts, facts, calculated=quarter.calculated if quarter else ()
            )
            - blocked.keys()
        )
        for p in prior:
            missing.intersection_update(p.facts)
        if not missing:
            return quarter
        start = _next(prior[-1].end)
        if (
            (quarter and start != quarter.start)
            or not _quarter_span(start, current.end)
            or any(_next(a.end) != b.start for a, b in pairwise(prior))
        ):
            return quarter
        compatible, _ = self._compatible(current, *prior)
        missing.intersection_update(compatible.facts)
        if not missing:
            return quarter
        if not quarter:
            quarter = Period(current.cik, start, current.end, _closing(current))
        for key in missing:
            quarter.facts[key] = current.facts[key] - sum(p.facts[key] for p in prior)
        return quarter._replace(calculated=quarter.calculated | missing)

    @cached_property
    def _quarters(self) -> tuple[Period, ...]:
        by_start, quarters, _, periods = self._calendar
        result = []
        for current in periods:
            if _quarter_span(current.start, current.end):
                result.append(current)
                continue
            blocked = {}
            for previous in by_start[current.start]:
                start = _next(previous.end)
                if not _quarter_span(start, current.end):
                    continue
                reported = self.periods.get((start, current.end))
                if (
                    reported
                    and _discontinued(reported.facts)
                    and (change := self.revised.get(reported[1:3], {}).get("revenue"))
                    and self.confirmed.get(current[1:3], {}).get("revenue", current.end)
                    < change[1]
                ):
                    previous, blocked = self._compatible(previous, current, reported)
                else:
                    previous, blocked = self._compatible(previous, current)
                break
            else:
                previous = None
                reported = quarters.get(current.end)
            quarter = None
            if previous or reported:
                quarter = standalone_quarter(current, previous, reported)
                if blocked:
                    quarter = self._earlier_quarter(current, previous, quarter, blocked)
            quarter = self._fill_quarter(current, quarter, result, blocked)
            if not quarter and current.end not in quarters:
                quarter = _closing_period(current, self.annual, 1)
            if quarter:
                if previous:
                    quarter = self._fill_totals(quarter, previous, current)
                result.append(quarter)
        return tuple(result)

    @cached_property
    def quarterly(self) -> tuple[Period, ...]:
        if not self._earlier:
            return self._quarters
        result = list(self._quarters)
        earlier = {}
        for i, quarter in enumerate(result):
            if (index := self._earlier.get(quarter.end)) is None:
                continue
            now = _income_amounts(quarter.facts, allow_pretax=True)
            missing = {
                k
                for k in ("gross_profit", "operating_income", "ebit", "ebitda")
                if now[k] is None
            }
            if not missing:
                continue
            if index not in earlier:
                previous = History(self.reports[:index])
                earlier[index] = {q[1:3]: q for q in previous._quarters}
            old = earlier[index].get(quarter[1:3])
            if not old:
                continue
            then = _income_amounts(old.facts, allow_pretax=True)
            added = {k: then[k] for k in missing if then[k] is not None}
            if added:
                _pair_margins(quarter, then, added)
                reported = old.facts.keys() - old.calculated
                result[i] = quarter._replace(
                    facts=quarter.facts | added,
                    calculated=quarter.calculated | (added.keys() - reported),
                )
        return tuple(result)

    def _trailing(self, ends=None, revisions=None):
        by_start, reported, years, periods = self._calendar
        quarters = self._quarters
        split_year = years.get(self.annual[0].start) if self.annual else None
        if split_year and not _discontinued(split_year.facts):
            split_year = None
        if quarters and (year := years.get(quarters[0].start)):
            earlier = {
                q.end: q
                for q in reported.values()
                if q and year.start < q.start <= year.end
            }
            end = earlier.get(year.end)
            for p in by_start[year.start]:
                first = _next(p.end)
                if end and first != end.start:
                    continue
                if _quarter_span(first, year.end) and _discontinued(
                    year.facts
                ) == _discontinued(p.facts):
                    prior, _ = self._compatible(p, year)
                    earlier[year.end] = standalone_quarter(year, prior, end)
                    break
            quarters = (*(earlier[k] for k in sorted(earlier)), *quarters)
        stops = {q.end: i for i, q in enumerate(quarters, 1) if i >= 4}
        amounts = {}
        for current in periods:
            if ends is not None and current.end not in ends:
                continue
            quarter = reported.get(current.end)
            if is_annual(current):
                yield _with_quarter_shares(current, quarter), False
                continue
            baseline = None
            comparison = None
            conflict = False
            if year := years.get(current.start):
                for prior in by_start[year.start]:
                    if 364 <= _days(prior.end, current.end) - 1 <= 371:
                        compatible, conflict = self._compatible(prior, year, current)
                        if (
                            revisions
                            and year is split_year
                            and not _discontinued(prior.facts)
                            and not _discontinued(current.facts)
                        ):
                            changed = (
                                revisions.get(current[1:3], {}).keys()
                                - revisions.get(year[1:3], {}).keys()
                            )
                            compatible = compatible._replace(
                                facts=compatible.facts.copy()
                            )
                            for key in _continuing(changed).intersection(
                                compatible.facts
                            ):
                                del compatible.facts[key]
                        baseline = trailing_year(compatible, year, current)
                        comparison = compatible, year, current
                        break
            if stop := stops.get(current.end):
                four = quarters[stop - 4 : stop]
                if _consecutive(four) and (
                    not baseline or baseline.start == four[0].start
                ):
                    first, blocked = self._compatible(*four)
                    if (
                        blocked
                        and year
                        and _discontinued(year.facts)
                        and all(_discontinued(q.facts) for q in four)
                    ):
                        for k in _continuing(blocked):
                            if revisions and blocked[k][0] > current.start:
                                continue
                            basis = self.revised.get(year[1:3], {}).get(k, current[1:3])
                            if not all(
                                self.confirmed.get(q[1:3], {}).get(k, "") >= basis[0]
                                or k in q.calculated
                                and k not in self.revised.get(q[1:3], {})
                                for q in four
                            ):
                                continue
                            first.facts[k] = four[0].facts[k]
                            del blocked[k]
                    conflict = conflict or blocked
                    summed = _trailing_amounts(
                        (first, *four[1:]), first.start, baseline
                    )
                    facts = summed.facts
                    compatible = _income_amounts(first.facts) if blocked else None
                    for key, amount in _income_amounts(facts).items():
                        if amount is not None or key in facts or key in blocked:
                            continue
                        for q in four:
                            if q.end not in amounts:
                                amounts[q.end] = _income_amounts(q.facts)
                        values = [amounts[q.end][key] for q in four]
                        if None not in values and (
                            not compatible or compatible[key] == values[0]
                        ):
                            facts[key] = sum(values)
                    baseline = summed._replace(calculated=frozenset(_fields(facts)))
            if comparison:
                baseline = self._fill_totals(baseline, *comparison)
            if not baseline:
                baseline = _closing_period(current, self.annual, 4)
            if baseline and baseline.facts:
                yield _with_quarter_shares(baseline, quarter), conflict

    @cached_property
    def trailing(self) -> tuple[Period, ...]:
        result = []
        missing = {}
        for period, conflict in self._trailing():
            if conflict:
                amounts = _income_amounts(period.facts)
                if gaps := {k for k, v in amounts.items() if v is None}:
                    missing[period.end] = len(result), gaps, amounts
            result.append(period)
        for index, changed in reversed(self._recasts.items()):
            if not missing or self.reports[index].filing.end <= min(missing):
                break
            relevant = {
                end
                for end, (i, _, _) in missing.items()
                if any(day <= end and _next(day) >= result[i].start for day in changed)
            }
            if not relevant:
                continue
            previous = History(self.reports[:index])
            for period, _ in previous._trailing(relevant, self.revised):
                i, gaps, amounts = missing[period.end]
                latest = result[i]
                if period.start != latest.start:
                    continue
                values = _income_amounts(period.facts)
                added = {k: values[k] for k in gaps if values[k] is not None}
                gaps.difference_update(added)
                if (
                    "ebit" in gaps
                    and "ebit" not in latest.facts
                    and pretax_income(latest.facts) is None
                    and (fallback := pretax_income(period.facts)) is not None
                ):
                    added["ebit"] = added["operating_income"] = fallback
                    if (
                        "ebitda" in gaps
                        and (da := values["depreciation_and_amortization"]) is not None
                    ):
                        added["ebitda"] = fallback + da
                if not added:
                    continue
                _pair_margins(latest, values, added)
                current = _income_amounts(latest.facts | added)
                for key, value in amounts.items():
                    if value is not None and value != current[key]:
                        added[key] = value
                latest.facts.update(added)
                result[i] = latest._replace(calculated=latest.calculated.union(added))
                if not gaps:
                    del missing[period.end]
        return tuple(result)
