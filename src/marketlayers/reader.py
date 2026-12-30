import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import chain
from math import prod
from typing import NamedTuple

from lxml import etree

from .models import Filing, Report, quarter_span

_IX = "{http://www.xbrl.org/2013/inlineXBRL}"
_X = "{http://www.xbrl.org/2003/instance}"
_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
_GAAP = ("http://fasb.org/us-gaap/", "https://fasb.org/us-gaap/")
_DEI = ("http://xbrl.sec.gov/dei/", "https://xbrl.sec.gov/dei/")

FLOW_TAGS = {
    "revenue": "RevenuesNetOfInterestExpense RegulatedAndUnregulatedOperatingRevenue Revenues SalesRevenueNet RevenueFromContractWithCustomerExcludingAssessedTax RevenueFromContractWithCustomerIncludingAssessedTax OperatingLeaseLeaseIncome",
    "cost_of_revenue": "CostOfRevenue CostOfGoodsAndServicesSold CostOfGoodsSold",
    "gross_profit": "GrossProfit",
    "operating_income": "OperatingIncomeLoss",
    "operating_expenses": "OperatingExpenses",
    "costs_and_expenses": "CostsAndExpenses",
    "parent_net_income": "NetIncomeLoss",
    "basic_eps": "EarningsPerShareBasic",
    "diluted_eps": "EarningsPerShareDiluted",
    "basic_shares": "WeightedAverageNumberOfSharesOutstandingBasic",
    "diluted_shares": "WeightedAverageNumberOfDilutedSharesOutstanding",
    "common_income": "NetIncomeLossAvailableToCommonStockholdersBasic",
    "common_dividends_paid": "PaymentsOfDividendsCommonStock",
    "dividends_paid": "PaymentsOfDividends",
    "preferred_dividends_paid": "PaymentsOfDividendsPreferredStock",
    "preferred_income_claim": "PreferredStockDividendsAndOtherAdjustments",
    "preferred_dividends": "DividendsPreferredStock",
    "common_dividends_declared": "DividendsCommonStock",
    "common_cash_dividends_declared": "DividendsCommonStockCash",
    "dividend_per_share": "CommonStockDividendsPerShareCashPaid",
    "declared_dividend_per_share": "CommonStockDividendsPerShareDeclared",
    "pretax_income": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "equity_method_income": "IncomeLossFromEquityMethodInvestments",
    "pretax_before_affiliates": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "statutory_tax_rate": "EffectiveIncomeTaxRateReconciliationAtFederalStatutoryIncomeTaxRate IncomeTaxReconciliationIncomeTaxExpenseBenefitAtFederalStatutoryIncomeTaxRate",
    "continuing_income": "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
    "consolidated_net_income": "ProfitLoss",
    "noncontrolling_income": "NetIncomeLossAttributableToNoncontrollingInterest",
    "income_tax": "IncomeTaxExpenseBenefit",
    "interest_income_expense_net": "InterestIncomeExpenseNonoperatingNet InterestIncomeExpenseNet",
    "interest_expense": "InterestExpenseNonoperating InterestExpense InterestAndDebtExpense InterestExpenseDebt",
    "interest_income": "InvestmentIncomeInterest InterestIncomeNonoperating InvestmentIncomeNonoperating",
    "investment_income": "InvestmentIncomeNet",
    "operating_interest_expense": "InterestExpenseOperating",
    "noninterest_income": "NoninterestIncome",
    "cash_flow_da": "DepreciationAndAmortization DepreciationDepletionAndAmortization DepreciationAmortizationAndAccretionNet",
    "depreciation": "Depreciation",
    "finance_lease_depreciation": "FinanceLeaseRightOfUseAssetAmortization",
    "intangible_amortization": "AmortizationOfIntangibleAssets",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "continuing_operating_cash_flow": "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    "discontinued_operating_cash_flow": "CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations",
    "investing_cash_flow": "NetCashProvidedByUsedInInvestingActivities",
    "financing_cash_flow": "NetCashProvidedByUsedInFinancingActivities",
    "exchange_rate_effect": "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsDisposalGroupIncludingDiscontinuedOperations EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents EffectOfExchangeRateOnCashAndCashEquivalents",
    "ppe_purchases": "PaymentsToAcquirePropertyPlantAndEquipment",
    "productive_asset_purchases": "PaymentsToAcquireProductiveAssets",
    "utility_plant": "PaymentsToAcquireUtilityPlant",
    "nonutility_plant": "PaymentsToAcquireNonutilityPlant",
    "capital_improvements": "PaymentsForCapitalImprovements",
    "construction_in_progress": "PaymentsForConstructionInProcess",
    "stock_split_ratio": "StockholdersEquityNoteStockSplitConversionRatio1",
}
BALANCE_TAGS = {
    "common_shares": "CommonStockSharesOutstanding EntityCommonStockSharesOutstanding",
    "issued_shares": "CommonStockSharesIssued",
    "treasury_shares": "TreasuryStockCommonShares TreasuryStockShares",
    "preferred_equity": "PreferredStockValue",
    "noncontrolling_equity": "MinorityInterest",
    "goodwill": "Goodwill",
    "other_intangibles": "IntangibleAssetsNetExcludingGoodwill",
    "finite_intangibles": "FiniteLivedIntangibleAssetsNet",
    "indefinite_intangibles": "IndefiniteLivedIntangibleAssetsExcludingGoodwill",
    "total_assets": "Assets",
    "current_assets": "AssetsCurrent",
    "cash_and_equivalents": "CashAndCashEquivalentsAtCarryingValue",
    "cash_including_restricted": "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    "restricted_cash": "RestrictedCashAndCashEquivalents",
    "total_liabilities": "Liabilities",
    "current_liabilities": "LiabilitiesCurrent",
    "parent_equity": "StockholdersEquity",
    "consolidated_equity": "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "secured_debt": "SecuredDebt",
    "unsecured_notes": "UnsecuredDebt",
    "drawn_credit": "LineOfCredit",
    "debt_current": "DebtCurrent",
    "short_term_borrowings": "ShortTermBorrowings NotesAndLoansPayable",
    "other_short_term_borrowings": "OtherShortTermBorrowings",
    "commercial_paper": "CommercialPaper",
    "current_maturities": "LongTermDebtCurrent",
    "debt_noncurrent": "LongTermDebtNoncurrent",
    "long_term_borrowings": "LongTermDebt",
    "debt_and_leases": "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    "combined_current": "ShortTermDebtAndLongTermDebtCurrentMaturities",
    "total_debt": "DebtAndCapitalLeaseObligations",
    "current_maturities_with_leases": "LongTermDebtAndCapitalLeaseObligationsCurrent LongTermDebtAndFinanceLeaseObligationsCurrent",
    "noncurrent_debt_with_leases": "LongTermDebtAndCapitalLeaseObligations LongTermDebtAndCapitalLeaseObligationsNoncurrent LongTermDebtAndFinanceLeaseObligationsNoncurrent",
    "finance_leases": "FinanceLeaseLiability",
    "current_finance_leases": "FinanceLeaseLiabilityCurrent",
    "noncurrent_finance_leases": "FinanceLeaseLiabilityNoncurrent",
}


