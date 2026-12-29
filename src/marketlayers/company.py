from datetime import date
from functools import cached_property

from .history import History, _capital, compound_growth, returns
from .metrics import (
    free_cash_flow,
    margin,
    operating_income,
    parent_equity,
    parent_income,
    revenue,
)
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


class Company:
    def __init__(self, source, *, years=1, cache_dir=None):
        if type(years) is not int or years < 1:
            raise ValueError("years must be a positive integer")
        self._years = years
        self._return_report_count = 0
        self._merged = None
        self._sec = None
        if isinstance(source, str):
            self._sec = Filings(source, cache_dir)
            self._opening_checks = {
                "return_on_assets",
                "return_on_equity",
                "return_on_invested_capital",
            }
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
    def _annual(self):
        if not self._sec:
            return self._history.annual
        reports = self._annuals(self._years)
        if self._merged is None:
            self._merged = History(reports)
        elif any(
            r not in reports
            and (r.splits or any(map(is_annual, (r.filing, *r.comparatives))))
            for r in self._merged.reports
        ):
            return History(reports).annual
        return self._merged.annual

    def annual(self):
        return self._annual

    def quarterly(self):
        return self._history.quarterly

    def trailing(self):
        return self._history.trailing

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

    def _return(self, metric):
        if not (report := self._latest):
            return None
        if self._sec and metric in self._opening_checks:
            facts = report.filing.facts
            opening = report.opening.facts if report.opening else {}
            if metric == "return_on_invested_capital":
                missing = (
                    operating_income(facts) is not None
                    and _capital(opening) is None
                    and _capital(facts) is not None
                )
            elif {"consolidated_net_income", "parent_net_income"}.isdisjoint(facts):
                return None
            elif metric == "return_on_assets":
                missing = "total_assets" in facts and "total_assets" not in opening
            else:
                parent = (
                    parent_income(facts) is not None
                    and parent_equity(facts) is not None
                )
                group = "consolidated_equity" in facts and (
                    "consolidated_net_income" in facts
                    or "noncontrolling_income" in facts
                )
                missing = (parent or group) and not (
                    (parent and parent_equity(opening) is not None)
                    or (group and "consolidated_equity" in opening)
                )
            if missing:
                self._annuals(2)
                self._opening_checks.clear()
            else:
                self._opening_checks.discard(metric)
        reports = self._sec.loaded.values() if self._sec else self._local
        count = len(reports)
        if self._return_report_count != count:
            if count == 1:
                prior = report.comparatives
            elif self._merged and len(self._merged.reports) == count:
                prior = self._merged.periods.values()
            else:
                history = History(_ordered(reports)) if self._sec else self._history
                prior = history.periods.values()
            self._returns = returns(
                report.filing, report.opening, history=filter(is_annual, prior)
            )
            self._return_report_count = count
        return self._returns.get(metric)

    def roa(self):
        return self._return("return_on_assets")

    def roe(self):
        return self._return("return_on_equity")

    def roic(self):
        return self._return("return_on_invested_capital")
