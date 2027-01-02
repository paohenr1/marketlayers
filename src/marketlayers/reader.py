import re
from collections import defaultdict, namedtuple
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from itertools import chain
from math import prod
from typing import NamedTuple

from lxml import etree

from .metrics import _CAPEX_PARTS
from .models import (
    LOAN_PARTS,
    EndDatedQuarter,
    Filing,
    Metrics,
    Report,
    currency_code,
    quarter_span,
    quarter_start,
    reconciles,
)

_IX = "{http://www.xbrl.org/2013/inlineXBRL}"
_X = "{http://www.xbrl.org/2003/instance}"
_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
_GAAP = ("http://fasb.org/us-gaap/", "https://fasb.org/us-gaap/")
_IFRS = ("https://xbrl.ifrs.org/taxonomy/", "http://xbrl.ifrs.org/taxonomy/")
_STANDARD = _GAAP + _IFRS
DASHES = {"-", "—", "–", "−"}
_DEI = ("http://xbrl.sec.gov/dei/", "https://xbrl.sec.gov/dei/")

FLOW_TAGS = {
    "revenue": "RevenuesNetOfInterestExpense RegulatedAndUnregulatedOperatingRevenue Revenues SalesRevenueNet RevenueFromContractWithCustomerExcludingAssessedTax RevenueFromContractWithCustomerIncludingAssessedTax OperatingLeaseLeaseIncome",
    "cost_of_revenue": "CostOfRevenue CostOfGoodsAndServicesSold CostOfGoodsSold CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    "other_cost_of_revenue": "OtherCostOfOperatingRevenue",
    "ebit": "EBIT",
    "ebitda": "EBITDA",
    "free_cash_flow": "FreeCashFlow",
    "combined_interest_expense": "CombinedInterestExpense",
    "combined_capex": "CapitalExpendituresAndInvestments",
    "net_capex": "CapitalExpendituresNetOfProceeds",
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
    "cash_flow_da": "DepreciationAndAmortization DepreciationDepletionAndAmortization DepreciationAmortizationAndAccretionNet OtherDepreciationAndAmortization DepreciationAmortizationAndOther",
    "depreciation": "Depreciation",
    "equipment_depreciation": "DepreciationPropertyPlantAndEquipment",
    "lease_depreciation": "DepreciationRightofuseAssets AdjustmentsForDepreciationOfRightOfUseAssets",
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
    "real_estate_development": "PaymentsToDevelopRealEstateAssets",
    "tenant_improvements_and_commissions": "PaymentsForLeasingCostsCommissionsAndTenantImprovements",
    "stock_split_ratio": "StockholdersEquityNoteStockSplitConversionRatio1",
}
BALANCE_TAGS = {
    "common_shares": "CommonStockSharesOutstanding EntityCommonStockSharesOutstanding NumberOfSharesOutstanding",
    "issued_shares": "CommonStockSharesIssued",
    "treasury_shares": "TreasuryStockCommonShares TreasuryStockShares",
    "preferred_equity": "PreferredStockValue",
    "general_partner_equity": "GeneralPartnersCapitalAccount",
    "preferred_partner_equity": "PreferredUnitsPreferredPartnersCapitalAccounts",
    "pooled_common_shares": "LimitedPartnersCapitalAccountUnitsOutstanding",
    "noncontrolling_equity": "MinorityInterest PartnersCapitalAttributableToNoncontrollingInterest",
    "goodwill": "Goodwill",
    "goodwill_and_intangibles": "IntangibleAssetsAndGoodwill",
    "other_intangibles": "IntangibleAssetsNetExcludingGoodwill",
    "finite_intangibles": "FiniteLivedIntangibleAssetsNet",
    "indefinite_intangibles": "IndefiniteLivedIntangibleAssetsExcludingGoodwill",
    "total_assets": "Assets LiabilitiesAndStockholdersEquity",
    "current_assets": "AssetsCurrent",
    "cash_and_equivalents": "CashAndCashEquivalentsAtCarryingValue",
    "cash": "Cash",
    "cash_equivalents": "CashEquivalents",
    "cash_including_restricted": "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    "restricted_cash": "RestrictedCashAndCashEquivalents",
    "total_liabilities": "Liabilities",
    "current_liabilities": "LiabilitiesCurrent",
    "parent_equity": "StockholdersEquity",
    "partners_capital": "PartnersCapital",
    "consolidated_equity": "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest",
    "secured_debt": "SecuredDebt",
    "unsecured_notes": "UnsecuredDebt",
    "drawn_credit": "LineOfCredit",
    "notes_payable": "NotesPayable SeniorNotes",
    "loans_payable": "LoansPayable",
    "other_borrowings": "OtherBorrowings",
    "debt_current": "DebtCurrent",
    "short_term_borrowings": "ShortTermBorrowings CommercialPaperAndBankLoans",
    "other_short_term_borrowings": "OtherShortTermBorrowings",
    "commercial_paper": "CommercialPaper",
    "current_maturities": "LongTermDebtCurrent",
    "debt_noncurrent": "LongTermDebtNoncurrent",
    "long_term_borrowings": "LongTermDebt",
    "debt_and_leases": "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    "combined_current": "ShortTermDebtAndLongTermDebtCurrentMaturities",
    "total_debt": "DebtAndCapitalLeaseObligations",
    "unclassified_borrowings": "DebtLongtermAndShorttermCombinedAmount",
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
        return "money/shares"
    if name in {"statutory_tax_rate", "stock_split_ratio"}:
        return "pure"
    return "money"


def _measure(node):
    if node is None or node.tag != _X + "measure":
        return ""
    prefix, _, local = (node.text or "").strip().partition(":")
    namespace = node.nsmap.get(prefix)
    if namespace == "http://www.xbrl.org/2003/iso4217" and re.fullmatch(
        "[A-Z]{3}", local
    ):
        return local
    if namespace == _X[1:-1] and local in {"shares", "pure"}:
        return local
    return ""


_COVER_FIELDS = {
    "DocumentType",
    "EntityCentralIndexKey",
    "DocumentPeriodEndDate",
    "DocumentFiscalPeriodFocus",
}


def _resources(root, contexts, units):
    issuers, seen, covers = set(), set(), []
    for node in root.iter(_X + "context", _X + "unit", _IX + "nonNumeric"):
        if node.tag == _IX + "nonNumeric":
            prefix, _, name = node.get("name", "").strip().partition(":")
            if name in _COVER_FIELDS and node.nsmap.get(prefix, "").startswith(_DEI):
                covers.append((name, node))
            continue
        key = node.get("id")
        is_unit = node.tag == _X + "unit"
        kind = "unit" if is_unit else "context"
        if not key or (kind, key) in seen:
            raise ValueError(f"Missing or duplicate {kind} ID")
        seen.add((kind, key))
        if is_unit and len(node) != 1:
            continue
        value = _read_unit(node[0]) if is_unit else _context(node)
        if value is None:
            continue
        if not is_unit:
            issuers.add(value.cik)
        values = units if is_unit else contexts
        if values.setdefault(key, value) != value:
            raise ValueError(f"Conflicting annual report {kind}")
    return covers, issuers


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


_NUMERALS = "zero one two three four five six seven eight nine ten"
_WORDS = {word: str(i) for i, word in enumerate(_NUMERALS.split())}


def _number(node, scale=None):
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
    elif fmt == "numcommadecimal":
        text = text.translate(str.maketrans(",.", ".,"))
    elif fmt not in {"", "numdotdecimal"}:
        return None
    if not re.fullmatch(r"(?:\d{1,3}(?:[,\s]\d{3})+|\d+)(?:\.\d*)?|\.\d+", text):
        return None
    scale = node.get("scale", "0") if scale is None else str(scale)
    if not re.fullmatch(r"[+-]?\d{1,2}", scale):
        return None
    return Decimal(sign + re.sub(r"[,\s]", "", text) + "E" + scale)


_SRT = ("http://fasb.org/srt/", "https://fasb.org/srt/")
_PROPERTY_AXES = {
    "ClassesOfPropertyPlantAndEquipmentAxis": _IFRS,
    "RealEstateAndAccumulatedDepreciationDescriptionOfPropertyAxis": _SRT,
}
_AXIS_NS = {
    "ClassesOfShareCapitalAxis": _IFRS,
    "ClassesOfIntangibleAssetsAndGoodwillAxis": _IFRS,
    "CarryingAmountAccumulatedDepreciationAmortisationAndImpairmentAndGrossCarryingAmountAxis": _IFRS,
    "ComponentsOfEquityAxis": _IFRS,
    "ContinuingAndDiscontinuedOperationsAxis": _IFRS,
    "ConsolidationItemsAxis": _SRT,
    "ProductOrServiceAxis": _SRT,
    "ConsolidatedEntitiesAxis": _SRT,
    "LegalEntityAxis": _DEI,
}
_EXPLICIT_MEMBER = "{http://xbrl.org/2006/xbrldi}explicitMember"
_PARTS = {
    "DebtInstrumentAxis": {},
    "LimitedPartnersCapitalAccountByClassAxis": {},
    "PartnerTypeOfPartnersCapitalAccountAxis": {},
    "StatementClassOfStockAxis": {"CommonStockMember": "share_class"},
    "ClassesOfShareCapitalAxis": {"OrdinarySharesMember": "common_shares"},
    "CarryingAmountAccumulatedDepreciationAmortisationAndImpairmentAndGrossCarryingAmountAxis": {
        "AccumulatedDepreciationAmortisationAndImpairmentMember": "accumulated_da",
        "AccumulatedDepreciationAndAmortisationMember": "accumulated_da",
    },
    "ClassesOfIntangibleAssetsAndGoodwillAxis": {
        "IntangibleAssetsOtherThanGoodwillMember": "intangible_amortization",
    },
    "ComponentsOfEquityAxis": {
        "IssuedCapitalMember": "common_shares",
        "SharePremiumMember": "common_shares",
    },
    "ContinuingAndDiscontinuedOperationsAxis": {
        "AggregateContinuingAndDiscontinuedOperationsMember": "",
    },
    "StatementOperatingActivitiesSegmentAxis": {
        "SegmentContinuingOperationsMember": "continuing_operating_cash_flow",
        "SegmentDiscontinuedOperationsMember": "discontinued_operating_cash_flow",
    },
    "LegalEntityAxis": {},
    "ConsolidationItemsAxis": {"OperatingSegmentsMember": "operating_segments"},
    "StatementBusinessSegmentsAxis": {},
    "PublicUtilityRegulatedOrUnregulatedStatusAxis": {
        "RegulatedOperationMember": "regulated",
        "UnregulatedOperationMember": "unregulated",
    },
    "PropertyPlantAndEquipmentByTypeAxis": {},
    "ConsolidatedEntitiesAxis": {},
    "ProductOrServiceAxis": {
        "ProductMember": "product_cost",
        "ServiceMember": "service_cost",
    },
    "RelatedPartyTransactionsByRelatedPartyAxis": {
        "RelatedPartyMember": "related_debt",
        "NonrelatedPartyMember": "unrelated_debt",
    },
    "StatementEquityComponentsAxis": {
        "NoncontrollingInterestMember": "noncontrolling_equity",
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
    if part.tag != _EXPLICIT_MEMBER:
        return
    prefix, _, axis = part.get("dimension", "").strip().partition(":")
    source, _, tag = (part.text or "").strip().partition(":")
    if (
        axis == "ClassesOfFinancialLiabilitiesAxis"
        and tag == "DebtInstrumentsMember"
        and part.nsmap.get(prefix, "").startswith(_IFRS)
    ):
        return "other_borrowings"
    if axis in _PROPERTY_AXES:
        if (
            tag.endswith("Member")
            and part.nsmap.get(prefix, "").startswith(_PROPERTY_AXES[axis])
            and part.nsmap.get(source)
        ):
            return "capex:"
        return
    if axis not in _PARTS:
        if (
            axis in {"BusinessGroupAxis", "BusinessSegmentAxis", "DivisionAxis"}
            and prefix == source
            and part.nsmap.get(prefix)
            and tag.endswith("Member")
        ):
            return f"segment:{axis}:{tag.removesuffix('Member').lower()}"
        return
    ns = part.nsmap
    uri = ns.get(source)
    expected = _AXIS_NS.get(axis, _GAAP)
    if not uri or not ns.get(prefix, "").startswith(expected):
        return
    if expected == _IFRS:
        return _PARTS[axis].get(tag) if uri.startswith(_IFRS) else None
    if axis in {
        "LimitedPartnersCapitalAccountByClassAxis",
        "PartnerTypeOfPartnersCapitalAccountAxis",
    }:
        if tag == "CommonUnitsMember":
            return "pooled_common_shares"
        if tag.endswith("PreferredUnitsMember"):
            return "preferred:" + tag
        return
    if axis == "DebtInstrumentAxis" and tag.endswith("Member"):
        return "instrument:" + tag
    if axis == "StatementClassOfStockAxis" and re.fullmatch(
        r"CommonClass[A-Z](?:AndClass[A-Z])+Member", tag
    ):
        return "basic_shares"
    if axis == "LegalEntityAxis":
        if tag.startswith("Consolidated") and tag.endswith("FundsMember"):
            return "entity:funds"
        if re.fullmatch(
            r"[Cc]onsolidated(?:[A-Z][a-z]+)?(?:Entity|Group|Company)Member", tag
        ):
            return ""
        return
    if axis in {"ConsolidatedEntitiesAxis", "PropertyPlantAndEquipmentByTypeAxis"}:
        if tag.endswith("Member"):
            kind = "entity:" if axis == "ConsolidatedEntitiesAxis" else "capex:"
            return kind + tag.removesuffix("Member").lower()
        return
    member = _PARTS[axis].get(tag)
    if not member and axis in {"StatementBusinessSegmentsAxis", "ProductOrServiceAxis"}:
        match = re.fullmatch(r"(?:AllOther|Company)(Excluding\w+)Member", tag)
        if match:
            member = match[1].lower()
        elif tag.endswith("Member"):
            member = f"segment:{axis}:{tag.removesuffix('Member').lower()}"
    if member and (
        uri.startswith(_GAAP) or member.startswith(("excluding", "segment:"))
    ):
        return member


class _Context(NamedTuple):
    cik: str
    start: date | None
    end: date
    member: str = ""

    @property
    def annual(self):
        return self.start is not None and 364 <= (self.end - self.start).days + 1 <= 371


def _context(node):
    entity = node.find(_X + "entity")
    if entity is None:
        return
    segment = entity.find(_X + "segment")
    member = ""
    if segment is not None:
        if len(segment) == 1:
            member = _member(segment[0])
            if member in {None, "operating_segments", "regulated", "unregulated"}:
                return
        elif len(segment) == 2:
            a, b = map(_member, segment)
            if a == b == "capex:":
                member = a
            elif a in {"regulated", "unregulated"} or b in {"regulated", "unregulated"}:
                if a not in {"regulated", "unregulated"}:
                    a, b = b, a
                if not b or not b.startswith("segment:ProductOrServiceAxis:"):
                    return
                member = "cost:" + b.rsplit(":", 1)[1] + "#" + a
            elif "operating_segments" in (a, b):
                member = b if a == "operating_segments" else a
                if not member or not member.startswith(("segment:", "excluding")):
                    return
            else:
                return
        else:
            return
    cik = entity.findtext(_X + "identifier", "").strip()
    if not re.fullmatch(r"[0-9]{1,10}", cik):
        return None
    period = node.find(_X + "period")
    if period is None or node.find(_X + "scenario") is not None:
        return None
    start = period.findtext(_X + "startDate")
    if member.startswith("entity:"):
        group = member.removeprefix("entity:")
        if start:
            member = "capex:" + group
        else:
            _, excluding, part = group.partition("excluding")
            member = "entity:" + (excluding + part or group.partition("including")[0])
    if start and member.startswith("instrument:") or not start and member in CASH_PARTS:
        return
    end = period.findtext(_X + "endDate" if start else _X + "instant")
    if end:
        first = date.fromisoformat(start) if start else None
        return _Context(cik.zfill(10), first, date.fromisoformat(end), member)


def _cover_date(node):
    text = "".join(node.itertext())
    day_first = node.get("format", "").replace("-", "").endswith("datedaymonthyear")
    if node.get("continuedAt"):
        parts = {p.get("id"): p for p in node.getroottree().iter(_IX + "continuation")}
        while ref := node.get("continuedAt"):
            node = parts.pop(ref, None)
            if node is None:
                raise ValueError("Invalid filing date continuation")
            text += "".join(node.itertext())
    text = re.sub(r"\bSept\b", "Sep", text, flags=re.IGNORECASE)
    text = " ".join(text.replace(",", " ").replace(".", " ").split())
    if "/" in text and day_first:
        return datetime.strptime(text, "%d/%m/%Y").date()
    for fmt in (
        "%Y-%m-%d",
        "%B %d %Y",
        "%b %d %Y",
        "%d %B %Y",
        "%d %b %Y",
        "%m/%d/%Y",
        "%m/%d/%y",
        "%m-%d-%Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("Unrecognized filing end date")


class _MissingFilingPeriod(ValueError):
    pass


def _cover(metadata, contexts):
    interim_cover = False
    covers, fiscal_periods, issuers = set(), set(), set()
    for i, headers in enumerate(metadata):
        for name, node in headers:
            if name == "DocumentType":
                if not i:
                    interim_cover |= "".join(node.itertext()).strip() == "6-K"
                continue
            ctx = contexts.get(node.get("contextRef"))
            if ctx is None or ctx.member:
                continue
            if name == "EntityCentralIndexKey":
                issuers.add("".join(node.itertext()).strip().zfill(10))
            elif ctx.start and name == "DocumentPeriodEndDate":
                if ctx.end != _cover_date(node) or ctx.start > ctx.end:
                    raise ValueError("Inconsistent filing period")
                covers.add(ctx)
            elif ctx.start and ctx.start <= ctx.end:
                fiscal_periods.add(ctx)
    covers = covers or fiscal_periods
    if len(covers) != 1:
        raise _MissingFilingPeriod("Missing or ambiguous filing period")
    cover = covers.pop()
    if issuers - {cover.cik}:
        raise ValueError("Inconsistent filing issuer")
    return cover, interim_cover


def preferred(rank, previous):
    return previous is None or (
        rank is not None and (previous[0] is None or rank < previous[0])
    )


def select_operating_cash_flow(facts):
    cash = facts.pop("captioned_operating_cash_flow", None)
    if cash is not None and "discontinued_operating_cash_flow" not in facts:
        facts.setdefault("operating_cash_flow", cash)
    if "operating_cash_flow" in facts or not CASH_PARTS <= facts.keys():
        for field in CASH_PARTS:
            facts.pop(field, None)


def _resolve(candidates):
    result = {name: value for name, (_, value) in candidates.items()}
    if (
        "note_da" in result
        and "intangible_amortization" in result
        and (
            "depreciation" in result or "da_excluding_intangible_amortization" in result
        )
    ):
        del result["note_da"]
    partners = result.pop("partners_capital", None)
    if partners is not None and "parent_equity" not in result:
        result["parent_equity"] = partners
    else:
        result.pop("pooled_common_shares", None)
        result.pop("general_partner_equity", None)
        result.pop("preferred_partner_equity", None)
    if (balance := result.pop("reported_cash_balance", None)) is not None:
        if "restricted_cash" in result:
            result["cash_including_restricted"] = balance
        else:
            result["cash_and_equivalents"] = balance
    select_operating_cash_flow(result)
    short = result.pop("short_term_total", None)
    if short is not None and short != result.get("current_maturities"):
        result.setdefault("short_term_borrowings", short)
    ceiling = result.get("current_liabilities")
    due = result.get("current_maturities")
    if due is not None and ceiling is not None and 0 <= due <= ceiling:
        for field in ("short_term_borrowings", "debt_current"):
            if result.get(field, 0) > ceiling:
                del result[field]
    column = result.pop("common_stock_column", None)
    if column is not None and "treasury_shares" not in result:
        result.setdefault("common_shares", column)
    bank_income = result.pop("bank_income", None)
    activity = result.pop("activity_revenue", None)
    if "noninterest_income" in result or "net_interest_income" in result:
        if bank_income is not None:
            result.setdefault("revenue", bank_income)
        if "interest_income_expense_net" in result:
            result.setdefault(
                "net_interest_income", result.pop("interest_income_expense_net")
            )
        if "interest_expense" in result:
            result["operating_interest_expense"] = result.pop("interest_expense")
        if "operating_income" in candidates:
            (_, secondary, _), amount = candidates["operating_income"]
            if secondary and amount == result.get("revenue"):
                del result["operating_income"]
    elif activity is not None and (
        "revenue" not in result
        or candidates["activity_revenue"][0] < candidates["revenue"][0]
    ):
        result["revenue"] = activity
    return result


_BALANCE = set(BALANCE_TAGS["total_assets"].split())
_INCOME = {
    FLOW_TAGS[k] for k in ("gross_profit", "operating_income", "parent_net_income")
}
_EARNINGS = {FLOW_TAGS["parent_net_income"], FLOW_TAGS["consolidated_net_income"]}
_INVESTING = FLOW_TAGS["investing_cash_flow"]
_INVESTING_TOTALS = {_INVESTING, _INVESTING + "ContinuingOperations"}
CASH_PARTS = {"continuing_operating_cash_flow", "discontinued_operating_cash_flow"}
_OPERATING_TOTALS = {
    FLOW_TAGS["operating_cash_flow"],
    FLOW_TAGS["continuing_operating_cash_flow"],
}
_INVESTING_BOUNDARIES = _OPERATING_TOTALS | _INVESTING_TOTALS
_CASH_SECTIONS = {_INVESTING, FLOW_TAGS["financing_cash_flow"]}
_CONTINUING_SECTIONS = {tag + "ContinuingOperations" for tag in _CASH_SECTIONS}
_ISSUANCE_COSTS = {
    "DeferredFinanceCostsNet",
    "UnamortizedDebtIssuanceExpense",
    "DebtInstrumentUnamortizedDiscount",
}
_PRINCIPAL_SCHEDULE = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"
_TAX_EQUIVALENT = "InterestIncomeExpenseNetTaxableEquivalentBasis"
CURRENT_LOANS = (
    r"(?:short.term (?:borrowings|loans?|debts?)|lines? of credit) (?:and|including) "
    r"(?:the )?current (?:portion|maturities) of (?:long.term (?:debts?|loans?|borrowings)|term loans)"
)
_COMBINED = re.compile(CURRENT_LOANS)
CASH_TOTAL = r"(?:total )?cash and (?:cash )?equivalents?"
CASH_WITH_RESTRICTIONS = rf"(?:cash cash equivalents and restricted cash|{CASH_TOTAL} \(including restricted cash\))"
CURRENT_ASSETS = ("current_assets", "(?:total )?current assets")
CURRENT_LIABILITIES = ("current_liabilities", "(?:total )?current liabilities")
CASH_BALANCE = ("cash_and_equivalents", CASH_TOTAL)
INTEREST_INCOME = ("interest_income", "interest income")
INTEREST_EXPENSE = ("interest_expense", "interest expense")
NONINTEREST_INCOME = ("noninterest_income", "non[ -]?interest income")
_BALANCE_ROWS = {
    BALANCE_TAGS["cash_including_restricted"] + "ContinuingOperations": (
        "cash_including_restricted",
        CASH_WITH_RESTRICTIONS,
    ),
    BALANCE_TAGS["cash_including_restricted"]: ("reported_cash_balance", CASH_TOTAL),
    BALANCE_TAGS["cash_including_restricted"]
    + "IncludingDisposalGroupAndDiscontinuedOperations": (
        "reported_cash_balance",
        CASH_TOTAL,
    ),
    "CurrentAssetsIncludingAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners": "current_assets",
    "CurrentAssetsOtherThanAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners": CURRENT_ASSETS,
    "CurrentLiabilitiesOtherThanLiabilitiesIncludedInDisposalGroupsClassifiedAsHeldForSale": CURRENT_LIABILITIES,
    "ShortTermDebtAndLongTermDebtCurrentMaturities": "debt_current",
    "NotesAndLoansPayable": "short_term_borrowings",
    "LineOfCreditAndCommercialPaper": "drawn_credit",
    "RevolvingCreditFacilityAndCommercialPaper": "drawn_credit",
    "LongTermDebtAndFinanceLeasesCurrent": "combined_current",
    "LongTermDebtAndFinanceLeasesNoncurrent": "noncurrent_debt_with_leases",
    "SecuritizedLongTermDebtExcludingCurrentMaturities": "additional_noncurrent_debt",
    "SecuritizedLongTermDebtCurrentMaturities": "additional_current_debt",
    "UnsecuredShortTermBorrowingsIncludingCurrentPortionOfUnsecuredLongTermBorrowings": "debt_current",
    "UnsecuredLongTermDebt": "classified_loan",
    "OtherSecuredFinancings": (
        "other_secured_financings",
        "(?:other secured financings?)?",
    ),
    **dict.fromkeys(
        (
            "Cash",
            "CashCashEquivalentsAndFederalFundsSold",
            "CashCashEquivalentsAndShortTermInvestments",
            "CashAndCashEquivalentsExcludingTimeDeposits",
            "CashAndCashEquivalentsExcludingDisposalGroupHeldForSale",
        ),
        CASH_BALANCE,
    ),
}
_CASH_FLOW_ROWS = {
    "PaymentForPropertyImprovements": "property_improvements",
    "PaymentsToRealEstateAndOtherDevelopment": "real_estate_development",
    "PlantAndEquipmentExpendituresUtility": "utility_plant",
    "PlantAndEquipmentExpendituresNonUtility": "nonutility_plant",
    "PaymentsForCapitalImprovements": (
        "property_improvements",
        "improvements to real estate(?: including leasing costs)?",
    ),
    "DepreciationNonproduction": (
        "da_excluding_intangible_amortization",
        "depreciation and amortization of premises and equipment",
    ),
}
BEFORE_CREDIT_LOSSES = r"net operating income before .*(?:credit losses|impairment).*"
_BANK_TOTALS = {
    "InterestRevenueExpense": "net_interest_income",
    "RevenueAndOperatingIncome": "revenue",
}
_INCOME_ROWS = {
    "RevenueAndOperatingIncome": (
        "revenue",
        rf"{BEFORE_CREDIT_LOSSES}|total revenues? and (?:other )?income|sales and other operating revenues",
    ),
    "NetInterestIncomeAndNetNonInterestIncome": ("revenue", "total income"),
    "NoninterestIncomeExpense": NONINTEREST_INCOME,
    "TotalNoninterestIncome": ("noninterest_income", "total " + NONINTEREST_INCOME[1]),
    **dict.fromkeys(
        (
            "IncomeLossAttributableToParent",
            "IncomeLossIncludingPortionAttributableToNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
            FLOW_TAGS["pretax_before_affiliates"],
            "IncomeLossFromContinuingOperationsIncludingNoncontrollingInterestBeforeIncomeTaxesExtraordinaryItems",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesAndAfterEquityMethodInvestmentsAndNoncontrollingInterest",
        ),
        (
            "pretax_income",
            (
                r"(?:net )?(?:income(?: loss)?|loss(?: income)?|earnings|profit)(?: from continuing operations)?"
                r" before (?:provision for )?(?:income )?tax(?:es| expense)?|pre tax income"
            ),
        ),
    ),
    "InterestExpenseAggregateExpenses": INTEREST_EXPENSE,
    "InterestIncomeOther": INTEREST_INCOME,
    "InterestExpenseBorrowings": INTEREST_EXPENSE,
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
        r"net interest income|interest (?:(?:expense income|income expense) )?net",
    ),
    "InvestmentIncomeInterest": ("interest_income_expense_net", "interest income net"),
}
_PPE = r"(?:(?:property (?:plant |furniture )?|plant |premises )(?:and |& )?(?:other )?equipment|pp[ &]e)"
_INTANGIBLES = r"(?:(?:acquired|purchased|acquisition related) )?intangible(?: (?:fixed )?assets|s)"
_LEASE_ASSETS = r"(?:(?:lease )?right.of.use|lease) assets"
DEPRECIATION_PARTS = {"equipment_depreciation", "lease_depreciation"}
DA_LABELS = {
    "depreciation_and_depletion": r"(?:depreciation (?:and |& )?depletion|depletion (?:and |& )?depreciation)(?: and accretion)?",
    "depletion_and_amortization": r"depletion (?:and |& )?amorti[sz]ation|amorti[sz]ation (?:and |& )?depletion",
    "equipment_depreciation": rf"depreciation (?:of |on |- )?(?:{_PPE}(?: and software)?|fixed assets|owned (?:or sale (?:and )?leaseback )?\w+)",
    "lease_depreciation": rf"depreciation (?:of |on |- )?{_LEASE_ASSETS}",
    "depreciation": (
        rf"depreciation(?: expenses?| (?:of|on|-) {_PPE} and {_LEASE_ASSETS})?"
        r"|amorti[sz]ation of property plant and (?:\w+ )?development"
    ),
    "intangible_amortization": rf"amorti[sz]ation(?: expenses?| of {_INTANGIBLES}(?: and (?:land use rights|other))?)?",
    "software_amortization": r"amorti[sz]ation of (?:technology|software)",
    "cash_flow_da": (
        r"(?:depletion )?depreciation (?:depletion )?(?:(?:and|&) )?(?:other )?amorti[sz]ation"
        rf"(?: expenses?| cost| and (?:(?:asset retirement obligation (?:liability )?)?accretion|decommissioning|other charges)| of (?:{_PPE} (?:and )?)?{_INTANGIBLES}(?: and {_LEASE_ASSETS})?)?"
        rf"|depreciation of (?:fixed assets|{_PPE}) and amorti[sz]ation of {_INTANGIBLES}"
        r"|depreciation and amorti[sz]ation included in costs? of (?:revenues?|sales) and operating expenses"
        r"|amorti[sz]ation (?:(?:and|&) )?depreciation"
    ),
}


def _fields(**patterns):
    pattern = re.compile("|".join(f"(?P<{key}>{p})" for key, p in patterns.items()))

    @lru_cache(maxsize=512)
    def classify(label):
        match = pattern.fullmatch(label)
        return match.lastgroup if match else None

    return classify


def _da_quality(label):
    return (
        "other" in label or "decommissioning" in label,
        "accretion" in label,
        "depletion" in label,
    )


_COST_DA = "CostOfGoodsAndServicesSoldDepreciationAndAmortization"
_DA_ROW = _fields(**DA_LABELS)
_FINANCE = r"financ(?:e|ing|ial) (?:costs?|charges?|expenses?)"
FINANCE_LABELS = {
    "net_finance_costs": rf"net {_FINANCE}|{_FINANCE} (?:net|\(net\))|cost of net debt",
    "finance_costs": rf"(?:total )?{_FINANCE}|interest and other financ(?:ial|ing) expenses?"
    r"|interest fees and (?:bond|debt) issue cost amortization expense",
}
_FINANCE_ROW = _fields(**FINANCE_LABELS)
OPERATING_EXPENSES = r"total operating (?:expenses|\(expenses\))(?: income)?"
_FINANCE_TAGS = {
    "FinanceCosts",
    "NetFinancingCharges",
    "FinanceIncomeCost",
    "CostOfDebtNet",
    "InterestFeeAndBondIssueCostAmortizationExpense",
}
_DA_TAG = re.compile(
    r"Depreciat|Deplet|(?:^|For)Amorti[sz]ation(?:Expense|Of(?:(?:Acquired|AcquisitionRelated)?IntangibleAssets?|Equipment))?$"
)
FLOW_FIELDS = FLOW_TAGS.keys() | {
    *DA_LABELS,
    *FINANCE_LABELS,
    "net_interest_income",
    "property_improvements",
    "da_excluding_intangible_amortization",
}
_EXTENSIONS = (
    _BALANCE_ROWS.keys()
    | _CASH_FLOW_ROWS.keys()
    | _INCOME_ROWS.keys()
    | _FINANCE_TAGS
    | {
        _TAX_EQUIVALENT,
        "CurrentIncomeTaxExpenseBenefit",
        "InterestRevenueExpense",
        "GrossInvestmentIncomeOperating",
        "NetInvestmentIncome",
        "OperatingExpense",
    }
)
_ASSET_CLASSES = {"PropertyPlantAndEquipment", "RightofuseAssets"}
_TAGS = dict.fromkeys(
    _ASSET_CLASSES
    | _CONTINUING_SECTIONS
    | _EXTENSIONS
    | {
        _PRINCIPAL_SCHEDULE,
        *_ISSUANCE_COSTS,
        "LiabilitiesNoncurrent",
        "NonoperatingIncomeExpense",
        "OtherIncome",
        "FeeAndCommissionIncome",
        "LimitedPartnersCapitalAccount",
    },
    (None, 0, "money"),
) | {
    tag: (name, rank, _unit(name))
    for name, tags in (FLOW_TAGS | BALANCE_TAGS).items()
    for rank, tag in enumerate(tags.split())
}
_TAGS.update(dict.fromkeys(("SharesIssued", "SharesOutstanding"), (None, 0, "shares")))
_IFRS_EQUIVALENTS = {
    "Revenue": "Revenues",
    "RevenueFromContractsWithCustomers": "RevenueFromContractWithCustomerExcludingAssessedTax",
    "CostOfSales": "CostOfRevenue",
    "ProfitLossFromOperatingActivities": "OperatingIncomeLoss",
    "ProfitLossFromContinuingOperations": FLOW_TAGS["continuing_income"],
    "ProfitLossAttributableToOwnersOfParent": "NetIncomeLoss",
    "ProfitLossAttributableToNoncontrollingInterests": "NetIncomeLossAttributableToNoncontrollingInterest",
    "ProfitLossBeforeTax": FLOW_TAGS["pretax_income"],
    "IncomeTaxExpenseContinuingOperations": "IncomeTaxExpenseBenefit",
    "BasicEarningsLossPerShare": "EarningsPerShareBasic",
    "DilutedEarningsLossPerShare": "EarningsPerShareDiluted",
    "WeightedAverageShares": FLOW_TAGS["basic_shares"],
    "NumberOfSharesIssued": BALANCE_TAGS["issued_shares"],
    "DividendsPaidClassifiedAsFinancingActivities": "PaymentsOfDividends",
    "DividendsPaidClassifiedAsOperatingActivities": "PaymentsOfDividends",
    "AdjustmentsForDepreciationAndAmortisationExpense": "DepreciationAndAmortization",
    "DepreciationAndAmortisationExpense": "DepreciationAndAmortization",
    "AdjustmentsForDepreciationExpense": "Depreciation",
    "AdjustmentsForAmortisationExpense": "AmortizationOfIntangibleAssets",
    "DepreciationExpense": "Depreciation",
    "AmortisationIntangibleAssetsOtherThanGoodwill": "AmortizationOfIntangibleAssets",
    "DepreciationPropertyPlantAndEquipmentIncludingRightofuseAssets": "Depreciation",
    "CashFlowsFromUsedInOperatingActivities": FLOW_TAGS["operating_cash_flow"],
    "CashFlowsFromUsedInOperatingActivitiesContinuingOperations": FLOW_TAGS[
        "continuing_operating_cash_flow"
    ],
    "CashFlowsFromUsedInOperatingActivitiesDiscontinuedOperations": FLOW_TAGS[
        "discontinued_operating_cash_flow"
    ],
    "CashFlowsFromUsedInInvestingActivities": FLOW_TAGS["investing_cash_flow"],
    "CashFlowsFromUsedInFinancingActivities": FLOW_TAGS["financing_cash_flow"],
    "CashFlowsFromUsedInInvestingActivitiesContinuingOperations": _INVESTING
    + "ContinuingOperations",
    "CashFlowsFromUsedInFinancingActivitiesContinuingOperations": FLOW_TAGS[
        "financing_cash_flow"
    ]
    + "ContinuingOperations",
    "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": FLOW_TAGS[
        "ppe_purchases"
    ],
    "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets": FLOW_TAGS[
        "combined_capex"
    ],
    "CashAndCashEquivalents": "CashAndCashEquivalentsAtCarryingValue",
    "CurrentAssets": "AssetsCurrent",
    "CurrentLiabilities": "LiabilitiesCurrent",
    "NoncurrentLiabilities": "LiabilitiesNoncurrent",
    "EquityAndLiabilities": "LiabilitiesAndStockholdersEquity",
    "Equity": "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "EquityAttributableToOwnersOfParent": "StockholdersEquity",
    "NoncontrollingInterests": "MinorityInterest",
    "IntangibleAssetsOtherThanGoodwill": "IntangibleAssetsNetExcludingGoodwill",
    "CurrentBorrowings": "DebtCurrent",
    "Borrowings": "DebtAndCapitalLeaseObligations",
    "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings": "DebtCurrent",
    "LongtermBorrowings": "LongTermDebtNoncurrent",
    "NoncurrentPortionOfNoncurrentBondsIssued": "LongTermNotesPayable",
    "NoncurrentBorrowings": "LongTermDebtNoncurrent",
    "CurrentPortionOfLongtermBorrowings": "LongTermDebtCurrent",
    "ShorttermBorrowings": "ShortTermBorrowings",
    "CommercialPapersIssued": "CommercialPaper",
}
_PROFIT_TAGS = {
    "operating_income": "OperatingIncome OperatingIncomeLoss OperatingProfit",
    "gross_profit": FLOW_TAGS["gross_profit"],
    "parent_net_income": "NetIncomeLoss NetIncomeAttributableToParent",
    "ebit": "EBIT EarningsBeforeInterestAndTaxes ProfitLossBeforeFinanceIncomeCostsAndIncomeTaxExpense",
    "ebitda": "EBITDA EarningsBeforeInterestTaxesDepreciationAndAmortization",
    "free_cash_flow": FLOW_TAGS["free_cash_flow"],
}
_RANKED = _PROFIT_TAGS.keys() | {"cost_of_revenue"}
_REPORTED = {
    **_PROFIT_TAGS,
    "revenue": "Revenue Revenues NetSales",
    "costs_and_expenses": "OperatingExpensesAndCostOfGoodsSold",
    "combined_interest_expense": FLOW_TAGS["combined_interest_expense"],
    "combined_capex": "CapitalExpendituresAndInvestments PaymentToAcquireProductiveAssetsAndInvestments",
    "net_capex": FLOW_TAGS["net_capex"],
    "cash_flow_da": "DepreciationAmortizationAndOther DepreciationAndAmortization",
}
_ADJUSTED = float("inf")
_ALTERNATIVES = {
    (prefix + tag).lower(): (name, _ADJUSTED if prefix else 0, "money")
    for name, tags in _REPORTED.items()
    for tag in tags.split()
    for prefix in ("", "Adjusted", "NonGAAP")
}
_REVENUE_ALIASES = {t for t, v in _ALTERNATIVES.items() if v[0] == "revenue"}
_BANK_COMPONENTS = {
    "noninterestincome": "noninterest_income",
    "interestincomeexpensenet": "interest_income_expense_net",
    "interestrevenueexpensenet": "interest_income_expense_net",
}
_COST_TAGS = set(FLOW_TAGS["cost_of_revenue"].split())
_COST_TOTALS = _COST_TAGS | {FLOW_TAGS["gross_profit"]}
_SHARE_COLUMNS = {"common_shares", "treasury_shares"}
_ISSUED = {"SharesIssued", BALANCE_TAGS["issued_shares"]}
_LEASES = {
    "current_finance_leases": "other_current_leases",
    "noncurrent_finance_leases": "other_noncurrent_leases",
}
_INPUT_TAGS = _COST_TAGS | {
    FLOW_TAGS["other_cost_of_revenue"],
    "CostDirectMaterial",
    "CostDirectLabor",
    "CostOfRevenueNet",
    "FuelCosts",
    "UtilitiesOperatingExpenseProductsAndServices",
    "ProductionAndDistributionCosts",
    "DirectCostsOfLeasedAndRentedPropertyOrEquipment",
    "PolicyholderBenefitsAndClaimsIncurredNet",
    "DirectOperatingCosts",
    "FloorBrokerageExchangeAndClearanceFees",
    "SuppliesExpense",
}
COST_LABELS = {
    "cost_of_revenue": r"(?:total )?(?:direct )?costs? of (?:(?:goods|products) sold|goods and services|(?:net )?sales|(?:net |product and service )?revenues?)",
    "direct_cost": (
        r"(?:total )?(?:direct (?:operating |payroll )?(?:costs?|expenses?)"
        r"|(?:direct )?production(?: and manufacturing)?(?: costs?| expenses?)?"
        r"|(?:property|network|vessel|plant) operating (?:costs?|expenses?|and maintenance)"
        r"|purchases(?: net of inventory (?:variation|changes?))?|goods and services purchased"
        r"|transportation and distribution|rental expenses?|processing and servicing costs|costs? of services?(?: provided)?"
        r"|costs? of (?:product|service) (?:sales|revenues?)|insurance service expenses)"
    ),
}
_COST_ROW = _fields(**COST_LABELS)
_INPUT_LABEL = re.compile(
    r"(?:purchased .+|.+ purchased for resale|(?:.+ )?fuel(?: purchased .+| and .+)?|materials|supplies)"
    r"|(?:network and |data )?processing(?: and (?:servicing|telecommunications))?"
    r"|(?:transaction (?:expenses?|and credit losses)|customer support and operations)"
    r"|(?:.+ and (?:other )?)?policy benefits|insurance claims and policyholders benefits"
    r"|(?:.+ )?policy benefits and change in policy reserves(?: net of deferrals)?"
    r"|(?:claims|losses) and (?:claims?|loss) adjustment expenses?(?: incurred)?"
    r"|distribution and servicing costs|(?:(?:rental property )?operat(?:ing|ions?)|property) and maintenance"
    r"|production and manufacturing [a-z]"
    r"|.+ and production|(?:.+ )?lease operating expenses?"
    r"|(?:gathering|processing|transportation)(?: (?:and )?(?:gathering|processing|transportation|blending))*(?: costs?| expenses?)?"
)
_OVERHEAD = re.compile(
    r"\b(?:taxes|depreciation|amortization|revenue|overhead|exploration)\b"
)
_COST_SUFFIX = re.compile(r"(?:Costs?|Expenses?|Fees?)\d*$")
_PRODUCT_COSTS = frozenset(_PARTS["ProductOrServiceAxis"].values())
_REVENUE_TAGS = set(FLOW_TAGS["revenue"].split())
_SALES_COMPONENT = len(_REVENUE_TAGS)
_PURCHASES = {FLOW_TAGS["productive_asset_purchases"], FLOW_TAGS["ppe_purchases"]}
_ADD = r"(?:(?:payments? for )?(?:purchases?|acquisitions?|additions?|investments?|expenditures?) (?:of|to|in|for|on)|(?:cash )?payments? (?:for|related to))"
_RELATED = r"(?:(?:computer |capitalized )?software(?: capitalization| and (?:other )?intangible assets)?|(?:other )?intangibles?(?: assets)?|(?:intangible and )?other assets)"
_GRANTS = r"(?: net of (?:\w+ )*grants?)?"
CAPEX_LABELS = {
    "productive_asset_purchases": r"(?:total )?(?:(?:(?:cash|construction) )?capital (?:expenditures?(?: \(?including (?:expenditures for )?(?:capitalized )?software\)?)?|project and maintenance expenditures?|investments?)|purchases? of fixed assets|fixed asset additions|cash payments? for capital assets(?: excluding .+)?)",
    "ppe_purchases": (
        rf"{_ADD} (?:{_PPE}|tangible (?:fixed )?assets|capital assets){_GRANTS}|{_PPE} (?:expenditures?|additions)"
        rf"|capital expenditures? (?:for|on|[-–] purchase of) {_PPE}"
        rf"|payments? on {_PPE} acquisitions?|purchases? of (?:\w+ )*equipment and improvements"
    ),
    "combined_capex": (
        rf"(?:net )?{_ADD} (?:{_PPE} (?:and )?{_RELATED}{_GRANTS}(?: net)?"
        rf"|{_RELATED} (?:and|or) {_PPE}|(?:\w+ )?properties (?:and property )?plant and equipment)"
        rf"|{_RELATED} and {_PPE} additions|(?:\w+ )?interests (?:and )?{_PPE}"
        rf"|(?:net )?additions to (?:\w+ )?(?:property )?interests and {_PPE}|capital and exploration expenditures?|capital expenditures? on tangible and intangible assets"
    ),
    "net_capex": (
        r"capital expenditures? net|net capital (?:expenditures?|additions)(?: property and equipment)?"
        rf"|net {_ADD} {_PPE}|{_ADD} {_PPE} net(?: (?:\([a-z]\)|[a-z]|of (?:proceeds from )?sales))?|{_PPE} purchases net"
        rf"|net cash flows? from (?:the )?purchase and sale of {_PPE}"
        rf"|net (?:sale purchase|\(?purchase\)? sale) of {_PPE}(?: (?:and )?{_RELATED})?"
    ),
}
_CAPEX = _fields(**CAPEX_LABELS)
ASSET_PURCHASE = (
    rf"{_ADD} (?:other {_PPE}|(?:\w+ )*equipment|{_INTANGIBLES}|(?:capitalized )?software|(?:\w+ )?vessels(?: and equipment| under construction)?"
    r"|(?:\w+ )?under construction|assets? under development|construction in progress)"
    rf"|{_ADD} (?:{_PPE} and {_RELATED} excluding )?assets under (?:operating )?leases"
    r"|(?:additions to|improvements to) (?:(?:\w+ )*properties|concession assets|(?:mining|mineral|property) interests)"
    r"|funding for (?:\w+ )*construction (?:\w+ )*capital expenditures(?: on real estate)?"
    r"|(?:\w+ )*(?:development costs|construction costs|capital (?:project )?expenditures(?: development and redevelopment| other)?)"
    r"|drilling and development|capital expenditures of [\w ]+"
    r"|(?:acquisition and )?development of (?:software|intangible assets)"
    r"|(?:payments for |other )(?:\w+ )+upgrades(?: .+)?|payments under (?:\w+ )+procurement agreement"
)
_SPENDING_LABEL = re.compile(ASSET_PURCHASE)
CAPITAL_IMPROVEMENTS = re.compile(
    r"acquisitions? of(?:/| and) additions to (?:vessels|equipment|machinery)"
    r"|[\w ]+ and other (?:equipment|plant|vessel) related payments(?:[ (].+)?"
)
PROJECT_SPENDING = re.compile(
    r"expenditures? incurred on (?:\w+ )*projects?|"
    r"(?:net )?(?:additions to |expenditures? on |payments? (?:for|on) (?:\w+ )?)?"
    r"(?:exploration and (?:evaluation|development)|e&e)(?: assets| (?:acquisition )?costs| expenditures?)?"
    r"|(?:\w+ )?capitalized (?:production )?(?:stripping|development) costs"
    r"|(?:acquisitions? of |investment in |payments? on )?(?:mineral rights(?: and properties)?(?: acquisition)?"
    r"|(?=.*\b(?:mineral|stream))(?:(?:mineral|royalt(?:y|ies)|streams?|streaming|working|and|other) )+interests?)(?: inclusive of transaction fees)?"
)
_SPENDING_PART = re.compile(
    r"Payments(?:ToAcquire\w*Equipment\w*|ToAcquirePropertySubjectTo\w+|ToAcquireProjects|ForExpendituresOn\w+Properties"
    r"|To(?:ExploreAnd)?Develop\w+|For(?:Software|Capital(?:Expenditures|Improvements)\w+|Improvements\w+)"
    r"|\w*ConstructionExpenditures|ToAcquire\w+UnderConstruction)|CapitalExpenditures(?:For|To)\w+"
    r"|AdditionsTo\w*Refurbishment|PurchaseOfExplorationAndEvaluationAssets|(?:PaymentsFor|CashFlowsFromUsedIn)Exploration\w+InvestingActivities"
)
EXCLUDED_SPENDING = re.compile(
    "deposit|deferred|accrued|exploration|financing|other investing|non cash|noncash|unpaid|proceeds|refund|receipt|advances"
)
_NON_CAPEX = re.compile(
    "noncash|notyetpaid|businesscombination|securities|acquirebusiness|acquisitionsfrom"
)


def _capital_spending(tag, label, known):
    label = label.removesuffix(" note")
    if label != "capital expenditures" and _NON_CAPEX.search(tag.lower()):
        return
    if (field := _CAPEX(label)) and (
        field != "net_capex" or tag not in _PURCHASES or "sale" in label
    ):
        return field
    if label.endswith(" business") and (
        tag in _PURCHASES or _SPENDING_PART.fullmatch(tag)
    ):
        return "capex:" + label.replace(" ", "")
    if known and known != "construction_in_progress":
        return
    if tag.lower() == "paymentstoacquirepropertyplantandequipmentnet" or (
        tag == "PaymentsForProceedsFromProductiveAssets"
        and "equipment" in label
        and "proceeds" not in label
    ):
        return "net_capex"
    if CAPITAL_IMPROVEMENTS.fullmatch(label):
        return "capital_improvements"
    if PROJECT_SPENDING.fullmatch(label):
        return "capex:" + label.replace(" ", "")
    if _SPENDING_PART.fullmatch(tag) or (
        tag == "PaymentsToAcquireOtherProductiveAssets"
        and re.search(
            "^other$|capital expenditures|renewals|equipment|long lived|software", label
        )
    ):
        return "capex:" + tag.lower()
    if _SPENDING_LABEL.fullmatch(label) and not EXCLUDED_SPENDING.search(label):
        return "capex:" + label.replace(" ", "")
    if tag == "PaymentsForDevelopmentProjectExpenditure" and "develop" in label:
        return "capex:" + tag.lower()


def cost_label(label):
    return re.split(
        r" \(?(?:exclu(?:ding|des|sive of)|before (?:depreciation|amorti[sz]ation)|including related part)",
        label,
        1,
    )[0]


def _activity_costs(table, contexts, units, caption, eligible):
    costs = defaultdict(dict)
    activities = set()
    overhead = False
    for row in table.iter("{*}tr"):
        cells = [
            cell
            for cell in row.iter(_IX + "nonFraction")
            if units.get(cell.get("unitRef")) == "money"
        ]
        if not cells:
            continue
        node = cells[-1]
        name = node.get("name", "")
        prefix, _, tag = name.partition(":")
        namespace = node.nsmap.get(prefix)
        if not namespace:
            continue
        raw = caption(node)
        if _DA_ROW(raw) or tag == "SellingGeneralAndAdministrativeExpense":
            overhead = True
            continue
        raw = cost_label(raw) if "cost" in raw else raw
        label = raw.removeprefix("total ")
        if "Revenue" in tag and not tag.startswith(("Cost", "OtherCost")):
            activities.add(label.removesuffix(" note"))
            continue
        if (
            tag == "InsuranceServiceExpensesFromInsuranceContractsIssued"
            and "insurance revenue" in activities
        ):
            label = "insurance service expenses"
        cost = _COST_ROW(label)
        if overhead and tag in {"CostsAndExpenses", "OperatingExpenses"}:
            continue
        if not cost and not (tag in _INPUT_TAGS and namespace.startswith(_GAAP)):
            if label.startswith("cost of "):
                if label[8:] not in activities and not tag.startswith("CostOfRevenue"):
                    continue
            elif label.startswith("purchases of ") and (
                tag.endswith("Purchases")
                or re.fullmatch(r"CostOfPurchased\w+Sold", tag)
            ):
                if _NON_CAPEX.search(tag.lower()):
                    continue
            elif _INPUT_LABEL.fullmatch(label) or (
                tag.startswith("Cost")
                and label.removesuffix(" expense") + " revenue" in activities
            ):
                if _OVERHEAD.search(label):
                    continue
            elif not (
                label
                and label not in {"other", "total"}
                and _COST_SUFFIX.search(tag)
                and (label in activities or set(label.split(" and ")) <= activities)
            ):
                continue
        for cell in cells:
            ctx = contexts.get(cell.get("contextRef"))
            if ctx is None or cell.get("name") != name:
                continue
            member = ctx.member
            if member:
                if member not in _PRODUCT_COSTS and not member.startswith("segment:"):
                    continue
                ctx = ctx._replace(member="")
            elif tag == "OtherCostOfOperatingRevenue":
                continue
            if ctx not in eligible:
                continue
            value = _number(cell)
            if value is None:
                continue
            key = tag, member
            if cost:
                value = abs(value)
            if not member and cost == "cost_of_revenue" and tag not in _INPUT_TAGS:
                yield ctx, "cost_of_revenue", ((False, False, len(_COST_TAGS)), value)
                costs.pop(ctx, None)
                eligible.remove(ctx)
            elif not member and raw.startswith("total direct "):
                costs[ctx] = {key: (label, value)}
                eligible.remove(ctx)
            elif raw != label or key not in costs[ctx]:
                costs[ctx][key] = label, value
    for ctx, rows in costs.items():
        details = {
            part
            for label, _ in rows.values()
            if " and " in label
            for part in label.split(" and ")
        }
        totals = {member for tag, member in rows if tag in _COST_TAGS}
        for (tag, member), (label, value) in rows.items():
            if (
                label in details
                or (member and (tag, "") in rows)
                or (member in totals and tag not in _COST_TAGS)
            ):
                continue
            if member.startswith("segment:"):
                field = "direct_cost:" + member.rsplit(":", 1)[1]
                if (
                    len(rows) == 2
                    and (tag, "service_cost") in rows
                    and field.startswith("direct_cost:product")
                ):
                    field = "product_cost"
            else:
                field = member or "direct_cost:" + (label or tag.lower())
            yield ctx, field, (0 if member else 1, value)


_IN_DEBT = {
    "current_maturities": ("current_maturities_with_leases", "current_finance_leases"),
    "short_term_borrowings": ("combined_current", "current_finance_leases"),
    "debt_current": ("combined_current", "current_finance_leases"),
    "debt_noncurrent": ("noncurrent_debt_with_leases", "noncurrent_finance_leases"),
}


def _labels(row):
    for cell in row:
        if next(cell.iter(_IX + "nonFraction"), None) is None:
            text = "".join(cell.itertext()).lower()
        elif cell is row[0]:
            text, *detail = re.split(
                r", including| \(", next(cell.itertext(), "").lower(), maxsplit=1
            )
            if not detail:
                continue
        else:
            continue
        if words := re.findall("[a-z]+", text):
            yield " ".join(words)


def _da_heading(table):
    for row in table.iter("{*}tr"):
        if next(row.iter(_IX + "nonFraction"), None) is not None:
            break
        labels = {
            text
            for text in _labels(row)
            if re.match(r"(?:depreciation|amorti[sz]ation|depletion)\b", text)
        }
        if labels:
            return labels.pop() if len(labels) == 1 else ""
    return ""


_NARRATIVE = {
    "CommercialPaper",
    "DebtAndCapitalLeaseObligations",
    "InterestExpenseDebt",
}
_INTEREST_EXPENSE = re.compile(
    r"interest (?:and debt )?expense(?: net(?: of amounts capitalized)?| and amortization of debt discount)?"
    r"|financing interest expense(?: on long term borrowings)?"
)
_LOAN = (
    r"(?:(?:interest.bearing|finance|financial|bank|senior|secured|unsecured|convertible|exchangeable"
    r"|(?:junior )?subordinated|term|government|promissory|revolving) )*"
    r"(?:loans?|mortgages?|borrowings?|borrowed money|debentures?|(?:[\w-]+ )?(?:convertible debentures?|bonds?(?: mortgages)?)"
    r"|(?:loan )?notes?|debts?|indebtedness(?: to related parties)?|interest.bearing liabilities|credit lines?|(?:operating |pre-?payment |credit |debt )?facilit(?:y|ies))"
    r"(?: payables?| net| liabilit(?:y|ies)| (?:loan )?facilit(?:y|ies)| - liability component)?"
)
LOAN_ROW = re.compile(
    r"(?:(non[- ]?current|current|long.term|short.term) (?:(?:portion|maturities) (?:of|on) )?)?"
    rf"(?:long.term )?({_LOAN}(?: (?:and|&) (?:(?:current portion of )?(?:long.term )?{_LOAN}"
    r"|other (?:long.term )?debt|conversion feature|financing(?: obligations)?))?)"
    r"(?: (?:- )?(non[- ]?current|current)(?: portion)?| and short.term (?:borrowings|debt))?"
)
BORROWING_TOTAL = re.compile(
    r"(?:(?:finance )?debt|borrowings|interest.bearing liabilities|loans and borrowings?|debt and financing(?: obligations)?)(?: net)?"
)
_BORROWING = re.compile(
    r"(?:(?:corporate and )?subordinated (?:debt(?: securities)?|debentures?|liabilities|indebtedness)"
    r"|(?:core )?(?:structural|operational) borrowings(?: of .+)?"
    r"|(?:convertible |exchangeable |secured |unsecured |senior )+(?:borrowings|debts?|debentures?|loans?|(?:loan )?notes?)"
    r"|debentures?|term loan|(?:loans?|mortgages?|notes?) payable|bonds and (?:notes issued|subordinated debt)"
    r"|(?:notes|bonds) issued by .+|debt (?:securities (?:in issue|issued)|issued (?:measured|designated))|(?:securiti[sz]ed debt|debt (?:issued by|of) (?:consolidated )?(?:securiti[sz]ation vehicles|variable interest entities))"
    r"|(?:obligations related to )?(?:(?:securities|assets) sold|payables?) under (?:agreements to repurchase|repurchase agreements)"
    r"|repurchase agreements(?: and other similar secured borrowings?|(?: [-–])? non[ -]trading)?)"
    r"(?: net| payable| at amorti[sz]ed cost| at fair value)?"
)


_LOAN_WORD = re.compile("debt|notes|loans|bonds|borrowings|credit")
_MATURITY_TAG = re.compile("Current|Noncurrent|LongtermPortion|^(?:Long|Short)Term")


def _includes_leases(label):
    return (
        "lease" in label
        and "operating" not in label
        and re.search(
            r"\b(?:lease (?:liabilities|obligations)|(?:borrowings|debt) and leases|including (?:obligations under )?(?:finance |capital )?leases?)\b",
            label,
        )
        and _LOAN_WORD.search(label)
    )


def _loan_field(current, part):
    if current is None:
        return "additional_borrowings" if part else "total_borrowings"
    if current:
        return "current_maturities" if part else "debt_current"
    return "debt_noncurrent"


def _combined_debt(label, current):
    if current is None:
        if re.match(r"(?:current|short.term) ", label):
            return "combined_current"
        if not re.match(r"(?:non[- ]?current|long.term) ", label):
            return "unclassified_borrowings"
    return "combined_current" if current else "combined_noncurrent"


NONCURRENT_TERM = r"non-? ?current"


def _maturity(term):
    if re.fullmatch(r"current(?: liabilities)?|short.term", term):
        return True
    if re.fullmatch(rf"(?:{NONCURRENT_TERM}|long.term)(?: liabilities)?", term):
        return False


def debt_row(label, section):
    liabilities = "liabilities" in section
    if loan := LOAN_ROW.fullmatch(label):
        term = loan[3] or loan[1] or section
        part = not BORROWING_TOTAL.fullmatch(loan[2])
        if term.startswith("long") and section == "current liabilities":
            return "current_maturities", part
        if term.startswith("financial liabilities"):
            return "other_borrowings", True
        current = _maturity(term)
        if current is not None or term == "liabilities":
            if current:
                part = part or "portion" in label or "maturities" in label
            elif liabilities and term.startswith("long"):
                part = True
            return _loan_field(current, part), part
    if liabilities and (name := _borrowing_field(label)):
        if name == "borrowings_with_leases":
            current = section.startswith("current") if "current" in section else None
            return _combined_debt(label, current), False
        return name, True
    return None, False


def _borrowing_field(label, tag=""):
    if _includes_leases(label):
        if "Excl" in tag and "Current" not in tag:
            return "classified_loan"
        return "borrowings_with_leases"
    if tag:
        label = label.removesuffix(" note")
        if "related part" in label:
            label = re.sub(
                r" (?:(?:to|from) (?:a )?)?related part(?:y|ies)\b", "", label
            )
        if note := _NOTES.fullmatch(tag):
            if label != "other liabilities":
                return "notes_payable" if note["senior"] else "other_borrowings"
            return
        if _COMBINED.fullmatch(label):
            return "captioned_loan"
        if re.fullmatch(r"total (?:other )?short term borrowings", label):
            return "short_term_borrowings"
        if (
            " to " in label
            and _MATURITY_TAG.search(tag)
            and (field := _BORROWING_LABELS.get(label.partition(" to ")[0]))
        ):
            return field
        if _CLASSIFIED_LOAN.fullmatch(tag):
            if "accounts payable" in label or (
                tag.startswith("Other") and not _LOAN_WORD.search(label)
            ):
                return
            return "classified_loan"
        if label in _BORROWING_LABELS and "Excluding" not in tag:
            return "captioned_loan"
        if (
            "CurrentAndNon" not in tag
            and _MATURITY_TAG.search(tag)
            and LOAN_ROW.fullmatch(label)
        ):
            return "classified_loan"
    if re.fullmatch(
        r"(?:revolving )?(?:credit facilit(?:y|ies)|lines? of credit)", label
    ):
        return "drawn_credit"
    if _BORROWING.fullmatch(label):
        return (
            "other_secured_financings" if "repurchase" in label else "other_borrowings"
        )


_BORROWING_TAG = re.compile(
    "Debt|Indebtedness|Debenture|Borrow|Note|Loan|Bond|Liabilities|Payable|Repurchase|Lines?OfCredit|CreditFacilit|CreditLine|AdvancesFrom|DueToRelated"
)
_ISSUED_DEBT = {"DebtSecurities", "SubordinatedLiabilities"}
_SECURED_FUNDING = re.compile(
    r"(?:ObligationsRelatedTo)?SecuritiesSoldUnder(?:AgreementsToRepurchase|RepurchaseAgreements)"
)
_DEBT_AT_COST_OR_FAIR_VALUE = re.compile(
    r"(?:Securiti[sz]ationLiabilities|DebtSecuritiesIssued)At(?:Amorti[zs]edCost|FairValue(?:ThroughProfitOrLoss\w*)?)"
)
_LIABILITY_TOTALS = {"LiabilitiesCurrent", "LiabilitiesNoncurrent"}
_LIABILITIES = _LIABILITY_TOTALS | {"Liabilities"}
_NOTES = re.compile(
    r"(?:(?P<senior>Senior)|Junior|(?:Junior)?Subordinated)(?:Notes|Debentures)(?:AndOtherDebt)?"
)
_CLASSIFIED_LOAN = re.compile(
    r"(?:Convertible|Senior|Secured|Other|JuniorSubordinated)?"
    r"(?:LongTerm(?:Notes(?:Payable|AndLoans)?|Loans(?:Payable|FromBank)|LineOfCredit)"
    r"|(?:LongTerm)?(?:Debt|Notes(?:AndLoansPayable)?|(?:Notes|Loans)Payable(?:ToBank)?|Lines?OfCredit)(?:Noncurrent|Current))"
    r"|ShortTerm(?:Debt|BankLoansAndNotesPayable|BorrowingsAndLongTermDebtCurrent)"
    r"|Lines?OfCreditAndTermLoans(?:Noncurrent|Current)Maturities"
)
_SHORT_LOANS = {
    "ShortTermBorrowings",
    "OtherShortTermBorrowings",
    "CurrentNotesAndDebenturesIssuedAndCurrentPortionOfNoncurrentNotesAndDebenturesIssued",
    "ShortTermDebt",
    "ShortTermBankLoansAndNotesPayable",
}
_NONCURRENT = {
    "long_term_borrowings": "debt_noncurrent",
    "debt_and_leases": "noncurrent_debt_with_leases",
}
_DEBT_MEMBERS = ("segment:", "excluding", "related_debt", "unrelated_debt")
_SPLIT_DEBT = {
    *_IN_DEBT,
    *_LEASES,
    "total_debt",
    "long_term_borrowings",
    "notes_payable",
    "current_maturities_with_leases",
    "noncurrent_debt_with_leases",
}
_DEBT_BALANCES = {
    "current_maturities",
    "debt_noncurrent",
    "noncurrent_debt_with_leases",
}
_DEBT_FIELDS = (
    _NONCURRENT.keys()
    | _IN_DEBT.keys()
    | {"current_maturities_with_leases", "total_debt", "unclassified_borrowings"}
)
_DEBT_ROWS = (
    _DEBT_FIELDS
    | LOAN_PARTS
    | _SPLIT_DEBT
    | {
        "classified_loan",
        "captioned_loan",
        "borrowings_with_leases",
        "commercial_paper",
    }
)
_SHORT_DEBT = {"short term debt", "short term debt obligations"}
_MATURITIES = {"debt_current", "current_maturities", "current_maturities_with_leases"}
_BORROWING_LABELS = {
    "short term debt": "debt_current",
    "short term borrowings": "short_term_borrowings",
    "long term borrowings": "debt_noncurrent",
    "term borrowings": "debt_noncurrent",
    "other short term borrowings": "other_short_term_borrowings",
    "long term debt": "debt_noncurrent",
}
_DUE_TAGS = {tag for name in _MATURITIES for tag in BALANCE_TAGS[name].split()}
_DUE = ("current portion", "current maturities")
_TERM_TOTAL = ("total long term debt", "total including current portion of")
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


def _other_liabilities(label):
    return "other" in label and "liabilities" in label


def _loan_part(name, tag, tags, current, label):
    if current is not None and "RelatedPart" in tag and tags & _SHORT_LOANS:
        return "additional_current_debt" if current else "additional_noncurrent_debt"
    if current:
        if "ShortTermBorrowings" in tags:
            if not label:
                return None
            if tag.startswith("ShortTerm") and tag not in _SHORT_LOANS:
                return "additional_current_debt"
        if label.startswith(_DUE):
            return "current_maturities"
    elif current is None:
        if name in {"other_borrowings", "other_secured_financings"}:
            return name
        current = re.search(r"ShortTerm|(?<!Non)(?<!NetOf)Current", tag)
    if current and (tags & _DUE_TAGS or "OtherShortTermBorrowings" in tags):
        return (
            "other_short_term_borrowings"
            if "CommercialPaper" in tags
            else "short_term_borrowings"
        )
    return _loan_field(bool(current), not tag.startswith("ShortTerm"))


def _balance_debt(name, label, tags, current):
    label = label.removesuffix(" note").removesuffix(" net")
    if label.startswith(_DUE) and (
        name == "total_debt" or name == "debt_current" and tags & _SHORT_LOANS
    ):
        return "current_maturities"
    if name == "total_debt" and label in _LONG_TERM:
        return "debt_noncurrent"
    if name in _NONCURRENT:
        later = current is False or current is None and tags & _SHORT_LOANS
        if (
            label in {"total debt", "total borrowings", "total borrowed funds"}
            or label == "debt"
            and not later
        ):
            return (
                "total_borrowings" if name == "long_term_borrowings" else "total_debt"
            )
        if later and not re.search(r"including|and current", label):
            return _NONCURRENT[name]
    if name == "current_maturities" and label in _SHORT_DEBT:
        return "debt_current"
    if (
        name == "short_term_borrowings"
        and not tags & _DUE_TAGS
        and (
            label in _SHORT_DEBT
            or label.startswith("current portion of long term debt")
        )
        and not any("Current" in t and _CLASSIFIED_LOAN.fullmatch(t) for t in tags)
    ):
        return "debt_current"
    if (
        name in _MATURITIES
        and label in _DUE_LABELS
        and "LongTermDebtAndCapitalLeaseObligations" in tags
    ):
        return "combined_current"
    return name


def _note_debt(name, label, value, table):
    tags = table.keys()
    if _PRINCIPAL_SCHEDULE in tags and (
        name in _NONCURRENT
        and "carrying" not in label
        or name == "unclassified_borrowings"
        or name == "total_debt"
        and "debt" not in label
    ):
        return
    if name == "unclassified_borrowings":
        if (
            re.fullmatch(r"total (?:debt|borrowings) net(?: of .*costs)?", label)
            or label == "total debt"
            and (tags & _SHORT_LOANS or BALANCE_TAGS["combined_current"] in tags)
            or label == "total"
            and "LongTermDebt" in tags
            and tags & _SHORT_LOANS
        ):
            return "total_borrowings"
        return
    if name == "debt_current" and label.startswith(_DUE):
        return "current_maturities"
    due = table.get("LongTermDebtCurrent")
    portion = table.get("LongTermDebtAndCapitalLeaseObligationsCurrent", due)
    long = table.get("LongTermDebtAndCapitalLeaseObligations")
    if "FinanceLeaseLiability" in tags and "LongTermDebt" in tags and due is not None:
        if name in _IN_DEBT:
            return _IN_DEBT[name][0]
        if name == "long_term_borrowings":
            return "debt_and_leases"

    if (
        name == "current_maturities"
        and label.startswith("total current ")
        and BORROWING_TOTAL.fullmatch(label.removeprefix("total current "))
    ):
        return "debt_current"
    if name == "short_term_borrowings":
        if label == "total debt":
            return "total_debt"
        if "CommercialPaper" in tags and label.startswith("bank "):
            return "short_term_bank_loans"
        return "short_term_total" if label == "total" else name
    short = table.get("ShortTermBorrowings", table.get("CommercialPaper"))
    later = table.get("LongTermDebtNoncurrent")
    if name == "total_debt":
        if (
            label == "opening balance"
            or label.startswith("balance ")
            and due is None
            and later is None
        ):
            return None
        if "including interest" in label:
            return None
        if long is None and "LongTermDebtAndCapitalLeaseObligationsCurrent" in table:
            long = later
        if long is not None and short is None and "DebtCurrent" not in table:
            return "debt_and_leases" if reconciles(value, long, portion) else None
        if label in ("", "total", "long term debt", "ending balance") and reconciles(
            value, later, due
        ):
            return "debt_and_leases"
        if label == "long term debt":
            return "debt_and_leases" if due is None else "noncurrent_debt_with_leases"
        if label.startswith(_TERM_TOTAL) and "short term" not in label:
            return "debt_and_leases"
        if label == "total" and (
            "DebtCurrent" not in tags or later is None and long is None
        ):
            return None
        return name

    total = table.get(BALANCE_TAGS["total_debt"])
    if name == "current_maturities" and reconciles(total, short, value, long):
        return "current_maturities_with_leases"
    term = table.get("LongTermDebt")
    combined = table.get(BALANCE_TAGS["debt_and_leases"])
    if name == "debt_current" and long is not None:
        leases = table.get("FinanceLeaseLiability")
        if any(reconciles(x, value, long) for x in (total, combined)) or (
            leases is not None and reconciles(term, value + long, -leases)
        ):
            return "combined_current"
    if name == "long_term_borrowings" and (
        label in {"total debt net", "total carrying value of debt"}
        or later is None
        and label in {"total debt", "total debt net of debt issuance costs"}
    ):
        return "total_borrowings"
    if name == "debt_noncurrent" and label == "total debt":
        if due is None:
            return "long_term_borrowings"
        if any(reconciles(value, due, x) for x in (term, combined)):
            return "total_borrowings"
        return None
    if name in _NONCURRENT and reconciles(later, value, due) and later >= value:
        return "debt_noncurrent"
    return name


def _in_note(node):
    notes = node.iterancestors(_IX + "nonNumeric", _IX + "continuation")
    return next(notes, None) is not None


SALES_LINE = re.compile(
    r"(?:[\w. &-]+ )?(?:revenues?|sales)|revenues? from [\w &-]+|rental income"
)
EXPENSE_LINE = re.compile(r"\b(?:costs?|expenses?|depreciation|depletion)\b")
NET_SALES = r"(?:total )?(?:net )?(?:sales|revenues?)(?: from continuing operations| to third parties)?|revenues? from sales|sales and other operating revenues"
WITH_OTHER_INCOME = ("and other income", "and other operating income")
ACTIVITY_RESULT = re.compile(
    r"(?!(?:other|non|net|adjusted|total) )\w+ operating (?:earnings|income|profit|loss)"
    r"|(?:earnings|income|profit|loss) from (?!continuing |discontinued |unconsolidated )\w+ operations?"
)


def _only_sales(node, label):
    if not SALES_LINE.fullmatch(label) or EXPENSE_LINE.search(label):
        return False
    row = next(node.iterancestors("{*}tr"), None)
    if row is None:
        return False
    for before in row.itersiblings(preceding=True):
        if next(before.iter(_IX + "nonFraction"), None) is not None:
            return False
    for after in row.itersiblings():
        if text := "".join(after.itertext()).strip():
            return bool(EXPENSE_LINE.search(text.lower()))
    return False


_MEMBER_FIELD = {
    "noncontrolling_equity": "consolidated_equity",
    "subsequent": "stock_split_ratio",
    **dict.fromkeys(_LEASES.values(), "finance_leases"),
    **dict.fromkeys(
        _PARTS["FiniteLivedIntangibleAssetsByMajorClassAxis"].values(),
        "intangible_amortization",
    ),
}


def _narrative_debt(node, name, text):
    if name == "interest_expense":
        return re.match(
            r"interest expense(?:,? primarily | was | totaled ).+ (?:is|was) included in other income\b",
            text,
        )
    number = re.escape("".join(node.itertext()).strip())
    if name == "commercial_paper":
        return re.search(r"outstanding|totaled|borrowings", text) and not re.search(
            rf"(?<![\d.]){number}\s*(?:million|billion)?\s*commercial paper program",
            text,
        )
    amount = re.compile(rf"(?<![\d.]){number}(?!\d)")
    sentence = next(filter(amount.search, text.split(". ")), "")
    return re.search(r"\b(?:debt|borrowings)\b", sentence) and not re.search(
        r"\b(?:guarantees?|(?:net|long[ -]term) (?:debt|borrowings))\b", sentence
    )


_PART_TOTALS = {
    "finance_leases": ("FinanceLeaseLiability",),
    "intangible_amortization": ("DepreciationDepletionAndAmortization", "Depreciation"),
}


def _components(ctx, groups, amounts):
    for field, rows in groups.items():
        values = dict(rows)
        if len(values) != len(rows):
            continue
        if field == "preferred_partner_equity":
            if "PartnersCapital" in amounts:
                yield ctx, field, (1, sum(values.values()))
            continue
        if tags := _PART_TOTALS.get(field):
            if len(values) == 2 and reconciles(
                *(amounts.get(t) for t in tags), *values.values()
            ):
                for name, value in values.items():
                    yield ctx, name, (1, value)
            continue
        if field == "cash_and_equivalents":
            if "Assets" not in amounts:
                continue
        elif (
            "LiabilitiesAndStockholdersEquity" not in amounts
            and not {"Assets", "Liabilities"} <= amounts.keys()
        ):
            continue
        axes = {m.rpartition(":")[0] for m in values}
        if field == "cash_and_equivalents" and len(values) < 2:
            continue
        if axes == {"entity"}:
            if field == "cash_and_equivalents":
                entities = values
                field = "reported_cash_balance"
            else:
                entities = {
                    m.partition("#")[0]
                    for key, batch in groups.items()
                    if key != "cash_and_equivalents"
                    for m, _ in batch
                    if m.startswith("entity:")
                }
                if field == "unclassified_borrowings":
                    if len(entities) < 2:
                        continue
                    field = (
                        "additional_borrowings"
                        if groups.keys() & _SPLIT_DEBT
                        else "total_borrowings"
                    )
            if any(
                re.search("elimination|subtotal|:total|:consolidated$", m)
                for m in entities
            ):
                continue
        elif len(axes) == 1 and next(iter(axes)).startswith("segment:"):
            if any(
                re.search("elimination|consolidated|subtotal|:total", m) for m in values
            ):
                continue
        elif not values.keys() <= {"related_debt", "unrelated_debt"}:
            if len(values) != 2:
                continue
            a, b = sorted(m.rsplit(":", 1)[-1] for m in values)
            if a != "excluding" + b and b != "excluding" + a:
                continue
        yield (
            ctx,
            field,
            (float("inf") if len(values) > 1 else None, sum(values.values())),
        )


def _column_end(node):
    cell = (
        next(node.iterancestors("{*}td", "{*}th"), None)
        if node.tag == _IX + "nonFraction"
        else node
    )
    if cell is None:
        return
    end = 0
    for col in chain([cell], cell.itersiblings(preceding=True)):
        width = col.get("colspan", "1")
        if not width.isdecimal():
            return
        end += int(width)
    return end


_CLOSING_CASH = {"cash_and_equivalents", "cash_including_restricted"}
_CASH_ROWS = {
    *CASH_PARTS,
    *_CLOSING_CASH,
    *CAPEX_LABELS,
    *_CAPEX_PARTS,
    *DA_LABELS,
    "operating_cash_flow",
    "investing_cash_flow",
    "financing_cash_flow",
    "free_cash_flow",
    "exchange_rate_effect",
    "common_dividends_paid",
    "dividends_paid",
    "preferred_dividends_paid",
}
_DASH_ROWS = _DEBT_ROWS | _CASH_ROWS
_DASH_TAGS = {k: name for k, (name, _, _) in _TAGS.items() if name in _DASH_ROWS}
_CASH_DATES = _EARNINGS | _OPERATING_TOTALS | _INVESTING_TOTALS
_DASH_PREFIXES = (
    "Payments",
    "Purchase",
    "Acquisition",
    "CommercialPaper",
    "FinanceLease",
)


def _row_dashes(node, columns, name):
    row = next(node.iterancestors("{*}tr"), ())
    for cell in row:
        if (
            "".join(cell.itertext()).strip() in DASHES
            and next(cell.iter(_IX + "nonFraction"), None) is None
            and (target := columns.get(_column_end(cell)))
        ):
            if name in _CLOSING_CASH:
                if not target.start or "end of" not in next(_labels(row), ""):
                    continue
                target = target._replace(start=None)
            yield target


def share_scale(label, heading):
    if units := re.search(
        r"(?:\bin |\(\s*)(?:thousands?|millions?|ms|['’‘]?000['’]?s?)\b(?! of (?!shares))",
        label,
    ):
        return 6 if "million" in units[0] or units[0].endswith("ms") else 3
    if units := re.search(
        r"(?<!per )\bshares?(?: count| data| amounts?(?: which are)?)? (?:in |\(\s*(?:in )?)(?:thousands?|millions?|['’‘]?000)\b(?! of )|"
        r"\b(?:(?:thousand|million)s?|000['’]?s) (?:of (?:[\w. ]{1,25} and )?)?shares\b",
        heading,
    ):
        return 6 if "million" in units[0] else 3


def _annual_heading(header):
    return re.search(r"\b(?:fiscal years?|years? ended)\b", header) and not re.search(
        r"quarter|months?|weeks?|\b(?:q[1-4]|[1-4]q)\b", header
    )


def _has_statement_tags(rows, required):
    return required <= {
        tag for tag, node, *_ in rows if tag in required and not _in_note(node)
    }


_FLOW_ALIAS = _fields(
    basic_shares=r"WeightedAverageNumberOfShares?(?:Outstanding|Issued)Basic",
    affiliate=r"IncomeLoss.*Affiliate.*",
    revenue=r"RevenueFrom.*",
    parent_net_income=r"ProfitLossAttributableTo.*Parent.*",
    operating_cash_flow=r"CashFlowFromUsedInOperatingActivities|NetCash(?:ProvidedBy|UsedIn)OperatingActivities|CashFlowsFromUsedInOperations",
    free_cash_flow=r".*FreeCashFlow",
    combined_capex=r"CapitalExpenditures.*Investments.*",
    activity_result=r".*Operat.*",
)
_INTEREST_TOTALS = {
    "net interest income",
    "interest income charges",
    "net interest similar income and expenses",
}
_OPERATING_CASH_CAPTION = re.compile(
    r"net cash (?:provided by|used in|flows? from) operating activities(?: note [ivx]+)?"
)
_NET_ISSUED = re.compile(
    r"\bissued,? net of (?:repurchased|treasury) (?:common )?(?:stock|shares)\b"
)

_LONG_TERM = ("long term debt", "long term borrowings")
_LOAN_TAG = re.compile("Debt|Borrow")
_INTANGIBLE_BALANCES = {"goodwill_and_intangibles", "goodwill", "other_intangibles"}
_DEBT_TOTALS = {"total_debt", "debt_and_leases", "unclassified_borrowings"}
_LOAN_ROWS = {
    "other_borrowings",
    "other_secured_financings",
    "classified_loan",
    "other_short_term_borrowings",
}
_LOAN_CAPTIONS = LOAN_PARTS | {"captioned_loan"}
_COMBINED_ROWS = _LOAN_CAPTIONS | {"combined_current", "unclassified_borrowings"}
_BORROWINGS = _DEBT_ROWS | _LOAN_ROWS | _COMBINED_ROWS
_LEASE_LABEL = re.compile("(?:finance|capital) lease")


class _Reader:
    def __init__(self, lease_locations):
        self.foreign_revenue = False
        self.leases = defaultdict(dict)
        self.lease_locations = lease_locations
        self.net_tables = set()
        self.pending = defaultdict(set)
        self.texts = {}
        self.headings = {}
        self.da_headings = {}
        self.asset_charges = defaultdict(dict)

    def heading(self, table):
        if table not in self.headings:
            labels = []
            for row in table.iter("{*}tr"):
                if next(row.iter(_IX + "nonFraction"), None) is not None:
                    labels.extend(_labels(row))
                    break
                labels.extend(row.itertext())
            self.headings[table] = " ".join(" ".join(labels).lower().split())
        return self.headings[table]

    def caption(self, node):
        row = next(node.iterancestors("{*}tr"), ())
        if len(row) and next(node.iterancestors("{*}td", "{*}th"), None) is row[0]:
            return ""
        if row not in self.texts:
            self.texts[row] = next(_labels(row), "")
        return self.texts[row]

    def prose(self, node, *containers):
        block = next(node.iterancestors(*(containers or ("{*}p", "{*}div"))), node)
        if block not in self.texts:
            self.texts[block] = " ".join("".join(block.itertext()).lower().split())
        return self.texts[block]

    def share_scale(self, node, table):
        row = next(node.iterancestors("{*}tr"), ())
        label = "".join(row[0].itertext()).lower() if len(row) else ""
        if label.strip() in {"basic", "diluted"}:
            above = row.getprevious()
            if above is not None and next(_labels(above), "") == "basic":
                above = above.getprevious()
            if above is not None and "shares" in (
                heading := "".join(above.itertext()).lower()
            ):
                label = heading
        return share_scale(label, self.heading(table))

    def flow_alias(self, tag, node):
        lower = tag.lower()
        if alias := _ALTERNATIVES.get(lower):
            return alias
        if bank := _BANK_COMPONENTS.get(lower.rstrip("0123456789")):
            return bank, 1, "money"
        field = _FLOW_ALIAS(tag)
        if field == "revenue":
            return field, _SALES_COMPONENT, "money"
        if field == "combined_capex":
            if not _NON_CAPEX.search(lower):
                return field, 0, "money"
        elif field:
            label = self.caption(node)
            if field == "basic_shares" and "basic" in label:
                return field, 1, "shares"
            if (
                field == "affiliate"
                and label.endswith(("from affiliates", "from operating affiliates"))
                and not _in_note(node)
            ):
                if "before income tax" in label:
                    return "pretax_before_affiliates", 1, "money"
                if "EquityMethod" in tag:
                    return "equity_method_income", 1, "money"
            if (
                field == "operating_cash_flow"
                and label.endswith("operating activities")
                and (
                    tag != "CashFlowsFromUsedInOperations"
                    or re.fullmatch(
                        r"(?:net cash|cash flows?) (?:provided by|used in) operating activities",
                        label,
                    )
                )
            ):
                return field, 1, "money"
            if field == "parent_net_income" and re.fullmatch(
                r"(?:equity )?owners of (?:the )?(?:company|parent)", label
            ):
                return field, 1, "money"
            if field == "free_cash_flow" and label == "free cash flow":
                return field, 1, "money"
            if (
                field == "activity_result"
                and ACTIVITY_RESULT.fullmatch(label)
                and not _in_note(node)
            ):
                return field, _ADJUSTED, "money"
        return None, 0, None

    def statement_field(self, fields, tag, node):
        if rule := fields.get(tag):
            if isinstance(rule, str):
                return rule
            if re.fullmatch(rule[1], self.caption(node)):
                return rule[0]

    def balances(self, ctx, table, rows, amounts):
        tags = amounts.keys()
        primary = _BALANCE <= tags
        balance = primary or bool(tags & _BALANCE and tags & _LIABILITIES)
        if not balance and table is not None and tags & {"Assets", "Liabilities"}:
            balance = not _in_note(table)
        liabilities = "Assets" not in tags
        first = None
        if balance and "LiabilitiesCurrent" in tags:
            first = next(t for t in tags if t in _LIABILITY_TOTALS)
        current = first == "LiabilitiesCurrent" if first else None
        separate = (
            balance
            and not first
            and any(
                _LOAN_TAG.search(tag) and self.caption(n).startswith(_LONG_TERM)
                for tag, n, *_ in rows
            )
        )
        before_costs = not primary and any(amounts.get(t) for t in _ISSUANCE_COSTS)
        fair_value = not balance and any("FairValueDisclosure" in t for t in tags)
        parts = defaultdict(dict)
        for tag, node, name, rank, value in rows:
            if tag == "Assets":
                liabilities = True
            if tag == first:
                current = first == "LiabilitiesNoncurrent"
            if tag in _ISSUANCE_COSTS:
                before_costs = False
                continue
            override = balance and self.statement_field(_BALANCE_ROWS, tag, node)
            if override:
                name, rank = override, 0
            elif name in _INTANGIBLE_BALANCES:
                if self.caption(node).partition(" ")[0] in {"cost", "gross"}:
                    continue
            elif name in {"cash", "cash_equivalents"}:
                if not balance or self.caption(node) not in {
                    "",
                    name.replace("_", " "),
                }:
                    continue
            elif name == "issued_shares":
                if tag == "SharesIssued" and "treasury_shares" not in tags:
                    continue
                if balance and table in self.net_tables:
                    name = "common_shares"
            elif name == "common_stock_column" and ctx in self.net_periods:
                name = "common_shares"
            elif name in _LEASES and any(
                map(_other_liabilities, self.leases[ctx, name])
            ):
                name = _LEASES[name]
            if not name or name in FLOW_FIELDS:
                continue
            if name not in _BORROWINGS:
                yield ctx, name, (rank, value)
                continue

            label = self.caption(node)
            if name in _DEBT_FIELDS and not override:
                if fair_value or before_costs and name in _DEBT_TOTALS:
                    continue
                if (
                    name in {"total_debt", "unclassified_borrowings"}
                    and "net debt" in label
                ):
                    continue
                if (
                    name == "total_debt"
                    and not label
                    and table is not None
                    and "credit facilit" in self.heading(table)
                ):
                    continue
                if balance:
                    name = _balance_debt(name, label, tags, current)
                else:
                    name = _note_debt(
                        name, label if table is not None else "", value, amounts
                    )
                if not name:
                    continue
            if primary and name in _DEBT_BALANCES:
                rank = -1
            if name == "borrowings_with_leases":
                if not (balance and liabilities):
                    continue
                name = _combined_debt(label, current)
            if name == "captioned_loan" and current and label.startswith("long term "):
                name = "classified_loan"
            part = name in _LOAN_ROWS or current is not None and name in LOAN_PARTS
            if part:
                if not balance or not liabilities and tag not in _ISSUED_DEBT:
                    continue
                if tag.startswith("instrument:") and (not primary or not first):
                    continue
                name = _loan_part(name, tag, tags, current, label if current else "")
                if not name:
                    continue
                rank = 1
            elif balance and name in _COMBINED_ROWS and _COMBINED.fullmatch(label):
                name, rank = "debt_current", -1
            elif name in _LOAN_CAPTIONS:
                if balance and (field := _BORROWING_LABELS.get(label)):
                    name = field
                    rank = 1 if field == "short_term_borrowings" else -1
                elif name == "captioned_loan" or not (balance and liabilities):
                    continue
            if balance and name in _IN_DEBT:
                inclusive, lease = _IN_DEBT[name]
                locations = self.leases.get((ctx, lease), {})
                if (
                    label in locations
                    or _includes_leases(label)
                    or _LEASE_LABEL.search(label)
                ):
                    name = inclusive
                    if locations.get(label) and not _other_liabilities(label):
                        self.lease_locations[ctx, lease].add("debt")
                elif name in _DEBT_BALANCES and not label.startswith("total "):
                    part = _BORROWING_LABELS.get(
                        label.removesuffix(" net")
                    ) != name or not any(t.startswith("instrument:") for t in tags)
            if (
                name == "commercial_paper"
                and balance
                and not first
                and not separate
                and not tags & _SHORT_LOANS
            ):
                name = "short_term_borrowings"
            if name == "short_term_borrowings" and (
                not tags & _DUE_TAGS or "and current" in label
            ):
                name = "short_term_total"
            if separate and liabilities and name in LOAN_PARTS:
                name = (
                    "additional_current_debt"
                    if label.startswith("short term ")
                    else "additional_borrowings"
                )
                part = True
            if part:
                parts[name][tag] = rank, value
            else:
                yield ctx, name, (rank, value)
        for name, items in parts.items():
            if (
                name == "current_maturities"
                and len(items) > 1
                and not tags & _SHORT_LOANS
            ):
                name = "debt_current"
            ranks, values = zip(*items.values())
            yield ctx, name, (min(ranks), sum(values))

    def flows(self, ctx, table, rows, amounts):
        tags = amounts.keys()
        cash = bool(tags & _OPERATING_TOTALS and tags & _INVESTING_TOTALS)
        sections = _CASH_SECTIONS <= tags or _CONTINUING_SECTIONS <= tags
        earnings = bool(tags & _EARNINGS)
        operating = "OperatingIncomeLoss" in tags
        tax = bool(tags & {"IncomeTaxExpenseBenefit", "CurrentIncomeTaxExpenseBenefit"})
        bank = {"InterestRevenueExpense", "InterestExpense"} <= tags and (
            tax or earnings or "RevenueFromInterest" in tags and not _in_note(table)
        )
        invest = (
            earnings
            and {"GrossInvestmentIncomeOperating", "NetInvestmentIncome"} <= tags
            and not _in_note(table)
        )
        income = bank or earnings and tax
        main = income or _INCOME <= tags
        sales = (earnings or operating) and bool(tags & _REVENUE_TAGS)
        costs = bool(tags & _COST_TOTALS)
        if (income or sales) and not costs and not _in_note(table):
            self.pending[table].add(ctx)
        fields = _CASH_FLOW_ROWS if cash else _INCOME_ROWS if income else {}
        if table is None and _has_statement_tags(rows, _BANK_TOTALS.keys()):
            fields = _BANK_TOTALS
        caption = self.caption
        before_gross = earnings and "GrossProfit" in tags
        depreciation = {}
        for tag, node, name, rank, value in rows:
            if tag == "GrossProfit":
                before_gross = False
            if rank is None:
                if cash or sections:
                    yield ctx, name, (None, value)
                continue
            if rank == -1:
                if tag in _PURCHASES or tags & _INVESTING_BOUNDARIES:
                    if (
                        name == "productive_asset_purchases"
                        and "cash capital expenditure" in caption(node)
                    ):
                        rank = -2
                    yield ctx, name, (rank, value)
                continue
            if (
                operating
                and not earnings
                and name in {"common_income", "noncontrolling_income"}
                and not _in_note(node)
                and re.fullmatch(
                    r"net(?: (?:income|earnings|loss)){1,2}", caption(node)
                )
            ):
                yield ctx, "consolidated_net_income", (1, value)
                if name == "noncontrolling_income":
                    continue
            if income and tag == "GrossProfit" and caption(node) == "total income":
                yield ctx, "bank_income", (0, value)
            if (
                tag == "InterestRevenueExpense"
                and (bank or income and operating)
                and caption(node) in _INTEREST_TOTALS
            ):
                name = "net_interest_income" if bank else "interest_income_expense_net"
            elif (
                bank
                and tag == "OtherIncome"
                and "FeeAndCommissionIncome" in tags
                and caption(node) == "total other income"
            ):
                name, rank = "noninterest_income", 1
            elif (
                invest
                and tag == "NetInvestmentIncome"
                and caption(node) == "net investment income before income taxes"
            ):
                name = "operating_income"
            elif (
                invest
                and tag == "GrossInvestmentIncomeOperating"
                and caption(node) == "total investment income"
                or (
                    income
                    and operating
                    and tag == "RevenueAndOperatingIncome"
                    and caption(node) == "total operating income"
                    and rows[0][2] == "revenue"
                    and SALES_LINE.fullmatch(caption(rows[0][1]))
                )
            ):
                name, rank = "revenue", _SALES_COMPONENT + 1
            elif (
                bank and name == "operating_income" and caption(node) == "total income"
            ):
                name, rank = "revenue", 0
            elif (
                earnings
                and not (before_gross or operating)
                and tag in {"OperatingExpense", "OperatingExpenses"}
                and (
                    re.fullmatch(OPERATING_EXPENSES, caption(node))
                    or caption(node) == "total expenses"
                    and "NonoperatingIncomeExpense" in tags
                )
            ):
                name = "operating_expenses" if costs else "costs_and_expenses"
            elif tag in _FINANCE_TAGS:
                if not earnings or bank or _in_note(node):
                    continue
                name = _FINANCE_ROW(caption(node).removesuffix(" note"))
                if tag == "FinanceIncomeCost":
                    value = -value
            elif override := self.statement_field(fields, tag, node):
                name, rank = override, 0
                if tag == "InterestExpenseNet":
                    value = -value
                if (
                    name == "da_excluding_intangible_amortization"
                    and "AmortizationOfIntangibleAssets" not in tags
                ):
                    continue
            if name == "activity_result" and operating and sales:
                name = "gross_profit"
            if name not in FLOW_FIELDS:
                continue
            if name == "other_cost_of_revenue" and (
                not income or caption(node) == "other operating expenses"
            ):
                continue
            if (
                name in {"continuing_income", "operating_expenses"}
                and not main
                and table is not None
                and _in_note(node)
                and "continuing" not in caption(node)
            ):
                continue
            if (
                name == "costs_and_expenses"
                and "OperatingLeaseLeaseIncome" in tags
                and re.fullmatch("total (?:property|rental) expenses", caption(node))
            ):
                name = "cost_of_revenue"
                self.pending[table].discard(ctx)
            if not cash and (
                name == "finance_lease_depreciation"
                or name == "lease_depreciation"
                and table is None
                or name == "intangible_amortization"
                and "Acqui" in tag
            ):
                continue
            if name in DA_LABELS:
                label = caption(node)
                note = _in_note(node)
                if (
                    not cash
                    and "GrossProfit" in tags
                    and any(
                        t == "GrossProfit" and "segment" in caption(n)
                        for t, n, *_ in rows
                    )
                ):
                    continue
                if (
                    table is None
                    and note
                    and tag == "DepreciationDepletionAndAmortization"
                ):
                    label = self.prose(node)
                    subject = re.split(
                        r" (?:was|were|for the|totaled|amounted)\b", label, 1
                    )[0]
                    if _DA_ROW(subject) != name:
                        continue
                if (
                    name == "cash_flow_da"
                    and table is not None
                    and label in {"", "total", "consolidated"}
                ):
                    if table not in self.da_headings:
                        self.da_headings[table] = _da_heading(table)
                    label = self.da_headings[table] or label
                    name = _DA_ROW(label) or name
                if re.search("impairment|exceptional", label):
                    continue
                if "accretion" not in label and not label.startswith("net "):
                    value = abs(value)
                adjusted = rank == _ADJUSTED
                rank = 0 if cash else 1 if main and not note else 2
                if name == "cash_flow_da":
                    standard = tag == "DepreciationAndAmortization"
                    explicit = "depreciation" in label and re.search(
                        "amorti[sz]ation", label
                    )
                    unlabelled = (
                        not label
                        and tag == "DepreciationDepletionAndAmortization"
                        and (cash or table is None)
                    )
                    if "exclu" in label or not (
                        standard and "depletion" not in label or explicit or unlabelled
                    ):
                        continue
                    other = (
                        tag == "OtherDepreciationAndAmortization"
                        or "other amortization" in label
                    )
                    if (
                        re.search("Excluding(?:AmortizationOf)?Intangible", tag)
                        or cash
                        and other
                        and any(r[2] == "intangible_amortization" for r in rows)
                    ):
                        name = "da_excluding_intangible_amortization"
                    else:
                        if main and standard and _COST_DA in amounts:
                            value += abs(amounts[_COST_DA])
                        if (
                            table is None
                            and note
                            and not (
                                label
                                and any(
                                    "DepreciationAndAmortization"
                                    in parent.get("name", "")
                                    for parent in node.iterancestors(_IX + "nonNumeric")
                                )
                            )
                        ):
                            name = "note_da"
                        rank = _da_quality(label), adjusted, rank, tag == _COST_DA
            elif name in _RANKED:
                if name == "cost_of_revenue" and table is None and _in_note(node):
                    continue
                rank = rank == _ADJUSTED, not (cash or main) or _in_note(node), rank
            elif name == "revenue":
                label = caption(node)
                note = _in_note(node)
                if tag == "Revenues" and (
                    _TAX_EQUIVALENT in tags
                    or re.search(
                        r"\b(?:non ?interest|f?te|taxable equivalent)\b", label
                    )
                ):
                    continue
                if note and re.fullmatch("(?:total )?other revenues?", label):
                    continue
                if rank == _SALES_COMPONENT or tag == "OperatingLeaseLeaseIncome":
                    if note or not (earnings or sales):
                        continue
                    if not (re.fullmatch(NET_SALES, label) or _only_sales(node, label)):
                        continue
                    if "Revenues" not in tags and "Before" not in tag:
                        rank = _TAGS["Revenues"][1]
                other = label.endswith(WITH_OTHER_INCOME)
                rank = rank == _ADJUSTED, not main, note, other, rank
                if (
                    tag.startswith("RevenueFromContractWithCustomer")
                    or note
                    and label == "total consolidated"
                ):
                    name = "activity_revenue"
            elif name in CAPEX_LABELS and name != "net_capex":
                label = caption(node)
                if _in_note(node):
                    text = self.prose(node, "{*}table")
                    if (
                        "assets acquired" in text
                        or "liabilities assumed" in text
                        or label == "total"
                        and str(ctx.end.year) not in text
                    ):
                        continue
                if re.search(
                    "securities|business acquisition|acquisitions from|non ?cash", label
                ):
                    continue
                if re.search("net of (?:sales|proceeds)|purchase and sale", label):
                    name = "net_capex"
            elif (
                name == "continuing_operating_cash_flow"
                and sections
                and _OPERATING_CASH_CAPTION.fullmatch(caption(node))
            ):
                yield ctx, "captioned_operating_cash_flow", (rank, value)
            elif name == "equity_method_income" and (
                not income
                or tag == FLOW_TAGS[name]
                and (
                    FLOW_TAGS["pretax_before_affiliates"] not in tags
                    or "equity" not in caption(node)
                )
            ):
                continue
            elif name == "interest_income_expense_net":
                label = caption(node)
                if label == "interest income":
                    name, rank = "interest_income", 3
                elif (
                    "net interest revenue" in label
                    and not tags & {"InterestExpenseOperating", "NoninterestIncome"}
                    or "interest margin" in label
                    and not income
                    or "other" in label
                    and "debt" not in label
                ):
                    continue
                elif main and not _in_note(node):
                    rank = -1
            elif name == "interest_expense":
                label = caption(node)
                if before_gross or invest:
                    name = "operating_interest_expense"
                elif (
                    tag == "InterestAndDebtExpense"
                    or tag == "InterestExpenseDebt"
                    and table is not None
                ) and (cash or not earnings or not _INTEREST_EXPENSE.fullmatch(label)):
                    continue
                elif re.fullmatch(
                    r"interest (?:and debt )?expense net(?: [a-z])?", label
                ):
                    name, rank, value = "interest_income_expense_net", -1, -value
            elif (
                tag == "InvestmentIncomeNonoperating"
                and caption(node) != "interest income"
            ):
                continue
            if name in DEPRECIATION_PARTS:
                if (
                    ctx.end in self.split_assets
                    and tag.removeprefix("Depreciation") in _ASSET_CLASSES
                    and _in_note(node)
                ):
                    self.asset_charges[ctx].setdefault(name, value)
                else:
                    depreciation.setdefault(name, (rank, value))
            else:
                yield ctx, name, (rank, value)
        if "equipment_depreciation" in depreciation:
            ranks, values = zip(*depreciation.values())
            yield ctx, "depreciation", (min(ranks), sum(values))

    def rows(self, doc, contexts, cover, units, period):
        columns = {}
        investing = set()
        annual = cover.annual
        caption = self.caption
        for node in doc.iter(_IX + "nonFraction"):
            ctx = contexts.get(node.get("contextRef"))
            if not ctx or ctx.cik != cover.cik or ctx.member in _PRODUCT_COSTS:
                continue
            prefix, _, tag = node.get("name", "").partition(":")
            member = ctx.member
            dash = None
            if tag != FLOW_TAGS["stock_split_ratio"]:
                if ctx.end > cover.end or member == "subsequent":
                    continue
                if (
                    period
                    and tag not in _ISSUED
                    and (
                        ctx.end != period.end
                        or not annual
                        and ctx.start not in (None, period.start)
                    )
                ):
                    if (
                        member
                        or not columns
                        or not (
                            tag in _DASH_TAGS
                            or _BORROWING_TAG.search(tag)
                            or tag.startswith(_DASH_PREFIXES)
                        )
                    ):
                        continue
                    dates = columns.get(next(node.iterancestors("{*}table"), None))
                    if not dates or not (
                        dash := next(
                            _row_dashes(node, dates, _DASH_TAGS.get(tag)), None
                        )
                    ):
                        continue

            namespace = (
                node.nsmap.get(prefix, "")
                if tag in _TAGS or tag in _IFRS_EQUIVALENTS
                else ""
            )
            if tag in _IFRS_EQUIVALENTS and namespace.startswith(_IFRS):
                if tag == "WeightedAverageShares" and member == "common_shares":
                    member = ""
                if (
                    tag == "NumberOfSharesIssued"
                    and _in_note(node)
                    and "share capital" not in self.prose(node, "{*}td", "{*}p")
                ):
                    continue
                if tag == "Borrowings":
                    scope = " ".join(
                        n.get("name", "")
                        for n in node.iterancestors(_IX + "nonNumeric")
                    )
                    if (
                        re.search("Maturities|Subordinated", scope)
                        or (
                            "MaturityAnalysis" in scope
                            and "carrying" not in caption(node)
                        )
                        or ("Deposits" in scope and caption(node) == "borrowings")
                    ):
                        continue
                tag = _IFRS_EQUIVALENTS[tag]
                if tag == "ShortTermBorrowings" and caption(node) in {
                    "current borrowings",
                    "current liabilities",
                }:
                    tag = "DebtCurrent"
            name, rank, unit = _TAGS.get(tag, (None, 0, None))
            actual = units.get(node.get("unitRef"))
            if not actual:
                if ctx == cover and (
                    name == "revenue" or tag.lower() in _REVENUE_ALIASES
                ):
                    self.foreign_revenue = True
                continue
            if tag == "EntityCommonStockSharesOutstanding":
                if ctx.end != cover.end or not namespace.startswith(_DEI):
                    continue
            elif (
                unit
                and not namespace.startswith(_STANDARD)
                and not (member.startswith("segment:") and name in _SPLIT_DEBT)
            ):
                name = None
                if tag not in _EXTENSIONS:
                    unit = None

            if ctx.start and (not member or member in CASH_PARTS):
                if ctx.member:
                    ctx = ctx._replace(member="")
                if not unit:
                    name, rank, unit = self.flow_alias(tag, node)
                    if name == "operating_cash_flow":
                        tag = FLOW_TAGS[name]
                if tag in _OPERATING_TOTALS:
                    investing.add(ctx)
                elif tag in _INVESTING_TOTALS:
                    investing.discard(ctx)
                elif (dash or ctx) in investing and (
                    spending := _capital_spending(tag, caption(node), name)
                ):
                    name, rank, unit = spending, -1, "money"
                elif name == "construction_in_progress" and _in_note(node):
                    continue
                elif name in DA_LABELS or not name and _DA_TAG.search(tag):
                    match = _DA_ROW(caption(node).removesuffix(" note"))
                    if (
                        match
                        and match != name
                        and name != "lease_depreciation"
                        and (name or not _in_note(node))
                    ):
                        name, rank, unit = match, 0, "money"
                if (
                    member
                    and name != member
                    and not (
                        member == "continuing_operating_cash_flow"
                        and (tag in _CONTINUING_SECTIONS or rank == -1)
                    )
                ):
                    continue
                member = ""
            elif member.startswith("capex:"):
                if (
                    ctx._replace(member="") not in investing
                    or not (tag in _PURCHASES or _SPENDING_PART.fullmatch(tag))
                    or re.search(r"acquisition|noncash|notyetpaid|elimination", member)
                ):
                    continue
                category = (
                    caption(node).removesuffix(" note").replace(" ", "")
                    if member == "capex:"
                    else member[6:] + ":" + tag.lower()
                )
                if not category:
                    continue
                name, rank, unit, member = "capex:" + category, -1, "money", ""
            elif member.startswith("instrument:"):
                if not _CLASSIFIED_LOAN.fullmatch(tag) and not (
                    _BORROWING_TAG.search(tag) and LOAN_ROW.fullmatch(caption(node))
                ):
                    continue
                tag, member = member, ""
                name, rank, unit = "classified_loan", 1, "money"
            elif member == "accumulated_da":
                if not ctx.start:
                    continue
                label = caption(node).removesuffix(" note")
                if name in DEPRECIATION_PARTS or name == "depreciation":
                    if "depreciation" not in label or re.search(
                        "depletion|amorti[sz]ation", label
                    ):
                        continue
                elif name != "intangible_amortization":
                    if (
                        not _DA_TAG.search(tag)
                        or _DA_ROW(label) != "intangible_amortization"
                    ):
                        continue
                    name, rank, unit = "intangible_amortization", 0, "money"
                member = ""
            elif member == "other_borrowings":
                if ctx.start or not tag.startswith("FinancialLiabilitiesAt"):
                    continue
                name, rank, unit, member = member, 0, "money", ""
            elif not member and tag == "NumberOfTreasurySharesOutstanding":
                name, rank, unit = "treasury_shares", 1, "shares"
            elif (
                not unit
                and member.startswith("entity:")
                and tag.endswith(("LoanObligations", "Borrowings"))
                and re.fullmatch(
                    r"(?:\w+ )?(?:loan obligations|borrowings)(?: at fair value)?",
                    caption(node),
                )
            ):
                member += "#" + tag
                name, rank, unit = "unclassified_borrowings", 0, "money"
            elif (
                not unit
                and member in ("", "related_debt")
                and _BORROWING_TAG.search(tag)
            ):
                if tag.lower().endswith("repaymentsofprincipalinnexttwelvemonths"):
                    tag, unit = _PRINCIPAL_SCHEDULE, "money"
                elif (
                    tag in _ISSUED_DEBT
                    and node.nsmap.get(prefix, "").startswith(_IFRS)
                    or _DEBT_AT_COST_OR_FAIR_VALUE.fullmatch(tag)
                ):
                    name = "other_borrowings"
                elif _SECURED_FUNDING.fullmatch(tag):
                    name = "other_secured_financings"
                else:
                    name = _borrowing_field(caption(node), tag)
                if name:
                    rank, unit = 0, "money"
                    if name == "other_borrowings":
                        member = ""
            if actual != unit or not (namespace or node.nsmap.get(prefix)):
                continue
            if tag == "NumberOfSharesOutstanding":
                if _in_note(node) and (
                    not re.search(
                        r"outstanding|balance|end of|^as of |^total shares$",
                        caption(node),
                    )
                    or not member
                    and (
                        ctx.end != cover.end
                        or "preferred" in self.prose(node, "{*}table")
                    )
                ):
                    continue
                if member == "common_shares":
                    member, rank = "", 1
            if name == "stock_split_ratio":
                if member not in {"", "subsequent"} or ctx.end < cover.start:
                    continue
                if ctx.start and ctx.start.replace(day=1) != ctx.end.replace(day=1):
                    continue
                if (member or ctx.end > cover.end) and not re.search(
                    r"retro(?:actively|spectively) adjusted", self.prose(node)
                ):
                    continue
                if (ratio := _number(node)) and ratio > 0:
                    yield ctx._replace(member=""), None, "", (tag, node, name, 0, ratio)
                continue
            table = next(node.iterancestors("{*}table"), None)
            if member:
                if member in _SHARE_COLUMNS:
                    if (
                        unit != "shares"
                        or ctx.start
                        or ctx.end != cover.end
                        or table is None
                    ):
                        continue
                    if member == "common_shares" and tag in _ISSUED:
                        name = "issued_shares"
                    elif name != member and tag != "SharesOutstanding":
                        continue
                    elif member == "treasury_shares":
                        tag = name = member
                    else:
                        name = "common_stock_column"
                    member, rank = "", 2
                elif member in {
                    "basic_shares",
                    "pooled_common_shares",
                    "intangible_amortization",
                }:
                    if name != member:
                        continue
                    member = ""
                elif member == "share_class":
                    if tag != "EntityCommonStockSharesOutstanding" or not re.search(
                        r"\bsum of\b.*\bclass\b.*\bclass\b", self.prose(node)
                    ):
                        continue
                    member = ""
                elif member.startswith("preferred:"):
                    if (
                        tag != "LimitedPartnersCapitalAccount"
                        or not namespace.startswith(_GAAP)
                    ):
                        continue
                    name = "preferred_partner_equity"
                elif (
                    member.startswith("segment:ProductOrServiceAxis:")
                    and name == "revenue"
                    and re.fullmatch(
                        "total (?:net )?(?:revenues?|sales)", caption(node)
                    )
                ):
                    member, rank = "", _SALES_COMPONENT
                elif (
                    name in {"total_assets", "total_liabilities"}
                    and member.startswith("segment:")
                    and member.endswith("segments")
                    and not _in_note(node)
                    and caption(node) == name.replace("_", " ")
                ):
                    member, rank = "", 2
                elif (
                    name == "cost_of_revenue"
                    and ctx.start
                    and member.startswith(("cost:", "segment:ProductOrServiceAxis:"))
                ):
                    if table is not None or _in_note(node):
                        continue
                elif member.startswith("entity:") and name == "long_term_borrowings":
                    name = (
                        "debt_noncurrent"
                        if caption(node) == "long term debt"
                        else "unclassified_borrowings"
                    )
                elif member.startswith("excluding") and ctx.start:
                    if name != "interest_expense" or not caption(node).replace(
                        " ", ""
                    ).endswith(member):
                        continue
                    tag, name, member = "InterestExpenseOther", None, ""
                elif member.startswith(_DEBT_MEMBERS + ("entity:",)):
                    if (
                        ctx.start
                        or name not in _SPLIT_DEBT
                        and name != "cash_and_equivalents"
                        and not (
                            member.startswith("entity:")
                            and name == "unclassified_borrowings"
                        )
                    ):
                        continue
                elif not name or name != _MEMBER_FIELD.get(member):
                    continue
            if ctx.member:
                ctx = ctx._replace(member="")
            scale = (
                self.share_scale(node, table)
                if unit == "shares" and table is not None
                else None
            )
            value = _number(node, scale)
            if value is None:
                continue
            if rank == -1 or name in CAPEX_LABELS or tag == "treasury_shares":
                value = abs(value)
            if member or tag in _ASSET_CLASSES:
                yield ctx, table, member, (tag, node, name, rank, value)
                continue
            if table is not None:
                if (tag == "Assets" or tag in _CASH_DATES) and (
                    col := _column_end(node)
                ):
                    columns.setdefault(table, {})[col] = ctx
                if name in _DASH_ROWS or rank == -1:
                    if dash:
                        ctx, rank, value = dash, None if ctx.start else 2, Decimal(0)
                    elif not period and table in columns:
                        for target in _row_dashes(node, columns[table], name):
                            if target != ctx:
                                zero = (
                                    tag,
                                    node,
                                    name,
                                    None if ctx.start else 2,
                                    Decimal(0),
                                )
                                yield target, table, "", zero
                elif dash:
                    continue
                if (
                    name == "issued_shares"
                    and not ctx.start
                    and _NET_ISSUED.search(self.prose(node, "{*}td"))
                ):
                    self.net_tables.add(table)
            elif tag in _NARRATIVE and not _narrative_debt(
                node, name, self.prose(node)
            ):
                continue
            yield ctx, table, "", (tag, node, name, rank, value)

    def amounts(self, doc, contexts, cover, units, period):
        statements = defaultdict(list)
        costs = defaultdict(dict)
        assets = defaultdict(set)
        components = defaultdict(lambda: defaultdict(list))
        for ctx, table, member, row in self.rows(doc, contexts, cover, units, period):
            tag, node, name, _, value = row
            if name == "stock_split_ratio":
                yield ctx, name, (0, value)
                continue
            if tag in _ASSET_CLASSES:
                if table is not None and not _in_note(node):
                    assets[ctx, table].add(tag)
                continue
            if member:
                if bool(ctx.start) != (name in FLOW_FIELDS):
                    continue
                if name == "cost_of_revenue":
                    product, _, status = member.rsplit(":", 1)[1].partition("#")
                    costs[ctx, product].setdefault(status, abs(value))
                elif member == "noncontrolling_equity":
                    yield ctx, member, (1, value)
                elif table is not None:
                    components[ctx, table][name].append((member, value))
                continue
            if name in _LEASES:
                labels = self.leases[ctx, name]
                for label in _labels(next(node.iterancestors("{*}tr"), ())):
                    if not re.search("debt|borrowings|liabilities", label):
                        continue
                    label = re.sub(r" (?:non )?current$", "", label)
                    labels[label] = value or labels.get(label)
                    if not value:
                        continue
                    if _other_liabilities(label):
                        self.lease_locations[ctx, name].add("other")
                    elif (
                        re.sub(r"^finance leases? | note$", "", label)
                        in _LEASE_DEBT_LABELS[name]
                    ):
                        self.lease_locations[ctx, name].add("debt")
            statements[ctx, table].append(row)

        if cover.annual:
            for ctx, table in list(statements):
                if not (
                    ctx.start
                    and quarter_span(ctx.start, ctx.end)
                    and table is not None
                    and _annual_heading(self.heading(table))
                ):
                    continue
                rows = statements.pop((ctx, table))
                matches = [
                    group
                    for (year, source), group in statements.items()
                    if source is table and year.end == ctx.end and year.annual
                ]
                if len(matches) == 1:
                    yearly = matches[0]
                    columns = {_column_end(r[1]) for r in yearly} - {None}
                    yearly.extend(r for r in rows if _column_end(r[1]) in columns)
        self.split_assets = {
            ctx.end
            for (ctx, table), classes in assets.items()
            if classes == _ASSET_CLASSES
            and _BALANCE <= {row[0] for row in statements.get((ctx, table), ())}
        }
        self.net_periods = {
            ctx
            for (ctx, table), rows in statements.items()
            if table in self.net_tables and _BALANCE <= {row[0] for row in rows}
        }
        for (ctx, table), rows in statements.items():
            if (
                table is not None
                and ctx.start
                and ctx.end.year < cover.end.year - 1
                and not cover.annual
            ):
                years = set(re.findall(r"\b20\d\d\b", self.heading(table)))
                if len(years) > 1 and str(ctx.end.year) not in years:
                    continue
            if table is None and not ctx.start and _has_statement_tags(rows, _BALANCE):
                statement, notes = [], []
                for row in rows:
                    (notes if _in_note(row[1]) else statement).append(row)
                yield from self.balances(
                    ctx, doc, statement, {t: v for t, _, _, _, v in statement}
                )
                rows = notes
            amounts = {t: v for t, _, _, _, v in rows} if table is not None else {}
            if groups := components.get((ctx, table)):
                yield from _components(ctx, groups, amounts)
            select = self.flows if ctx.start else self.balances
            yield from select(ctx, table, rows, amounts)

        for (ctx, product), parts in costs.items():
            yield (
                ctx,
                "direct_cost:" + product,
                (0, parts[""] if "" in parts else sum(parts.values())),
            )
        for ctx, charges in self.asset_charges.items():
            if "equipment_depreciation" in charges:
                yield ctx, "depreciation", (2, sum(charges.values()))
        for table, periods in self.pending.items():
            if periods:
                yield from _activity_costs(
                    table, contexts, units, self.caption, periods
                )


_QUARTER_FIELDS = {
    "gross profit": "gross_profit",
    "operating income": "operating_income",
    "net income (loss)": "consolidated_net_income",
    "interest expense, net": "interest_income_expense_net",
    "income tax benefit": "income_tax",
    "income from continuing operations": "continuing_income",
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


def _quarter_table(table, quarters, annual):
    tagged = False
    for node in chain(table.iterancestors(), table.iter()):
        if node.tag == _IX + "nonFraction":
            tagged = True
        if node.get("hidden") is not None:
            return {}
        if (
            _HIDDEN.search("".join(node.get("style", "").lower().split()))
            and "".join(node.itertext()).strip()
        ):
            return {}
    rows = []
    for tr in table.iter("{*}tr"):
        if any(c.get("rowspan", "1") != "1" for c in tr):
            return {}
        cells = [" ".join("".join(c.itertext()).lower().split()) for c in tr]
        if row := [c for c in cells if c and c != "$"]:
            rows.append(row)
    if rows and rows[0][-1].endswith("quarterly financial data"):
        rows.pop(0)
    if len(rows) < 4:
        return {}
    year = quarters[0].end.year
    if rows[0][1:2] and rows[0][1].replace(" ", "") == "firstquarter":
        rows.insert(0, ["quarter"])
    years, (unit, *order) = rows[:2]
    if unit == "quarter ended":
        unit, *years = years
    if not re.fullmatch(
        r"\(?(?:in )?millions(?: of dollars)?,? except per[ -](?:common )?share (?:information|amounts|data)\)?",
        unit.removesuffix("(quarterly amounts unaudited)"),
    ):
        return {}
    stacked = years == ["quarter"]
    if stacked:
        if rows[2][0].partition("(")[0] != str(year):
            return {}
    else:
        headers = [y.removesuffix(" quarters") for y in years]
        if headers not in ([str(year)], [str(year), str(year - 1)]):
            return {}
    order = [q.replace(" ", "") for q in order]
    width = 5 if order and order[-1] in ("year", "fullyear") else 4
    if (
        (tagged and width == 4)
        or len(order) != width * len(years)
        or order != order[:width] * len(years)
    ):
        return {}
    labels = [q.removesuffix("quarter") for q in order[:4]]
    forward = labels == ["first", "second", "third", "fourth"] or labels == [
        p.end.strftime("%b-%d").lower() for p in reversed(quarters[:4])
    ]
    if not forward and labels not in (
        ["fourth", "third", "second", "first"],
        ["4thq", "3rdq", "2ndq", "1stq"],
    ):
        return {}
    data = {}
    noncontrolling = any("noncontrolling interests" in row[0] for row in rows)
    offset = 0
    for i, (label, *cells) in enumerate(rows):
        if stacked and not cells and label == str(year - 1):
            offset = 4
            continue
        key = (
            "revenue" if re.fullmatch(NET_SALES, label) else _QUARTER_FIELDS.get(label)
        )
        if key == "parent_net_income" and noncontrolling:
            key = "consolidated_net_income"
        if not key:
            continue
        if len(cells) != len(order):
            return {}
        eps = key.endswith("_eps")
        if eps and rows[i - 1][0] != (
            "earnings" if key == "diluted_eps" else "per common share data"
        ):
            return {}
        pattern = r"-?\d+\.\d{2}" if eps else r"-?(?:\d+|\d{1,3}(?:,\d{3})+)"
        values = []
        for cell in cells:
            text = re.sub(r"^\(([^()]+)\)$", r"-\1", cell)
            if not re.fullmatch(pattern, text):
                return {}
            values.append(Decimal(text.replace(",", "")).scaleb(0 if eps else 6))
        if label == "income tax benefit":
            values = [-v for v in values]
        elif key == "income_tax" and "pretax_income" not in data:
            values = [abs(v) for v in values]
        for index in range(len(years)):
            group = values[index * width : (index + 1) * width]
            pos = offset + 4 * index
            if width == 5:
                total = group.pop()
                known = annual.get(year - pos // 4, {})
                if total != known.get(key):
                    if key not in {
                        "parent_net_income",
                        "consolidated_net_income",
                    } or total != known.get("continuing_income"):
                        continue
                    key = "continuing_income"
            if len(data.get(key, ())) != pos:
                if pos:
                    continue
                return {}
            data.setdefault(key, []).extend(reversed(group) if forward else group)
    return data


def _quarter_summary(doc, cover, resolved):
    headings = doc.xpath(
        "//text()[contains(., 'uarterly') or contains(., 'QUARTERLY')]/parent::*"
        "[not(ancestor-or-self::*[local-name()='a'])]"
    )
    result = {}
    for heading in headings:
        if not re.fullmatch(
            r"Quarterly Results|(?:(?:Selected|Supplemental) )?Quarterly Financial Data(?: \(Unaudited\))?|(?:The )?following tables? presents? (?:summary |selected )?quarterly financial information.*",
            " ".join((heading.text or "").split()),
            re.IGNORECASE,
        ):
            continue
        tables = heading.xpath(
            "ancestor::*[local-name()='table'][1] | following::*[local-name()='table' and normalize-space()][1]"
        )
        if not tables:
            continue
        table = tables[0]
        if len(tables) > 1 and len(table.findall(".//{*}tr")) <= 2:
            table = tables[1]
        annual = {c.end.year: v for c, v in resolved.items() if c.annual}
        quarters = []
        end = cover.end
        for _ in range(8):
            start = quarter_start(end)
            quarters.append(_Context(cover.cik, start, end))
            end = start - timedelta(days=1)
        data = _quarter_table(table, quarters, annual)
        for pos, q in enumerate(quarters[: len(data.get("revenue", ()))]):
            if q in result:
                return {}
            result[q] = {k: v[pos] for k, v in data.items() if pos < len(v)}
    return result


def _read(document, annual_report, currency, view="report", *, period=None):
    currency = currency_code(currency)
    parser = etree.XMLParser(resolve_entities=False, collect_ids=False)
    documents = [etree.fromstring(document, parser)]
    if annual_report is not None:
        documents.append(etree.fromstring(annual_report, parser))
    contexts, units = {}, {}
    headers, issuers = zip(*(_resources(doc, contexts, units) for doc in documents))
    cover, interim_cover = _cover(headers, contexts)
    if annual_report is not None:
        root, attachment = documents
        interim = (cover.end - cover.start).days < 350
        if interim and not interim_cover:
            raise ValueError("Unexpected linked interim report")
        title = root.findtext(".//{*}title", "").strip()
        linked = attachment.findtext(".//{*}title", "").strip()
        paired = (
            title
            and linked
            and (
                re.fullmatch(re.escape(title) + r"_d\d+", linked)
                or title == linked + "_d2"
            )
        )
        if not paired:
            suffix = r"[0-9]{8}" if interim else cover.end.strftime("%Y%m%d")
            shared = set(root.nsmap.values()).intersection(attachment.nsmap.values())
            if not any(re.search(f"/{suffix}$", uri) for uri in shared):
                raise ValueError("Unmatched financial report")
        if issuers[1] - {cover.cik}:
            raise ValueError("Conflicting financial report context")

    if period and (period.cik != cover.cik or period.start > period.end):
        raise ValueError("Invalid issuer or reporting period")
    if view == "current":
        period = cover
    summaries = []
    if (
        view in {"report", "quarter"}
        and cover.annual
        and cover.start.day == (cover.end + timedelta(days=1)).day == 1
        and currency in units.values()
    ):
        summaries = [
            doc
            for doc, raw in zip(documents, (document, annual_report))
            if any(
                x in raw
                for x in (
                    b"Quarterly Financial Data",
                    b"Quarterly Results",
                    b"QUARTERLY FINANCIAL DATA",
                    b"quarterly financial information",
                )
            )
        ]
    multiple_currencies = summaries and any(
        unit[:1].isupper() and unit.partition("/")[0] != currency
        for unit in units.values()
    )
    kinds = {
        currency: "money",
        f"{currency}/shares": "money/shares",
        "shares": "shares",
        "pure": "pure",
    }
    units = {key: kinds.get(unit) for key, unit in units.items()}
    periods = defaultdict(dict)
    splits = {}
    lease_locations = defaultdict(set)
    for doc in documents:
        reader = _Reader(lease_locations)
        for ctx, name, candidate in reader.amounts(
            doc, contexts, cover, units, None if summaries else period
        ):
            if name == "stock_split_ratio":
                ratio = candidate[1]
                if splits.setdefault(ctx.end, ratio) != ratio:
                    raise ValueError("Conflicting stock split ratios")
            else:
                fields = periods[ctx]
                if preferred(candidate[0], fields.get(name)):
                    fields[name] = candidate
        if reader.foreign_revenue:
            summaries.clear()
    for (ctx, _), locations in lease_locations.items():
        if locations == {"other", "debt"}:
            periods[ctx]["conflicting_lease_locations"] = (0, Decimal(1))
    if splits:
        periods[cover]["stock_split_ratio"] = (0, prod(splits.values()))
    resolved = {ctx: _resolve(fields) for ctx, fields in periods.items()}
    if multiple_currencies and "revenue" not in resolved.get(cover, {}):
        summaries.clear()
    for doc in summaries:
        for ctx, facts in _quarter_summary(doc, cover, resolved).items():
            resolved[ctx] = facts | resolved.get(ctx, {})
    if view == "quarter":
        cover = _quarter(cover, resolved)
        if cover is None:
            raise ValueError("No unambiguous reported quarter")
    return cover, resolved, tuple(splits.items())


def _filing(ctx, periods, currency, record=Filing):
    facts = Metrics(periods.get(ctx, {}), currency=currency)
    if ctx.start:
        facts.update(periods.get(_Context(ctx.cik, None, ctx.end), {}))
    start = ctx.start or ctx.end
    return record(ctx.cik, start.isoformat(), ctx.end.isoformat(), facts)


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


def read_report(
    document: bytes, annual_report: bytes | None = None, *, currency: str = "USD"
) -> Report:
    cover, periods, splits = _read(document, annual_report, currency)
    return _report(cover, periods, currency, splits)


def _report(cover, periods, currency, splits=(), *, end_dated=False):
    def supplemental(ctx):
        record = (
            EndDatedQuarter
            if end_dated and quarter_span(ctx.start, ctx.end)
            else Filing
        )
        return _filing(ctx, periods, currency, record)

    opening = _Context(cover.cik, None, cover.start - timedelta(days=1))
    quarter = _quarter(cover, periods)
    prior = sorted(_prior(cover, periods), reverse=True)
    starts = {cover.start, *(ctx.start for ctx in prior)}
    prior.extend(
        ctx
        for ctx in periods
        if ctx.start
        and ctx.end < cover.end
        and (
            quarter_span(ctx.start, ctx.end)
            or ctx.start in starts
            and any(
                abs((ctx.end - ctx.start).days + 1 - days) <= 7 for days in (182, 273)
            )
        )
        and ctx not in prior
    )
    return Report(
        _filing(cover, periods, currency),
        supplemental(quarter) if quarter and quarter != cover else None,
        _filing(opening, periods, currency) if periods.get(opening) else None,
        tuple(supplemental(ctx) for ctx in prior),
        splits,
    )


def read_comparatives(
    document: bytes,
    *,
    quarter: bool = False,
    annual_report: bytes | None = None,
    currency: str = "USD",
) -> tuple[Filing, Filing | None]:
    cover, periods, _ = _read(
        document, annual_report, currency, "quarter" if quarter else "filed"
    )
    prior = max(_prior(cover, periods), default=None)
    if prior and (cover.end - prior.end).days > 373:
        prior = None
    return _filing(cover, periods, currency), _filing(
        prior, periods, currency
    ) if prior else None


def read_filing(
    document: bytes,
    *,
    quarter: bool = False,
    annual_report: bytes | None = None,
    currency: str = "USD",
) -> Filing:
    cover, periods, _ = _read(
        document, annual_report, currency, "quarter" if quarter else "current"
    )
    return _filing(cover, periods, currency)


def read_facts(
    document: bytes,
    *,
    cik: str,
    start: str,
    end: str,
    annual_report: bytes | None = None,
    currency: str = "USD",
) -> Metrics:
    ctx = _Context(cik.zfill(10), date.fromisoformat(start), date.fromisoformat(end))
    view = "report" if quarter_span(ctx.start, ctx.end) else "filed"
    _, periods, _ = _read(document, annual_report, currency, view, period=ctx)
    return _filing(ctx, periods, currency).facts


class Sales(namedtuple("Sales", "revenue cost_of_revenue")):
    currency: str


def read_sales(
    document: bytes,
    *,
    cik: str | None = None,
    start: str | None = None,
    end: str | None = None,
    annual_report: bytes | None = None,
    currency: str = "USD",
) -> Sales:
    if cik is None and start is None and end is None:
        facts = read_filing(
            document, annual_report=annual_report, currency=currency
        ).facts
    elif cik and start and end:
        facts = read_facts(
            document,
            cik=cik,
            start=start,
            end=end,
            annual_report=annual_report,
            currency=currency,
        )
    else:
        raise ValueError("Supply cik, start and end together")
    sales = Sales(facts.get("revenue"), facts.get("cost_of_revenue"))
    sales.currency = facts.currency
    return sales
