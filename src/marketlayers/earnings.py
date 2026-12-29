from collections.abc import Mapping
from decimal import Decimal

EARNINGS_FIELDS = {
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": "pretax_income",
    "IncomeTaxExpenseBenefit": "income_tax",
    "NetIncomeLossAttributableToNoncontrollingInterest": "noncontrolling_income",
    "ProfitLoss": "consolidated_net_income",
    "InterestIncomeExpenseNonoperatingNet": "interest_income_expense_net",
    "InterestIncomeExpenseNet": "interest_income_expense_net",
    "InterestExpenseNonoperating": "interest_expense",
    "InterestExpense": "interest_expense",
    "InvestmentIncomeInterest": "interest_income",
    "InvestmentIncomeNet": "investment_income",
    "Depreciation": "depreciation",
    "AmortizationOfIntangibleAssets": "intangible_amortization",
    "DepreciationAndAmortization": "da",
    "DepreciationAmortizationAndAccretionNet": "da",
    "CostDepreciationAmortizationAndDepletion": "da",
    "DepreciationDepletionAndAmortization": "da",
}


class Metrics(dict[str, Decimal]):
    """Calculated values with reasons for estimates keyed by metric name."""

    def __init__(self):
        super().__init__()
        self.estimates: dict[str, str] = {}


def earnings_metrics(facts: Mapping[str, int | Decimal]) -> Metrics:
    result = Metrics()
    estimates = result.estimates
    if (
        "parent_net_income" not in facts
        and {"consolidated_net_income", "noncontrolling_income"} <= facts.keys()
    ):
        result["parent_net_income"] = (
            Decimal(facts["consolidated_net_income"]) - facts["noncontrolling_income"]
        )
    da = facts.get("cash_flow_da", facts.get("income_da"))
    if da is None:
        depreciation = facts.get("depreciation")
        if depreciation is not None and "intangible_amortization" in facts:
            da = depreciation + facts["intangible_amortization"]
        elif "note_da" in facts:
            da = facts["note_da"]
        elif depreciation is not None:
            da = depreciation
            estimates["depreciation_and_amortization"] = "depreciation only"
    if da is not None:
        result["depreciation_and_amortization"] = Decimal(da)

    pretax = facts.get("pretax_income")
    if pretax is None and "consolidated_net_income" in facts and "income_tax" in facts:
        pretax = facts["consolidated_net_income"] + facts["income_tax"]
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
        elif expense is not None and not facts.get("investment_income"):
            result["ebit"] = Decimal(pretax) + expense
            estimates["ebit"] = "gross interest expense only"

    if da is None:
        return result
    if "ebit" in result:
        base = result["ebit"]
        reason = estimates.get("ebit")
    elif "operating_income" in facts:
        base = Decimal(facts["operating_income"])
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
