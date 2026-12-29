from datetime import date
from functools import cached_property

from .history import History, _calculate_returns, compound_growth, returns
from .metrics import free_cash_flow, margin, revenue
from .models import is_annual
from .reader import read_report
from .sec import Filings


def _ordered(reports):
    by_date = {}
    for report in reports:
        end = report.filing.end
        if by_date.setdefault(end, report) != report:
            raise ValueError(f"Conflicting filings for {end}")
    return tuple(by_date[end] for end in sorted(by_date))


def _snapshot(periods):
    return tuple(p._replace(facts=p.facts.copy()) for p in periods)


class Company:
    def __init__(self, source, *, years=1, cache_dir=None):
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        self._years = years
        self._merged = None
        self._sec = None
        if isinstance(source, str):
            self._sec = Filings(source, cache_dir)
        else:
            if isinstance(source, bytes):
                source = [source]
            self._local = _ordered(
                read_report(*item) if isinstance(item, tuple) else read_report(item)
                for item in source
            )
            if len({r.filing.cik for r in self._local}) != 1:
                raise ValueError("Supply filings for one issuer")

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

    def annual(self):
        return _snapshot(self._annual_history.annual)

    def quarterly(self):
        return _snapshot(self._history.quarterly)

    def trailing(self):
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
            return free_cash_flow(self._latest.filing.facts)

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

    @cached_property
    def _returns(self):
        report = self._latest
        prior = (
            report.comparatives
            if self._sec or len(self._local) == 1
            else self._history.periods.values()
        )
        return _calculate_returns(
            report.filing, report.opening, filter(is_annual, prior)
        )

    @cached_property
    def _prior_returns(self):
        report = self._latest
        history = (
            self._annual_history if self._years == 2 else History(self._annuals(2))
        )
        return returns(
            report.filing,
            report.opening,
            history=filter(is_annual, history.periods.values()),
        )

    def _return(self, metric):
        if not self._latest:
            return None
        values, missing = self._returns
        if self._sec and metric in missing:
            values = self._prior_returns
        return values.get(metric)

    def roa(self):
        return self._return("return_on_assets")

    def roe(self):
        return self._return("return_on_equity")

    def roic(self):
        return self._return("return_on_invested_capital")