def _unit(name):
    if name.endswith("_shares"):
        return "shares"
    if name.endswith(("_eps", "_per_share")):
        return "USD/shares"
    if name in {"statutory_tax_rate", "stock_split_ratio"}:
        return "pure"
    return "USD"


def _measure(node):
    if node is None or node.tag != _X + "measure":
        return ""
    prefix, _, local = (node.text or "").strip().partition(":")
    namespace = node.nsmap.get(prefix)
    if namespace == "http://www.xbrl.org/2003/iso4217" and local == "USD":
        return local
    if namespace == _X[1:-1] and local in {"shares", "pure"}:
        return local
    return ""


def _resources(root):
    contexts, units = {}, {}
    seen = set()
    for node in root.iter(_X + "context", _X + "unit"):
        key = node.get("id")
        ref = node.tag, key
        if not key or ref in seen:
            kind = "unit" if node.tag == _X + "unit" else "context"
            raise ValueError(f"Missing or duplicate {kind} ID")
        seen.add(ref)
        if node.tag == _X + "unit":
            if len(node) == 1:
                units[key] = _read_unit(node[0])
        elif context := _context(node):
            contexts[key] = context
    return contexts, units


def _read_unit(unit):
    if (
        unit.tag == _X + "divide"
        and len(unit) == 2
        and all(len(part) == 1 for part in unit)
    ):
        return "/".join(
            _measure(unit.find(f"{_X}{part}/{_X}measure"))
            for part in ("unitNumerator", "unitDenominator")
        )
    return _measure(unit)


_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}


def _number(node):
    sign = node.get("sign", "")
    if sign not in {"", "-"} or node.get(_NIL, "false") not in {"false", "0"}:
        return None
    fmt = node.get("format", "").split(":")[-1].replace("-", "").lower()
    text = "".join(node.itertext()).strip()
    if fmt == "numwordsen":
        text = text.lower()
        if text in {"no", "none"}:
            return Decimal(0)
        text = _WORDS.get(text, "")
    elif fmt in {"fixedzero", "zerodash", "numdash"}:
        return Decimal(0) if re.fullmatch(r"[—–‐‑−-]+|0(?:\.0+)?", text) else None
    elif fmt not in {"", "numdotdecimal"}:
        return None
    if not re.fullmatch(r"(?:\d{1,3}(?:[,\s]\d{3})+|\d+)(?:\.\d*)?|\.\d+", text):
        return None
    scale = node.get("scale", "0")
    if not re.fullmatch(r"[+-]?\d{1,2}", scale):
        return None
    return Decimal(sign + re.sub(r"[,\s]", "", text) + "E" + scale)


_PARTS = {
    "ConsolidationItemsAxis": {"OperatingSegmentsMember": "segment_assets"},
    "StatementBusinessSegmentsAxis": {},
    "ProductOrServiceAxis": {"ProductMember": "product", "ServiceMember": "service"},
    "StatementEquityComponentsAxis": {
        "CommonStockMember": "common_shares",
        "CommonStockIncludingAdditionalPaidInCapitalMember": "common_shares",
        "TreasuryStockCommonMember": "treasury_shares",
        "TreasuryStockMember": "treasury_shares",
    },
    "SubsequentEventTypeAxis": {"SubsequentEventMember": "subsequent"},
    "BalanceSheetLocationAxis": {
        "OtherCurrentLiabilitiesMember": "other_current_leases",
        "OtherNoncurrentLiabilitiesMember": "other_noncurrent_leases",
    },
    "FiniteLivedIntangibleAssetsByMajorClassAxis": {
        "ComputerSoftwareIntangibleAssetMember": "software_amortization",
        "OtherIntangibleAssetsMember": "other_amortization",
    },
}


def _member(part):
    axis_prefix, _, axis = part.get("dimension", "").strip().partition(":")
    if axis not in _PARTS:
        return
    prefix, _, tag = (part.text or "").strip().partition(":")
    member = _PARTS[axis].get(tag)
    if not member:
        if axis not in {"StatementBusinessSegmentsAxis", "ProductOrServiceAxis"}:
            return
        exclusion = re.fullmatch(r"(?:AllOther|Company)(Excluding\w+)Member", tag)
        if not exclusion:
            return
    namespaces = part.nsmap
    expected = (
        ("http://fasb.org/srt/", "https://fasb.org/srt/")
        if axis in {"ConsolidationItemsAxis", "ProductOrServiceAxis"}
        else _GAAP
    )
    if not namespaces.get(axis_prefix, "").startswith(expected):
        return
    source = namespaces.get(prefix, "")
    if member:
        return member if source.startswith(_GAAP) else None
    if source:
        return exclusion[1].lower()


class _Context(NamedTuple):
    cik: str
    start: date | None
    end: date
    member: str = ""


def _context(node):
    segment = node.find(f"{_X}entity/{_X}segment")
    member = ""
    if segment is not None:
        if (
            len(segment) != 1
            or segment[0].tag != "{http://xbrl.org/2006/xbrldi}explicitMember"
        ):
            return None
        member = _member(segment[0])
        if not member:
            return None
    cik = node.findtext(f"{_X}entity/{_X}identifier", "").strip()
    if not re.fullmatch(r"[0-9]{1,10}", cik):
        return None
    period = node.find(_X + "period")
    if period is None or node.find(_X + "scenario") is not None:
        return None
    start = period.findtext(_X + "startDate")
    end = period.findtext(_X + "endDate" if start else _X + "instant")
    if end:
        return _Context(
            cik.zfill(10),
            date.fromisoformat(start) if start else None,
            date.fromisoformat(end),
            member,
        )


