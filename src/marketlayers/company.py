from datetime import date, timedelta
from functools import cached_property
from itertools import pairwise
from pathlib import Path

from .history import History, compound_growth, returns
from .metrics import cash_flows, margin, revenue
from .models import EndDatedQuarter, Period, currency_code, is_annual
from .reader import read_report
from .sec import Filings


def _local_reports(source, currency):
    if isinstance(source, (bytes, Path)):
        source = (source,)
    for item in source:
        documents = item if isinstance(item, tuple) else (item,)
        yield read_report(
            *(doc.read_bytes() if isinstance(doc, Path) else doc for doc in documents),
            currency=currency,
        )


def _ordered(reports):
    by_date = {}
    for report in reports:
        end = report.filing.end
        if by_date.setdefault(end, report) != report:
            raise ValueError(f"Conflicting filings for {end}")
    ends = sorted(by_date)
    preceding = {b: a for a, b in pairwise(ends)}

    def align(p):
        if isinstance(p, EndDatedQuarter) and (prior := preceding.get(p.end)):
            start = date.fromisoformat(prior) + timedelta(days=1)
            if abs((start - date.fromisoformat(p.start)).days) <= 7:
                return p._replace(start=start.isoformat())
        return p

    for end, report in by_date.items():
        if isinstance(report.quarter, EndDatedQuarter) or any(
            isinstance(p, EndDatedQuarter) for p in report.comparatives
        ):
            by_date[end] = report._replace(
                quarter=align(report.quarter),
                comparatives=tuple(map(align, report.comparatives)),
            )
    return tuple(by_date[end] for end in ends)


def _snapshot(periods):
    return tuple(p._replace(facts=p.facts.copy()) for p in periods)


class Company:
    def __init__(self, source, *, years=1, cache_dir=None, currency="USD"):
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        self._currency = currency_code(currency)
        self._years = years
        self._merged = None
        self._return_values = {}
        self._return_inputs = -1
        self._sec = None
        if isinstance(source, str):
            self._sec = Filings(source, cache_dir, self.currency)
        else:
            self._local = _ordered(_local_reports(source, self.currency))
            if len({r.filing.cik for r in self._local}) != 1:
                raise ValueError("Supply filings for one issuer")

    @property
    def currency(self):
        return self._currency

    @property
    def cik(self):
        return self._sec.cik if self._sec else self._local[0].filing.cik

    @cached_property
    def _history(self):
        reports = _ordered(self._sec.reports(self._years)) if self._sec else self._local
        if self._merged is None or self._merged.reports != reports:
            self._merged = History(reports)
        return self._merged

    def _annuals(self, years):
        if self._sec:
            return _ordered(self._sec.reports(years, annual_only=True))
        return tuple(r for r in self._local if is_annual(r.filing))

    @cached_property
    def _annual_history(self):
        if not self._sec:
            return self._history
        reports = self._annuals(self._years)
        if self._merged is None:
            self._merged = History(reports)
        elif any(
            r not in reports
            and (r.splits or any(map(is_annual, (r.filing, *r.comparatives))))
            for r in self._merged.reports
        ):
            return History(reports)
        return self._merged

    def annual(self) -> tuple[Period, ...]:
        return _snapshot(self._annual_history.annual)

    def quarterly(self) -> tuple[Period, ...]:
        return _snapshot(self._history.quarterly)

    def trailing(self) -> tuple[Period, ...]:
        return _snapshot(self._history.trailing)

    @cached_property
    def _latest(self):
        reports = self._annuals(1)
        return reports[-1] if reports else None

    def gross_margin(self):
        if self._latest:
            return margin(self._latest.filing.facts)

    def free_cash_flow(self):
        if self._latest:
            return cash_flows(self._latest.filing.facts)[1]

    def revenue_cagr(self, years):
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        if not self._latest:
            return None
        current = self._latest.filing
        amount = revenue(current.facts)
        if amount is None or amount <= 0:
            return None
        end = date.fromisoformat(current.end)

        def starting_amount(filings):
            for filing in filings:
                days = (end - date.fromisoformat(filing.end)).days
                if 364 * years <= days <= 371 * years and is_annual(filing):
                    return revenue(filing.facts)

        start = starting_amount(self._latest.comparatives)
        if start is None:
            reports = (
                self._sec.reports(years + 1, annual_only=True, endpoints=True)
                if self._sec
                else self._local
            )
            start = starting_amount(r.filing for r in reports)
        if start is not None:
            return compound_growth(amount, start, years)

    def _return(self, metric):
        report = self._latest
        if not report:
            return None
        inputs = len(self._sec.loaded) if self._sec else len(self._local)
        if self._return_inputs == inputs:
            return self._return_values.get(metric)
        if self._sec:
            prior = (r.filing for r in self._sec.loaded.values())
        else:
            prior = self._history.periods.values()
        years = {p.end: p for p in prior if is_annual(p)}
        years.update((p.end, p) for p in report.comparatives if is_annual(p))
        self._return_values = returns(
            report.filing, report.opening, history=years.values()
        )
        self._return_inputs = inputs
        return self._return_values.get(metric)

    def roa(self):
        return self._return("return_on_assets")

    def roe(self):
        return self._return("return_on_equity")

    def roic(self):
        return self._return("return_on_invested_capital")
