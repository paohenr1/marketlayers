from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from .debt import debt_metrics
from .earnings import Metrics, earnings_metrics
from .equity import add_equity_metrics, add_valuation
from .facts import Filing, Period


def gross_margin(revenue: int | Decimal, cost_of_revenue: int | Decimal) -> Decimal:
    """Return gross profit as a fraction of revenue using same-period, same-unit inputs."""
    if revenue == 0:
        raise ValueError("Gross margin is undefined for zero revenue")
    sales = Decimal(revenue)
    return (sales - Decimal(cost_of_revenue)) / sales


def calculate_metrics(
    facts: Mapping[str, int | Decimal] | Filing | Period,
    *,
    capex: int | Decimal | None = None,
    closing_price: int | Decimal | None = None,
) -> Metrics:
    """Use a dated filing or period for annual leverage. Prices must match closing shares."""
    annual = False
    if isinstance(facts, (Filing, Period)):
        days = (
            date.fromisoformat(facts.end) - date.fromisoformat(facts.start)
        ).days + 1
        annual = 364 <= days <= 371
        facts = facts.facts
    result = earnings_metrics(facts)
    add_equity_metrics(facts, result)
    cash = facts.get("cash_including_restricted")
    restricted = facts.get("restricted_cash")
    if (
        "cash_and_equivalents" not in facts
        and cash is not None
        and restricted is not None
        and 0 <= restricted <= cash
    ):
        facts = {**facts, "cash_and_equivalents": cash - restricted}
    else:
        restricted = None
    debt = debt_metrics(facts)
    result.update(debt)
    if "long_term_debt" in debt and "current_debt" not in debt:
        for key in debt.keys() - {"long_term_debt"}:
            result.estimates[key] = "current debt assumed zero"
    liabilities = facts.get("current_liabilities")
    if liabilities is not None:
        if "current_assets" in facts:
            assets = Decimal(facts["current_assets"])
            result["working_capital"] = assets - liabilities
            if liabilities:
                result["current_ratio"] = assets / liabilities
        if liabilities and "cash_and_equivalents" in facts:
            result["cash_ratio"] = Decimal(facts["cash_and_equivalents"]) / liabilities

    if restricted is not None:
        for key in result.keys() & {"net_debt", "cash_ratio"}:
            reasons = [
                result.estimates.get(key),
                "combined cash less reported restrictions",
            ]
            result.estimates[key] = ", ".join(filter(None, reasons))

    if annual and "total_debt" in result and result.get("ebitda", 0) > 0:
        result["debt_to_ebitda"] = result["total_debt"] / result["ebitda"]
        reasons = [
            result.estimates[k]
            for k in ("total_debt", "ebitda")
            if k in result.estimates
        ]
        if reasons:
            result.estimates["debt_to_ebitda"] = ", ".join(reasons)

    add_valuation(facts, result, closing_price)

    if capex is None:
        capex = facts.get("productive_asset_purchases", facts.get("ppe_purchases"))
    if capex is None and {"utility_plant", "nonutility_plant"} <= facts.keys():
        capex = facts["utility_plant"] + facts["nonutility_plant"]
    if (
        capex is None
        and {"property_purchases", "capital_improvements", "property_deposits"}
        <= facts.keys()
    ):
        capex = (
            facts["property_purchases"]
            + facts["capital_improvements"]
            + facts["property_deposits"]
        )
    if capex is not None and "operating_cash_flow" in facts:
        result["free_cash_flow"] = Decimal(facts["operating_cash_flow"]) - abs(capex)

    revenue = facts.get("revenue")
    if revenue:
        if "gross_profit" in facts:
            result["gross_margin"] = Decimal(facts["gross_profit"]) / revenue
        elif "cost_of_revenue" in facts:
            result["gross_margin"] = gross_margin(revenue, facts["cost_of_revenue"])
        operating = facts.get("operating_income", result.get("operating_income"))
        if operating is not None:
            result["operating_margin"] = Decimal(operating) / revenue
        parent = facts.get("parent_net_income", result.get("parent_net_income"))
        if parent is not None:
            result["net_margin"] = Decimal(parent) / revenue
        if "free_cash_flow" in result:
            result["free_cash_flow_margin"] = result["free_cash_flow"] / revenue
    return result
