from datetime import date
from functools import cached_property

from .history import compound_growth, quarterly, returns, trailing
from .metrics import debt, free_cash_flow, margin, operating_income, revenue
from .models import Period, is_annual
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
    def _reports(self):
        if self._sec:
            return _ordered(self._sec.reports(self._years))
        return self._local

    def _annuals(self, years):
        if self._sec:
            return _ordered(self._sec.reports(years, annual_only=True))
        return tuple(r for r in self._local if is_annual(r.filing))

    def annual(self):
        return tuple(Period(*r.filing) for r in self._annuals(self._years))

    def quarterly(self):
        return quarterly(self._reports)

    def trailing(self):
        return trailing(self._reports)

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
        if not self._latest:
            return None
        current, opening = self._latest.filing, self._latest.opening
        facts = current.facts
        capital = metric == "return_on_invested_capital"
        if capital:
            if operating_income(facts) is None or "total_debt" not in debt(facts):
                return None
        elif not {"consolidated_net_income", "parent_net_income"} & facts.keys():
            return None
        balances = opening.facts if opening else {}
        if metric == "return_on_assets":
            if "total_assets" not in facts:
                return None
            missing = "total_assets" not in balances
        else:
            equity = {"parent_equity", "consolidated_equity"}
            if not equity & facts.keys():
                return None
            missing = not equity & balances.keys()
            if capital:
                missing |= "total_debt" not in debt(balances)
        if missing and self._sec:
            self._annuals(2)
        history = self._sec.loaded.values() if self._sec else self._local
        previous = {
            r.filing.end: r.filing
            for r in history
            if is_annual(r.filing) and r.filing.end < current.start
        }
        for prior in self._latest.comparatives:
            if is_annual(prior):
                previous[prior.end] = prior
        return returns(current, opening, history=previous.values()).get(metric)

    def roa(self):
        return self._return("return_on_assets")

    def roe(self):
        return self._return("return_on_equity")

    def roic(self):
        return self._return("return_on_invested_capital")
