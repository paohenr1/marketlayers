from collections.abc import Mapping
from decimal import Decimal

EARNINGS_FIELDS = {
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": "pretax_income",
    "IncomeTaxExpenseBenefit": "income_tax",
    "NetIncomeLossAttributableToNoncontrollingInterest": "noncontrolling_income",
    "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest": "continuing_income",
    "ProfitLoss": "consolidated_net_income",
    "InterestIncomeExpenseNonoperatingNet": "interest_income_expense_net",
    "InterestIncomeExpenseNet": "interest_income_expense_net",
    "InterestExpenseNonoperating": "interest_expense",
    "InterestExpense": "interest_expense",
    "InterestExpenseOperating": "operating_interest_expense",
    "InvestmentIncomeInterest": "interest_income",
    "InvestmentIncomeNet": "investment_income",
    "Depreciation": "depreciation",
    "FinanceLeaseRightOfUseAssetAmortization": "finance_lease_depreciation",
    "AmortizationOfIntangibleAssets": "intangible_amortization",
    "DepreciationAndAmortization": "da",
    "DepreciationAmortizationAndAccretionNet": "da",
    "CostDepreciationAmortizationAndDepletion": "da",
    "DepreciationDepletionAndAmortization": "da",
}


OPERATING_COSTS = {
    "SellingGeneralAndAdministrativeExpense": "selling_general_administrative",
    "ResearchAndDevelopmentExpense": "research_development",
    "RestructuringCharges": "restructuring",
    "AmortizationOfDeferredCharges": "deferred_charge_amortization",
    "LossesAndImpairmentsOfAssets": "asset_losses",
    "AcquiredIPRD": "acquired_research",
    "AmortizationOfAcquiredIntangibleAssets": "acquired_intangible_amortization",
}
OTHER_ITEMS = {
    "OtherNonoperatingIncomeExpense": "other_nonoperating_income",
    "IncomeLossFromEquityMethodInvestments": "equity_method_income",
    "InterestRevenueExpenseNet": "net_interest_revenue",
}


def _operating_income(facts):
    gross = facts.get("gross_profit")
    if gross is None and "revenue" in facts and "cost_of_revenue" in facts:
        gross = facts["revenue"] - facts["cost_of_revenue"]
    pretax = facts.get("pretax_income", facts.get("pretax_before_affiliates"))
    if gross is None or pretax is None:
        return None
    income = (
        Decimal(gross)
        + facts.get("operating_credits", 0)
        - sum(facts.get(k, 0) for k in OPERATING_COSTS.values())
    )
    other = sum(facts.get(k, 0) for k in OTHER_ITEMS.values())
    total = facts.get("total_expenses")
    if total is not None and facts.get("revenue") != pretax + total:
        return None
    bundled = total is not None and "other_nonoperating_income" in facts
    if not bundled and "net_interest_revenue" not in facts:
        other += facts.get(
            "interest_income_expense_net", -facts.get("interest_expense", 0)
        )
    checks = [income + other, pretax]
    if "net_expenses" in facts:
        total = facts["net_expenses"]
        checks.append(gross - total)
    difference = max(checks) - min(checks)
    if difference:
        if total is None or "other_nonoperating_income" not in facts:
            return None
        scale = Decimal(total).as_tuple().exponent
        if (
            scale <= 0
            or difference > Decimal(1).scaleb(scale)
            or any(
                Decimal(v).as_tuple().exponent != scale
                for v in (pretax, facts["other_nonoperating_income"])
            )
        ):
            return None
    return Decimal(pretax) - other if bundled else income


def pretax_income(facts):
    if "pretax_income" in facts:
        return facts["pretax_income"]
    income = facts.get("continuing_income", facts.get("consolidated_net_income"))
    if income is not None and "income_tax" in facts:
        return income + facts["income_tax"]
    return None


class Metrics(dict[str, Decimal]):
    """Calculated values with reasons for estimates keyed by metric name."""

    def __init__(self):
        super().__init__()
        self.estimates: dict[str, str] = {}


def income_metrics(facts: Mapping[str, int | Decimal]) -> Metrics:
    result = Metrics()
    if (
        "parent_net_income" not in facts
        and {"consolidated_net_income", "noncontrolling_income"} <= facts.keys()
    ):
        result["parent_net_income"] = (
            Decimal(facts["consolidated_net_income"]) - facts["noncontrolling_income"]
        )
    operating = facts.get("operating_income")
    if operating is None and "selling_general_administrative" in facts:
        operating = _operating_income(facts)
        if operating is not None:
            result["operating_income"] = operating
            result.estimates["operating_income"] = "gross profit and operating items"
    return result


def earnings_metrics(facts: Mapping[str, int | Decimal]) -> Metrics:
    result = income_metrics(facts)
    estimates = result.estimates
    operating = facts.get("operating_income", result.get("operating_income"))
    da = facts.get("cash_flow_da", facts.get("income_da"))
    if da is None:
        depreciation = facts.get("depreciation")
        if depreciation is not None and "intangible_amortization" in facts:
            da = depreciation + facts["intangible_amortization"]
            if "finance_lease_depreciation" in facts:
                da += facts["finance_lease_depreciation"]
        elif "note_da" in facts:
            da = facts["note_da"]
        elif depreciation is not None:
            da = depreciation
            estimates["depreciation_and_amortization"] = "depreciation only"
    if da is not None:
        result["depreciation_and_amortization"] = Decimal(da)

    if "operating_net_interest_income" in facts:
        return result
    pretax = pretax_income(facts)
    net = facts.get("interest_income_expense_net")
    expense = facts.get("interest_expense")
    if expense is not None and "interest_income" in facts:
        difference = facts["interest_income"] - expense
        if net is not None and net != difference:
            return result
        net = difference
    if pretax is not None:
        if net is not None:
            result["ebit"] = Decimal(pretax) - net
        elif (
            expense is not None
            and not facts.get("investment_income")
            and not facts.get("investment_income_and_other")
        ):
            result["ebit"] = Decimal(pretax) + expense
            estimates["ebit"] = "gross interest expense only"

    if da is None:
        return result
    if "ebit" in result:
        base = result["ebit"]
        reason = estimates.get("ebit")
    elif operating is not None:
        base = Decimal(operating)
        da = facts.get("income_da", da)
        reason = "operating income basis"
    else:
        return result
    result["ebitda"] = base + da
    reasons = [reason, estimates.get("depreciation_and_amortization")]
    if any(reasons):
        estimates["ebitda"] = ", ".join(r for r in reasons if r)
    if facts.get("revenue"):
        result["ebitda_margin"] = result["ebitda"] / facts["revenue"]
        if "ebitda" in estimates:
            estimates["ebitda_margin"] = estimates["ebitda"]
    return result