def _cover_date(node):
    text = "".join(node.itertext())
    if node.get("continuedAt"):
        parts = {p.get("id"): p for p in node.getroottree().iter(_IX + "continuation")}
        while ref := node.get("continuedAt"):
            node = parts.pop(ref, None)
            if node is None:
                raise ValueError("Invalid filing date continuation")
            text += "".join(node.itertext())
    text = " ".join(text.replace(",", " ").split())
    for fmt in (
        "%Y-%m-%d",
        "%B %d %Y",
        "%b %d %Y",
        "%d %B %Y",
        "%d %b %Y",
        "%m/%d/%Y",
        "%m-%d-%Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("Unrecognized filing end date")


def _cover(documents, contexts):
    covers = set()
    issuers = set()
    schedules = defaultdict(list)
    for root in documents:
        for node in root.iter(_IX + "nonNumeric"):
            ctx = contexts.get(node.get("contextRef"))
            if ctx is None or ctx.member:
                continue
            prefix, _, name = node.get("name", "").strip().partition(":")
            if name == "ScheduleOfQuarterlyFinancialInformationTableTextBlock":
                if node.nsmap.get(prefix, "").startswith(_GAAP):
                    schedules[root, ctx].append(node)
                continue
            if name not in {"EntityCentralIndexKey", "DocumentPeriodEndDate"}:
                continue
            if not node.nsmap.get(prefix, "").startswith(_DEI):
                continue
            if name == "EntityCentralIndexKey":
                issuers.add("".join(node.itertext()).strip().zfill(10))
            elif ctx.start:
                if ctx.end != _cover_date(node) or ctx.start > ctx.end:
                    raise ValueError("Inconsistent filing period")
                covers.add(ctx)
        if len(covers) != 1:
            raise ValueError("Missing or ambiguous filing period")
    cover = covers.pop()
    if issuers - {cover.cik}:
        raise ValueError("Inconsistent filing issuer")
    return cover, schedules


def _resolve(candidates):
    result = {}
    for name, values in candidates.items():
        if name == "common_stock_column":
            if "common_shares" in candidates or "treasury_shares" in candidates:
                continue
            name = "common_shares"
        rank, precision, value = min(values)
        if all(
            r != rank
            or x == value
            or (p > precision and abs(x - value) <= Decimal("0.5").scaleb(p))
            for r, p, x in values
        ):
            result[name] = value
    segment = result.pop("segment_assets", None)
    if (
        result.pop("liabilities_and_equity", None) == segment
        and segment is not None
        and "total_assets" not in candidates
    ):
        result["total_assets"] = segment
    if "noninterest_income" in result:
        if "interest_income_expense_net" in result:
            result["net_interest_income"] = result.pop("interest_income_expense_net")
        if "interest_expense" in result:
            result["operating_interest_expense"] = result.pop("interest_expense")
    return result


_BALANCE = {"Assets", "LiabilitiesAndStockholdersEquity"}
_INCOME = {"GrossProfit", "OperatingIncomeLoss", "NetIncomeLoss"}
_CASH_FLOW = {
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInInvestingActivities",
}
_ISSUANCE_COSTS = "DeferredFinanceCostsNet"
_PRINCIPAL_SCHEDULE = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"
_TAX_EQUIVALENT = "InterestIncomeExpenseNetTaxableEquivalentBasis"
_STATEMENT_ROWS = {
    "DepreciationAndAmortizationIncludingDiscontinuedOperations": (
        "cash_flow_da",
        "depreciation and amortization",
    ),
    "DepreciationAndAmortizationExcludingAmortizationOfIntangibleAssets": (
        "da_excluding_intangible_amortization",
        "depreciation and amortization",
    ),
    "DepreciationNonproduction": (
        "da_excluding_intangible_amortization",
        "depreciation and amortization of premises and equipment",
    ),
    **dict.fromkeys(
        (
            "Cash",
            "CashCashEquivalentsAndShortTermInvestments",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
            "CashAndCashEquivalentsExcludingTimeDeposits",
        ),
        ("cash_and_equivalents", r"cash and (?:cash )?equivalents"),
    ),
    "ShortTermDebtAndLongTermDebtCurrentMaturities": (
        "debt_current",
        "short term borrowings and current maturities of long term debt",
    ),
    "LongTermDebtAndFinanceLeasesCurrent": (
        "combined_current",
        "current portion of debt and finance leases",
    ),
    "LongTermDebtAndFinanceLeasesNoncurrent": (
        "noncurrent_debt_with_leases",
        "debt and finance leases net of current portion",
    ),
    "SecuritizedLongTermDebtExcludingCurrentMaturities": (
        "additional_noncurrent_debt",
        "securitized long term debt(?: see note)?",
    ),
    "SecuritizedLongTermDebtCurrentMaturities": (
        "additional_current_debt",
        "current maturities of securitized long term debt(?: see note)?",
    ),
    "LongTermNotesAndLoans": (
        "debt_noncurrent",
        "notes payable and other borrowings non current",
    ),
    "ConvertibleLongTermNotesPayable": ("debt_noncurrent", "long term debt net"),
    "DebtLongtermAndShorttermCombinedAmount": ("unclassified_borrowings", "debt"),
    "PaymentsToAcquireOtherPropertyPlantAndEquipment": (
        "ppe_purchases",
        "purchases of property and equipment",
    ),
    "PlantAndEquipmentExpendituresUtility": (
        "utility_plant",
        "plant and equipment expenditures utility",
    ),
    "PlantAndEquipmentExpendituresNonUtility": (
        "nonutility_plant",
        "plant and equipment expenditures non utility",
    ),
}
_INCOME_ROWS = {
    **dict.fromkeys(
        (
            "IncomeLossAttributableToParent",
            "IncomeLossFromContinuingOperationsIncludingNoncontrollingInterestBeforeIncomeTaxesExtraordinaryItems",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesAndAfterEquityMethodInvestmentsAndNoncontrollingInterest",
        ),
        ("pretax_income", r"income before income taxes|pre tax income"),
    ),
    "InterestExpenseAggregateExpenses": ("interest_expense", "interest expense"),
    "InterestExpenseBorrowings": ("interest_expense", "interest expense"),
    "InterestExpenseOther": (
        "interest_expense",
        r"interest expense (?:on company debt )?excluding (?:financial (?:products|services)|[a-z ]+ credit)",
    ),
    "InterestExpenseNet": (
        "interest_income_expense_net",
        r"interest (?:income expense |expense )?net",
    ),
    "InterestRevenueExpenseNet": (
        "interest_income_expense_net",
        r"interest (?:(?:expense income|income expense) )?net",
    ),
    "InvestmentIncomeInterest": ("interest_income_expense_net", "interest income net"),
}
_OPERATING_COSTS = {
    "SellingGeneralAndAdministrativeExpense": "selling_general_administrative",
    "ResearchAndDevelopmentExpense": "research_and_development",
    "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost": "research_and_development",
    "ResearchAndDevelopmentAssetAcquiredOtherThanThroughBusinessCombinationWrittenOff": "acquired_research",
    "ResearchAndDevelopmentInProcess": "acquired_research",
    "ResearchAndDevelopmentInProcess1": "acquired_research",
    "AcquiredInProcessResearchAndDevelopment": "acquired_research",
    "RestructuringSettlementAndImpairmentProvisions": "restructuring_and_impairment",
    "RestructuringCharges": "restructuring_and_impairment",
    "RestructuringChargesAndAcquisitionRelatedCosts": "restructuring_and_impairment",
    "AmortizationOfDeferredCharges": "operating_amortization",
    "AmortizationOfIntangibleAssetsNotAssociatedWithSingleFunction": "operating_amortization",
}
_NONOPERATING = {"NonoperatingIncomeExpense", "OtherNonoperatingIncomeExpense"}
_EXTENSIONS = (
    _STATEMENT_ROWS.keys()
    | _INCOME_ROWS.keys()
    | _OPERATING_COSTS.keys()
    | {_TAX_EQUIVALENT}
)
_OPERATING_PARTS = {
    FLOW_TAGS["continuing_operating_cash_flow"],
    FLOW_TAGS["discontinued_operating_cash_flow"],
}
_CASH_CHANGE = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect"
_CASH_COMPONENTS = {
    "investing_cash_flow",
    "financing_cash_flow",
    "exchange_rate_effect",
    _CASH_CHANGE,
}
_TAGS = dict.fromkeys(
    _BALANCE
    | _EXTENSIONS
    | _NONOPERATING
    | {_PRINCIPAL_SCHEDULE, _ISSUANCE_COSTS, _CASH_CHANGE},
    (None, 0, "USD"),
) | {
    tag: (name, rank, _unit(name))
    for name, tags in (FLOW_TAGS | BALANCE_TAGS).items()
    for rank, tag in enumerate(tags.split())
}
_TAGS.update(dict.fromkeys(("SharesIssued", "SharesOutstanding"), (None, 0, "shares")))
_LEASES = {
    "current_finance_leases": "other_current_leases",
    "noncurrent_finance_leases": "other_noncurrent_leases",
}
_IN_DEBT = {
    "current_maturities": ("current_maturities_with_leases", "current_finance_leases"),
    "short_term_borrowings": ("combined_current", "current_finance_leases"),
    "debt_current": ("combined_current", "current_finance_leases"),
    "debt_noncurrent": ("noncurrent_debt_with_leases", "noncurrent_finance_leases"),
}


def _labels(row):
    for cell in row:
        if next(cell.iter(_IX + "nonFraction"), None) is None:
            words = re.findall("[a-z]+", "".join(cell.itertext()).lower())
            if words:
                yield " ".join(words)


_CREDIT_LINES = {"SecuredDebt", "UnsecuredDebt", "LineOfCredit"}
_LIABILITIES = {"LiabilitiesCurrent", "LiabilitiesAndStockholdersEquity"}
_NONCURRENT = {
    "long_term_borrowings": "debt_noncurrent",
    "debt_and_leases": "noncurrent_debt_with_leases",
}
_DEBT_BALANCES = {
    "current_maturities",
    "debt_noncurrent",
    "noncurrent_debt_with_leases",
}
_DEBT_FIELDS = (
    _NONCURRENT.keys()
    | _IN_DEBT.keys()
    | {"current_maturities_with_leases", "total_debt", "other_short_term_borrowings"}
)
_NOTE_DEBT = {"total_debt", "long_term_borrowings", "debt_noncurrent"}
_SHORT_DEBT = {
    "short term debt",
    "short term debt obligations",
    "current portion of long term debt net",
}
_MATURITIES = {"debt_current", "current_maturities", "current_maturities_with_leases"}
_DUE_LABELS = {
    "short term debt and current maturities of long term debt",
    "debt maturing within one year",
    "debt due within one year",
}
_LEASE_DEBT_LABELS = {
    "current_finance_leases": _SHORT_DEBT
    | _DUE_LABELS
    | {
        "current maturities of long term debt",
        "current portion of long term debt",
        "short term borrowings and current maturities of long term debt",
    },
    "noncurrent_finance_leases": {
        "long term debt",
        "long term debt net",
        "long term debt less current maturities",
    },
}


def _debt_field(name, label, value, table):
    if name == "other_short_term_borrowings":
        if not _BALANCE <= table.keys():
            return None
        return name if "CommercialPaper" in table else "short_term_borrowings"

    due = table.get("LongTermDebtCurrent")
    portion = table.get("LongTermDebtAndCapitalLeaseObligationsCurrent", due)
    long = table.get("LongTermDebtAndCapitalLeaseObligations")
    if _LIABILITIES <= table.keys():
        label = label.removesuffix(" note")
        if label == "long term debt":
            return _NONCURRENT.get(name, name)
        if name == "short_term_borrowings" and portion is None and label in _SHORT_DEBT:
            return "debt_current"
        if long is not None and name in _MATURITIES and label in _DUE_LABELS:
            return "combined_current"
        return name

    short = table.get("ShortTermBorrowings", table.get("CommercialPaper"))
    later = table.get("LongTermDebtNoncurrent")
    if name == "total_debt":
        if _PRINCIPAL_SCHEDULE in table and "debt" not in label:
            return None
        if long is None and "LongTermDebtAndCapitalLeaseObligationsCurrent" in table:
            long = later
        if long is not None and short is None and "DebtCurrent" not in table:
            if portion is None or long + portion != value:
                return None
            return "debt_and_leases"
        if label.startswith("total long term debt") and "short term" not in label:
            return "debt_and_leases"
        return name

    total = table.get("DebtAndCapitalLeaseObligations")
    if name == "current_maturities":
        if None not in (short, long) and total == short + value + long:
            return "current_maturities_with_leases"
        return name
    term = table.get("LongTermDebt")
    combined = table.get(BALANCE_TAGS["debt_and_leases"])
    if name == "debt_current" and long is not None:
        leases = table.get("FinanceLeaseLiability")
        balance = value + long
        if balance in (total, combined) or (
            leases is not None and balance - leases == term
        ):
            return "combined_current"
    if name == "long_term_borrowings":
        if _PRINCIPAL_SCHEDULE in table and "carrying" not in label:
            return None
        if label == "total debt net" or (label == "total debt" and later is None):
            return "total_borrowings"
    if due is not None:
        if name == "debt_noncurrent" and label == "total debt":
            return "total_borrowings" if value - due in (term, combined) else None
        if name in _NONCURRENT and value + due == later:
            return "debt_noncurrent"
    return name


def _quarter_dates(notes, contexts, cover):
    if (cover.end - cover.start).days < 363:
        return {}
    for note in notes:
        text = " ".join(" ".join(note.itertext()).lower().split())
        if "first quarter second quarter third quarter fourth quarter" not in text:
            continue
        rows = defaultdict(list)
        for node in note.iter(_IX + "nonFraction"):
            ctx = contexts.get(node.get("contextRef"))
            if ctx and ctx.start and ctx.start >= cover.start and ctx.end <= cover.end:
                rows[node.get("name")].append((node, ctx))
        dates = {tuple(c for _, c in row) for row in rows.values()}
        if len(dates) != 1 or len(group := dates.pop()) != 4:
            continue
        a, b, c, d = group
        start = c.end + timedelta(days=1)
        if (
            all(
                q.cik == cover.cik and not q.member and quarter_span(q.start, q.end)
                for q in group
            )
            and a.start == cover.start
            and d.end == cover.end
            and a.end + timedelta(days=1) == b.start
            and b.end + timedelta(days=1) == c.start
            and d.start > start
            and quarter_span(start, d.end)
        ):
            return {row[-1][0]: d._replace(start=start) for row in rows.values()}
    return {}


def _only_rent(node):
    row = next(node.iterancestors("{*}tr"), ())
    if next(_labels(row), "") != "rental income":
        return False

    def neighbor(before):
        for other in row.itersiblings(preceding=before):
            if text := "".join(other.itertext()).strip():
                return text.lower()

    return neighbor(True) == "revenues" and neighbor(False) == "expenses"


def _operating_total(label, value, rows):
    if not re.fullmatch(
        r"net cash (?:provided by|used in) operating activities", label
    ):
        return False
    amounts = {}
    for tag, _, name, _, amount in rows:
        key = name or tag
        if key in _CASH_COMPONENTS and amounts.setdefault(key, amount) != amount:
            return False
    change = amounts.pop(_CASH_CHANGE, None)
    return len(amounts) == 3 and change == value + sum(amounts.values())


def _reconciles(*terms):
    if not (difference := sum(terms)):
        return True
    rounding = sum(
        Decimal("0.5").scaleb(scale)
        for value in terms
        if (scale := value.as_tuple().exponent) > 0
    )
    return abs(difference) <= rounding


def _statement_value(amounts, field):
    return next(
        (amounts[tag] for tag in FLOW_TAGS[field].split() if tag in amounts), None
    )


def _operating_breakdown(rows, amounts, components):
    pretax = amounts.get(FLOW_TAGS["pretax_income"])
    if (
        pretax is None
        or amounts.keys()
        & {"OperatingIncomeLoss", "CostsAndExpenses", "OperatingExpenses"}
        or any(amounts[tag] != v for tag, _, _, _, v in rows)
    ):
        return
    costs = {name: _number(node) for name, node in components}
    if (
        len(costs) != len(components)
        or None in costs.values()
        or "selling_general_administrative" not in costs
    ):
        return
    if (net := costs.pop("nonoperating", None)) is None:
        return
    interest = [
        -value if name == "interest_expense" else value
        for _, _, name, _, value in rows
        if name
        in {"interest_income", "interest_expense", "interest_income_expense_net"}
    ]
    if "GrossProfit" in amounts:
        gross = [amounts["GrossProfit"]]
    else:
        sales = _statement_value(amounts, "revenue")
        cost = _statement_value(amounts, "cost_of_revenue")
        if sales is None or cost is None:
            return
        gross = [sales, -cost]
    if _reconciles(*gross, *interest, net, -pretax, *(-v for v in costs.values())):
        return costs


def _matched_parts(parts, amounts, income):
    values = dict(parts)
    if len(values) != len(parts):
        return {}
    if values.keys() == {"other_current_leases", "other_noncurrent_leases"}:
        return (
            values
            if sum(values.values()) == amounts.get("FinanceLeaseLiability")
            else {}
        )
    if (
        values.keys() == {"other_amortization", "software_amortization"}
        and "Depreciation" in amounts
        and amounts.get("DepreciationDepletionAndAmortization")
        == amounts["Depreciation"] + sum(values.values())
    ):
        return values
    if income and values.keys() == {
        "product_revenue",
        "service_revenue",
        "product_cost",
        "service_cost",
    }:
        if (
            "GrossProfit" in amounts
            or _statement_value(amounts, "cost_of_revenue") is not None
        ):
            return {}
        sales = [amounts[tag] for tag in FLOW_TAGS["revenue"].split() if tag in amounts]
        if len(sales) == 1 and _reconciles(
            sales[0], -values.pop("product_revenue"), -values.pop("service_revenue")
        ):
            return values
    return {}


def _amounts(doc, contexts, cover, units, dates, lease_locations, included_leases):
    groups = defaultdict(list)
    lease_rows = defaultdict(set)
    parts = defaultdict(list)
    expenses = defaultdict(list)
    texts = {}
    net_share_tables = set()

    def caption(node):
        row = next(node.iterancestors("{*}tr"), ())
        if row not in texts:
            texts[row] = next(_labels(row), "")
        return texts[row]

    def prose(node, *containers):
        block = next(node.iterancestors(*containers), node)
        if block not in texts:
            texts[block] = " ".join("".join(block.itertext()).lower().split())
        return texts[block]

    for node in doc.iter(_IX + "nonFraction"):
        ctx = dates.get(node) or contexts.get(node.get("contextRef"))
        if ctx is None or ctx.cik != cover.cik:
            continue
        prefix, _, tag = node.get("name", "").partition(":")
        name, rank, unit = _TAGS.get(tag, (None, 0, None))
        if not unit or units.get(node.get("unitRef")) != unit:
            continue
        share_column = ctx.member in {"common_shares", "treasury_shares"}
        if share_column and (unit != "shares" or ctx.start or ctx.end != cover.end):
            continue
        namespace = node.nsmap.get(prefix, "")
        if tag == "EntityCommonStockSharesOutstanding":
            if not namespace.startswith(_DEI) or ctx.end != cover.end:
                continue
        elif not namespace.startswith(_GAAP):
            if not namespace or tag not in _EXTENSIONS:
                continue
            name = None
        subsequent = ctx.member == "subsequent" or ctx.end > cover.end
        if subsequent and name != "stock_split_ratio":
            continue
        table = next(node.iterancestors("{*}table"), None)
        if tag in _OPERATING_COSTS or tag in _NONOPERATING:
            if table is not None and not ctx.member and ctx.start:
                expenses[ctx, table].append(
                    (_OPERATING_COSTS.get(tag, "nonoperating"), node)
                )
            continue
        value = _number(node)
        if value is None:
            continue
        if name == "stock_split_ratio":
            if (
                ctx.member not in {"", "subsequent"}
                or ctx.end < cover.start
                or value <= 0
                or (ctx.start and ctx.start.replace(day=1) != ctx.end.replace(day=1))
            ):
                continue
            if subsequent and not re.search(
                r"retro(?:actively|spectively) adjusted", prose(node, "{*}p", "{*}div")
            ):
                continue
            yield ctx, name, (0, 0, value)
            continue
        if share_column:
            if table is None:
                continue
            if tag == "SharesOutstanding":
                name = ctx.member
            if ctx.member == "common_shares" and tag in {
                "SharesIssued",
                "CommonStockSharesIssued",
            }:
                name = "issued_shares"
            elif name != ctx.member:
                continue
            if name == "treasury_shares":
                tag, value = name, abs(value)
            elif name == "common_shares":
                name = "common_stock_column"
            ctx, rank = ctx._replace(member=""), 2
        elif ctx.member.startswith("excluding"):
            if name != "interest_expense" or not caption(node).replace(
                " ", ""
            ).endswith(ctx.member):
                continue
            ctx, tag, name = ctx._replace(member=""), "InterestExpenseOther", None
        elif ctx.member:
            plain = ctx._replace(member="")
            if ctx.member == "segment_assets":
                if (
                    name == "total_assets"
                    and not ctx.start
                    and caption(node) == "total assets"
                ):
                    yield plain, ctx.member, (0, 0, value)
            elif ctx.member in {"product", "service"}:
                if ctx.start and table is not None:
                    if name == "revenue":
                        parts[plain, table].append((ctx.member + "_revenue", value))
                    elif name == "cost_of_revenue" and re.fullmatch(
                        r"cost of (?:sales|services?|products?|(?:product|service) revenues?)",
                        caption(node),
                    ):
                        parts[plain, table].append((ctx.member + "_cost", value))
            elif (
                table is not None
                and ctx.member.endswith("_amortization") == bool(ctx.start)
                and name
                == ("intangible_amortization" if ctx.start else "finance_leases")
            ):
                parts[plain, table].append((ctx.member, value))
            continue
        if tag == "LiabilitiesAndStockholdersEquity" and not ctx.start:
            yield ctx, "liabilities_and_equity", (0, 0, value)
        if table is None and name in {"commercial_paper", "total_debt"}:
            text = prose(node, "{*}p", "{*}div")
            number = re.escape("".join(node.itertext()).strip())
            if name == "total_debt":
                amount = re.compile(rf"(?<![\d.]){number}(?!\d)")
                text = next(filter(amount.search, text.split(". ")), "")
                if re.search(r"\bguarantees?\b", text) or not re.search(
                    r"\b(?:debt|borrowings)\b", text
                ):
                    continue
            elif not re.search(r"outstanding|totaled|borrowings", text) or re.search(
                rf"(?<![\d.]){number}\s*(?:million|billion)?\s*commercial paper program",
                text,
            ):
                continue
        if (
            name == "issued_shares"
            and not ctx.start
            and table is not None
            and re.search(
                r"\bissued,? net of (?:repurchased|treasury) (?:common )?(?:stock|shares)\b",
                prose(node, "{*}td"),
            )
        ):
            net_share_tables.add(table)
        if name in _LEASES:
            labels = {
                label
                for label in _labels(next(node.iterancestors("{*}tr"), ()))
                if "debt" in label or "borrowings" in label or "liabilities" in label
            }
            lease_rows[ctx, name].update(labels)
            if value:
                lease_locations[ctx, name].update(labels)
        groups[ctx, table].append((tag, node, name, rank, value))

    for (ctx, table), rows in groups.items():
        amounts = {tag: v for tag, _, _, _, v in rows} if table is not None else {}
        primary = (_CASH_FLOW if ctx.start else _BALANCE) <= amounts.keys()
        income = (
            ctx.start
            and "IncomeTaxExpenseBenefit" in amounts
            and ("NetIncomeLoss" in amounts or "ProfitLoss" in amounts)
        )
        statement_rows = _STATEMENT_ROWS if primary else _INCOME_ROWS if income else {}
        balance = not ctx.start and (primary or _LIABILITIES <= amounts.keys())
        debt_labels = _DEBT_FIELDS if balance else _NOTE_DEBT
        if (
            income
            and (items := expenses.get((ctx, table)))
            and (costs := _operating_breakdown(rows, amounts, items))
        ):
            for field, value in costs.items():
                yield ctx, field, (0, 0, value)
        if components := parts.get((ctx, table)):
            for component, value in _matched_parts(components, amounts, income).items():
                yield ctx, component, (0, 0, value)
        costs = not primary and amounts.get(_ISSUANCE_COSTS)
        for tag, node, name, rank, value in rows:
            if tag == "SharesIssued" and "treasury_shares" not in amounts:
                continue
            if name == "issued_shares" and table in net_share_tables and balance:
                name = "common_shares"
            if name == "common_stock_column" and any(
                _BALANCE <= {row[0] for row in groups.get((ctx, t), ())}
                for t in net_share_tables
            ):
                name = "common_shares"
            if costs:
                if tag == _ISSUANCE_COSTS:
                    costs = None
                elif name in {"total_debt", "debt_and_leases"}:
                    continue
            if (
                tag == "InvestmentIncomeNonoperating"
                and caption(node) != "interest income"
            ):
                continue
            if name == "equity_method_income" and not (
                income
                and FLOW_TAGS["pretax_before_affiliates"] in amounts
                and "equity" in caption(node)
            ):
                continue
            if name == "interest_income_expense_net":
                interest = caption(node)
                if interest == "interest income":
                    name, rank = "interest_income", 3
                elif "other" in interest and "debt" not in interest:
                    continue
            elif name == "interest_expense":
                interest = caption(node)
                if tag == "InterestExpenseDebt" and table is None:
                    text = prose(node, "{*}p", "{*}div")
                    if not re.match(
                        r"interest expense(?:,? primarily | was | totaled ).+ (?:is|was) included in other income\b",
                        text,
                    ):
                        continue
                elif tag in {"InterestAndDebtExpense", "InterestExpenseDebt"} and (
                    primary
                    or amounts.keys().isdisjoint({"NetIncomeLoss", "ProfitLoss"})
                    or interest
                    not in {
                        "interest expense",
                        "interest and debt expense",
                        "interest expense net of amounts capitalized",
                    }
                ):
                    continue
                if re.fullmatch(r"interest expense net(?: [a-z])?", interest):
                    name, rank, value = "interest_income_expense_net", -1, -value
            if tag == "Revenues" and _TAX_EQUIVALENT in amounts:
                continue
            if tag in _CREDIT_LINES:
                if not primary or not _CREDIT_LINES <= amounts.keys():
                    continue
                if tag == "UnsecuredDebt" and "notes" not in caption(node):
                    continue
            row = statement_rows.get(tag)
            label = caption(node) if amounts and (row or name in debt_labels) else ""
            if row and re.fullmatch(row[1], label):
                name, rank = row[0], 0
                if tag == "InterestExpenseNet":
                    value = -value
                if name == "da_excluding_intangible_amortization":
                    if ctx.start and "AmortizationOfIntangibleAssets" in amounts:
                        yield ctx, name, (0, 0, value)
                    continue
            else:
                if name in _DEBT_FIELDS:
                    name = _debt_field(name, label, value, amounts)
                if primary and name in _DEBT_BALANCES:
                    rank = -1
            if name is None or bool(ctx.start) != (name in FLOW_TAGS):
                continue
            if tag in _OPERATING_PARTS:
                if FLOW_TAGS["operating_cash_flow"] in amounts:
                    continue
                if not _OPERATING_PARTS <= amounts.keys():
                    if (
                        table is None
                        or name != "continuing_operating_cash_flow"
                        or not _operating_total(caption(node), value, rows)
                    ):
                        continue
                    name, rank = "operating_cash_flow", 1
            elif name == "revenue":
                notes = node.iterancestors(_IX + "nonNumeric", _IX + "continuation")
                in_note = next(notes, None) is not None
                if tag == "OperatingLeaseLeaseIncome" and (
                    in_note
                    or not {"CostsAndExpenses", "NetIncomeLoss"} <= amounts.keys()
                    or not _only_rent(node)
                ):
                    continue
                rank = (not _INCOME <= amounts.keys(), in_note, rank)
            elif name == "cash_flow_da":
                label = caption(node)
                if re.search(r"depletion|accretion|impairment|exclu|other", label):
                    continue
                if tag != "DepreciationAndAmortization" and not (
                    "depreciation" in label and "amortization" in label
                ):
                    continue
                if primary:
                    rank = -1
            elif name in _LEASES:
                if any(
                    "other" in label and "liabilities" in label
                    for label in lease_rows[ctx, name]
                ):
                    name = _LEASES[name]
            elif balance and name in _IN_DEBT:
                inclusive, lease = _IN_DEBT[name]
                if label in lease_rows.get((ctx, lease), ()):
                    name = inclusive
                    if label in lease_locations.get((ctx, lease), ()) and not (
                        "other" in label and "liabilities" in label
                    ):
                        included_leases.add((ctx, lease))
            decimals = node.get("decimals", "INF")
            precision = -int(decimals) if re.fullmatch(r"-?\d{1,2}", decimals) else -100
            yield ctx, name, (rank, precision, value)


_QUARTER_FIELDS = {
    "total revenues": "revenue",
    "total revenues and other income": "revenue",
    "total revenue, net of interest expense": "revenue",
    "net interest income": "net_interest_income",
    "noninterest income": "noninterest_income",
    "income before income taxes": "pretax_income",
    "income tax expense": "income_tax",
    "net income": "parent_net_income",
    "net income applicable to common shareholders": "common_income",
    "earnings": "basic_eps",
    "diluted earnings": "diluted_eps",
}


_HIDDEN = re.compile(
    r"display:none|visibility:hidden|opacity:0(?:\.0+)?(?:;|$|!)|font-size:0\b"
)


def _quarter_rows(table):
    rows = []
    for node in chain(table.iterancestors(), table.iter()):
        style = "".join(node.get("style", "").lower().split())
        if node.tag == _IX + "nonFraction" or (
            (node.get("hidden") is not None or _HIDDEN.search(style))
            and "".join(node.itertext()).strip()
        ):
            return []
    for tr in table.iter("{*}tr"):
        cells, start = [], 0
        for cell in tr:
            if "display:none" in "".join(cell.get("style", "").lower().split()):
                continue
            span = cell.get("colspan", "1")
            if not re.fullmatch("[1-9][0-9]?", span) or cell.get("rowspan", "1") != "1":
                return []
            end = start + int(span)
            text = " ".join("".join(cell.itertext()).lower().split())
            if text and text != "$":
                cells.append((text, range(start, end)))
            start = end
        if cells:
            rows.append(cells)
    return rows


def _quarter_table(table, cover, periods):
    rows = _quarter_rows(table)
    if len(rows) < 4:
        return {}
    if rows[0][-1][0].endswith("quarterly financial data"):
        rows.pop(0)
    years, (units, *cols) = rows[:2]
    order = [k for k, _ in cols]
    if not re.fullmatch(
        r"\(?(?:in )?millions(?: of dollars)?, except per[ -](?:common )?share (?:information|amounts|data)\)?",
        units[0],
    ):
        return {}
    forward = order == ["first", "second", "third", "fourth"]
    if forward:
        if (
            len(years) != 1
            or years[0][0] != "quarter"
            or rows[2][0][0].split("(")[0] != str(cover.end.year)
        ):
            return {}
    else:
        if len(years) > 2 or order not in (
            ["fourth", "third", "second", "first"] * len(years),
            ["4th q", "3rd q", "2nd q", "1st q"] * len(years),
        ):
            return {}
        for j, (title, span) in enumerate(years):
            if (
                title.removesuffix(" quarters") != str(cover.end.year - j)
                or cols[4 * j][1].start not in span
                or cols[4 * j + 3][1][-1] not in span
            ):
                return {}
    annuals = [periods.get(cover, {})]
    if len(years) == 2:
        year = cover.end.year - 1
        prior = _Context(cover.cik, date(year, 1, 1), date(year, 12, 31))
        annuals.append(periods.get(prior, {}))
    data = {}
    for i, ((label, _), *cells) in enumerate(rows):
        if not (key := _QUARTER_FIELDS.get(label)):
            continue
        if key in data or len(cells) != len(cols):
            return {}
        eps = key.endswith("_eps")
        if eps and rows[i - 1][0][0] != (
            "earnings" if key == "diluted_eps" else "per common share data"
        ):
            return {}
        pattern = r"-?\d+\.\d{2}" if eps else r"-?(?:\d+|\d{1,3}(?:,\d{3})+)"
        values = data[key] = []
        for (text, pos), (_, col) in zip(cells, cols):
            if pos.start not in col or pos[-1] not in col:
                return {}
            text = re.sub(r"^\(([^()]+)\)$", r"-\1", text)
            if not re.fullmatch(pattern, text):
                return {}
            values.append(Decimal(text.replace(",", "")).scaleb(0 if eps else 6))
        if forward:
            values.reverse()
        if not eps and any(
            sum(values[j * 4 : j * 4 + 4]) != annual.get(key)
            for j, annual in enumerate(annuals)
        ):
            return {}
    if "net_interest_income" in annuals[0]:
        for a, b, k in (
            ("net_interest_income", "noninterest_income", "revenue"),
            ("income_tax", "parent_net_income", "pretax_income"),
        ):
            if not {a, b, k} <= data.keys() or any(
                x + y != total for x, y, total in zip(data[a], data[b], data[k])
            ):
                return {}
    return data if "revenue" in data else {}


def _quarter_summary(doc, cover, contexts, periods, candidates):
    headings = doc.xpath(
        "//text()[contains(., 'Quarterly')]/parent::*"
        "[normalize-space(text())='Quarterly Results' or normalize-space(text())='Quarterly Financial Data'"
        " or normalize-space(text())='Selected Quarterly Financial Data'"
        " or normalize-space(text())='Selected Quarterly Financial Data (Unaudited)']"
        "[not(ancestor-or-self::*[local-name()='a'])]"
    )
    result = {}
    for heading in headings:
        table = next(heading.iterancestors("{*}table"), None)
        if table is None:
            matches = heading.xpath(
                "following::*[local-name()='table' and normalize-space()][1]"
            )
            if not matches:
                continue
            table = matches[0]
        data = _quarter_table(table, cover, periods)
        if not data:
            continue
        periods_in_year = {
            c for c in contexts.values() if c.cik == cover.cik and not c.member
        }
        span = cover
        for pos in range(4):
            q = _quarter(span, periods_in_year)
            if not q:
                break
            span = span._replace(end=q.start - timedelta(days=1))
            for j in range(pos, len(data["revenue"]), 4):
                if j >= 4:
                    if q.start != date(cover.end.year, 10 - 3 * pos, 1):
                        break
                    year = cover.end.year - 1
                    q = _Context(
                        q.cik, q.start.replace(year=year), q.end.replace(year=year)
                    )
                values = {k: v[j] for k, v in data.items()}
                if q in result or any(
                    periods[q].get(k) != values[k]
                    for k in candidates.get(q, {}).keys() & values.keys()
                ):
                    return {}
                result[q] = values
    return result


def _read(document, annual_report, view="all"):
    parser = etree.XMLParser(resolve_entities=False, collect_ids=False)
    root = etree.fromstring(document, parser)
    contexts, units = _resources(root)
    documents = [root]
    if annual_report is not None:
        attachment = etree.fromstring(annual_report, parser)
        title = root.findtext(".//{*}title", "").strip()
        attached_title = attachment.findtext(".//{*}title", "").strip()
        if (
            not title
            or not attached_title
            or not (
                re.fullmatch(re.escape(title) + r"_d\d+", attached_title)
                or title == attached_title + "_d2"
            )
        ):
            raise ValueError("Unmatched annual report")
        attached_contexts, attached_units = _resources(attachment)
        for key, ctx in attached_contexts.items():
            if contexts.setdefault(key, ctx) != ctx:
                raise ValueError("Conflicting annual report context")
        for key, unit in attached_units.items():
            if units.setdefault(key, unit) != unit:
                raise ValueError("Conflicting annual report unit")
        documents.append(attachment)

    cover, schedules = _cover(documents, contexts)
    if annual_report is not None:
        if (cover.end - cover.start).days < 350:
            raise ValueError("Unmatched annual report")
        if any(ctx.cik != cover.cik for ctx in attached_contexts.values()):
            raise ValueError("Conflicting annual report context")

    periods = defaultdict(lambda: defaultdict(list))
    splits = {}
    lease_locations = defaultdict(set)
    included_leases = set()
    for doc in documents:
        notes = schedules.get((doc, cover)) if view != "filed" else None
        dates = _quarter_dates(notes, contexts, cover) if notes else {}
        for ctx, name, candidate in _amounts(
            doc, contexts, cover, units, dates, lease_locations, included_leases
        ):
            if name == "stock_split_ratio":
                ratio = candidate[2]
                if splits.setdefault(ctx.end, ratio) != ratio:
                    raise ValueError("Conflicting stock split ratios")
            else:
                periods[ctx][name].append(candidate)
    for (ctx, name), labels in lease_locations.items():
        if (
            not ctx.start
            and any("other" in label and "liabilities" in label for label in labels)
            and (
                (ctx, name) in included_leases
                or any(
                    label.removeprefix("finance leases ")
                    .removeprefix("finance lease ")
                    .removesuffix(" note")
                    in _LEASE_DEBT_LABELS[name]
                    for label in labels
                )
            )
        ):
            periods[ctx]["conflicting_lease_locations"].append((0, 0, Decimal(1)))
    if splits:
        periods[cover]["stock_split_ratio"].append((0, 0, prod(splits.values())))
    resolved = {ctx: _resolve(fields) for ctx, fields in periods.items()}
    if (
        view != "filed"
        and cover.start == date(cover.end.year, 1, 1)
        and cover.end == date(cover.end.year, 12, 31)
    ):
        for doc, raw in zip(documents, (document, annual_report)):
            if b"Quarterly Financial Data" in raw or b"Quarterly Results" in raw:
                for ctx, facts in _quarter_summary(
                    doc, cover, contexts, resolved, periods
                ).items():
                    resolved[ctx] = facts | resolved.get(ctx, {})
    if view == "quarter":
        cover = _quarter(cover, resolved)
        if cover is None:
            raise ValueError("No unambiguous reported quarter")
    return cover, resolved, tuple(splits.items())


def _filing(ctx, periods):
    balance = periods.get(_Context(ctx.cik, None, ctx.end), {})
    return Filing(
        ctx.cik,
        (ctx.start or ctx.end).isoformat(),
        ctx.end.isoformat(),
        periods.get(ctx, {}) | balance,
    )


def _quarter(cover, periods):
    choices = [
        ctx
        for ctx in periods
        if ctx.start
        and ctx.end == cover.end
        and ctx.start >= cover.start
        and quarter_span(ctx.start, ctx.end)
    ]
    return choices[0] if len(choices) == 1 else None


def _prior(cover, periods):
    duration = cover.end - cover.start
    for ctx in periods:
        if (
            not ctx.start
            or ctx.end >= cover.start
            or abs((ctx.end - ctx.start - duration).days) > 7
        ):
            continue
        gap = (cover.end - ctx.end).days
        if abs(gap - round(gap / 365) * 365) <= 8:
            yield ctx


def read_report(document: bytes, annual_report: bytes | None = None) -> Report:
    cover, periods, splits = _read(document, annual_report)
    opening = _Context(cover.cik, None, cover.start - timedelta(days=1))
    quarter = _quarter(cover, periods)
    prior = sorted(_prior(cover, periods), reverse=True)
    if quarter != cover:
        prior.extend(
            ctx
            for ctx in periods
            if ctx.start and ctx.end < cover.end and quarter_span(ctx.start, ctx.end)
        )
    return Report(
        _filing(cover, periods),
        _filing(quarter, periods) if quarter and quarter != cover else None,
        _filing(opening, periods) if periods.get(opening) else None,
        tuple(_filing(ctx, periods) for ctx in prior),
        splits,
    )


def read_comparatives(
    document: bytes, *, quarter: bool = False, annual_report: bytes | None = None
) -> tuple[Filing, Filing | None]:
    cover, periods, _ = _read(
        document, annual_report, "quarter" if quarter else "filed"
    )
    prior = max(_prior(cover, periods), default=None)
    if prior and (cover.end - prior.end).days > 373:
        prior = None
    return _filing(cover, periods), _filing(prior, periods) if prior else None


def read_filing(
    document: bytes, *, quarter: bool = False, annual_report: bytes | None = None
) -> Filing:
    cover, periods, _ = _read(
        document, annual_report, "quarter" if quarter else "filed"
    )
    return _filing(cover, periods)


def read_facts(
    document: bytes,
    *,
    cik: str,
    start: str,
    end: str,
    annual_report: bytes | None = None,
) -> dict[str, Decimal]:
    ctx = _Context(cik.zfill(10), date.fromisoformat(start), date.fromisoformat(end))
    view = "all" if quarter_span(ctx.start, ctx.end) else "filed"
    cover, periods, _ = _read(document, annual_report, view)
    if ctx.cik != cover.cik or ctx.start > ctx.end:
        raise ValueError("Invalid issuer or reporting period")
    return _filing(ctx, periods).facts


class Sales(NamedTuple):
    revenue: Decimal | None
    cost_of_revenue: Decimal | None


def read_sales(
    document: bytes,
    *,
    cik: str | None = None,
    start: str | None = None,
    end: str | None = None,
    annual_report: bytes | None = None,
) -> Sales:
    if cik is None and start is None and end is None:
        facts = read_filing(document, annual_report=annual_report).facts
    elif cik and start and end:
        facts = read_facts(
            document, cik=cik, start=start, end=end, annual_report=annual_report
        )
    else:
        raise ValueError("Supply cik, start and end together")
    return Sales(facts.get("revenue"), facts.get("cost_of_revenue"))
