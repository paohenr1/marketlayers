from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from .debt import debt_metrics
from .earnings import Metrics, income_metrics, pretax_income
from .facts import Filing, Period


def _tax(facts):
    tax = facts.get("income_tax")
    if tax is None:
        return None
    base = (
        facts["pretax_before_affiliates"]
        if "pretax_before_affiliates" in facts
        else pretax_income(facts)
    )
    if base and 0 <= tax <= base:
        return Decimal(tax) / base
    return None


def returns(
    current: Filing | Period,
    opening: Filing | Period | None = None,
    *,
    history: Iterable[Filing] = (),
) -> Metrics:
    """Calculate unannualized returns using matching opening and closing balances."""
    if opening and (
        opening.cik != current.cik
        or date.fromisoformat(opening.end) + timedelta(days=1)
        != date.fromisoformat(current.start)
    ):
        raise ValueError(
            "Expected the same issuer and the immediately preceding balance sheet"
        )
    prior = opening.facts if opening else {}
    return _return_metrics(current, prior, debt_metrics(prior), history)


def _return_metrics(current, prior, begin, history=()):
    facts = current.facts
    result = Metrics()
    derived = income_metrics(facts)
    parent = facts.get("parent_net_income", derived.get("parent_net_income"))
    group = facts.get("consolidated_net_income")
    if group is None and parent is not None and "noncontrolling_income" in facts:
        group = parent + facts["noncontrolling_income"]
    if "total_assets" in prior and "total_assets" in facts:
        assets = prior["total_assets"] + facts["total_assets"]
        income = group if group is not None else parent
        if income is not None and assets > 0:
            result["return_on_assets"] = 2 * Decimal(income) / assets
            if group is None:
                result.estimates["return_on_assets"] = "parent income basis"
    for key, earnings in (("parent_equity", parent), ("consolidated_equity", group)):
        if earnings is not None and key in prior and key in facts:
            equity = prior[key] + facts[key]
            if equity > 0:
                result["return_on_equity"] = 2 * Decimal(earnings) / equity
            break

    operating = facts.get("operating_income", derived.get("operating_income"))
    if operating is None:
        return result
    end = debt_metrics(facts)
    if "total_debt" not in end:
        return result
    tax = _tax_rate(current, history)
    if tax is None:
        return result
    rate, source = tax
    for key in ("consolidated_equity", "parent_equity"):
        if key in prior and key in facts and "total_debt" in begin:
            debt = (
                "net_debt"
                if "net_debt" in begin and "net_debt" in end
                else "total_debt"
            )
            capital = (begin[debt] + prior[key] + end[debt] + facts[key]) / 2
            basis = (
                "average capital less cash" if debt == "net_debt" else "average capital"
            )
            break
    else:
        closing = facts.get("consolidated_equity", facts.get("parent_equity"))
        if closing is None:
            return result
        capital = end["total_debt"] + closing
        basis = "closing capital"
    if capital > 0:
        result["return_on_invested_capital"] = Decimal(operating) * (1 - rate) / capital
        result.estimates["return_on_invested_capital"] = f"{source}, {basis}"
    return result


def _tax_rate(current, history):
    facts = current.facts
    rate = _tax(facts)
    source = "effective tax rate"
    if rate is None and 0 <= facts.get("statutory_tax_rate", -1) <= 1:
        rate = facts["statutory_tax_rate"]
        source = "statutory tax rate"
    if rate is None:
        rates = []
        for period in history:
            if period.cik != current.cik or period.end >= current.start:
                raise ValueError(
                    "Tax history must precede this period for the same issuer"
                )
            if (past := _tax(period.facts)) is not None:
                rates.append(past)
        if not rates:
            return None
        rate = median(rates)
        source = "historical median tax rate"
    return rate, source
