import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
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
    "revenue": "RevenuesNetOfInterestExpense RegulatedAndUnregulatedOperatingRevenue Revenues SalesRevenueNet RevenueFromContractWithCustomerExcludingAssessedTax RevenueFromContractWithCustomerIncludingAssessedTax",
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
    "pretax_before_affiliates": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "statutory_tax_rate": "EffectiveIncomeTaxRateReconciliationAtFederalStatutoryIncomeTaxRate IncomeTaxReconciliationIncomeTaxExpenseBenefitAtFederalStatutoryIncomeTaxRate",
    "continuing_income": "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
    "consolidated_net_income": "ProfitLoss",
    "noncontrolling_income": "NetIncomeLossAttributableToNoncontrollingInterest",
    "income_tax": "IncomeTaxExpenseBenefit",
    "interest_income_expense_net": "InterestIncomeExpenseNet",
    "interest_expense": "InterestExpenseNonoperating InterestExpense",
    "interest_income": "InvestmentIncomeInterest InterestIncomeNonoperating",
    "investment_income": "InvestmentIncomeNet",
    "operating_interest_expense": "InterestExpenseOperating",
    "noninterest_income": "NoninterestIncome",
    "cash_flow_da": "DepreciationAndAmortization DepreciationDepletionAndAmortization DepreciationAmortizationAndAccretionNet",
    "depreciation": "Depreciation",
    "finance_lease_depreciation": "FinanceLeaseRightOfUseAssetAmortization",
    "intangible_amortization": "AmortizationOfIntangibleAssets",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "investing_cash_flow": "NetCashProvidedByUsedInInvestingActivities",
    "financing_cash_flow": "NetCashProvidedByUsedInFinancingActivities",
    "ppe_purchases": "PaymentsToAcquirePropertyPlantAndEquipment",
    "productive_asset_purchases": "PaymentsToAcquireProductiveAssets",
    "utility_plant": "PaymentsToAcquireUtilityPlant",
    "nonutility_plant": "PaymentsToAcquireNonutilityPlant",
    "capital_improvements": "PaymentsForCapitalImprovements",
    "construction_in_progress": "PaymentsForConstructionInProcess",
    "stock_split_ratio": "StockholdersEquityNoteStockSplitConversionRatio1",
}
BALANCE_TAGS = {
    "common_shares": "CommonStockSharesOutstanding",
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
    "debt_current": "DebtCurrent",
    "short_term_borrowings": "ShortTermBorrowings NotesAndLoansPayable",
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
_TAGS = {
    tag: (name, rank)
    for name, tags in (FLOW_TAGS | BALANCE_TAGS).items()
    for rank, tag in enumerate(tags.split())
}


def _unit(name):
    if name.endswith("_shares"):
        return "shares"
    if name.endswith(("_eps", "_per_share")):
        return "USD/shares"
    if name in {"statutory_tax_rate", "stock_split_ratio"}:
        return "pure"
    return "USD"


def _concept(node, qname, namespaces):
    prefix, _, tag = (qname or "").strip().partition(":")
    if node.nsmap.get(prefix, "").startswith(namespaces):
        return tag


def _measure(node):
    if node is None:
        return ""
    prefix, _, local = (node.text or "").strip().partition(":")
    namespace = node.nsmap.get(prefix)
    if namespace == "http://www.xbrl.org/2003/iso4217" and local == "USD":
        return local
    if namespace == _X[1:-1] and local in {"shares", "pure"}:
        return local
    return ""


def _resources(root, kind):
    seen = set()
    for node in root.iter(_X + kind):
        key = node.get("id")
        if not key or key in seen:
            raise ValueError(f"Missing or duplicate {kind} ID")
        seen.add(key)
        yield key, node


def _units(root):
    units = {}
    for key, u in _resources(root, "unit"):
        if len(u) != 1:
            continue
        unit = _measure(u.find(_X + "measure"))
        divide = u.find(_X + "divide")
        if (
            divide is not None
            and len(divide) == 2
            and all(len(part) == 1 for part in divide)
        ):
            unit = "/".join(
                _measure(divide.find(f"{_X}{part}/{_X}measure"))
                for part in ("unitNumerator", "unitDenominator")
            )
        units[key] = unit
    return units


def _number(node):
    if node.get(_NIL, "false") not in {"false", "0"} or node.get("sign", "") not in {
        "",
        "-",
    }:
        return None
    fmt = node.get("format", "").split(":")[-1].replace("-", "").lower()
    text = "".join(node.itertext()).strip()
    if fmt == "numwordsen":
        if text.lower() in {"no", "none"}:
            return Decimal(0)
        words = [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
        ]
        if text.lower() not in words:
            return None
        text = str(words.index(text.lower()))
        fmt = ""
    if fmt in {"fixedzero", "zerodash", "numdash"}:
        return Decimal(0) if re.fullmatch(r"[—–‐‑−-]+|0(?:\.0+)?", text) else None
    if fmt not in {"", "numdotdecimal"}:
        return None
    if not re.fullmatch(r"(?:\d{1,3}(?:[,\s]\d{3})+|\d+)(?:\.\d*)?|\.\d+", text):
        return None
    scale = node.get("scale", "0")
    if not re.fullmatch(r"[+-]?\d{1,2}", scale):
        return None
    return Decimal(node.get("sign", "") + re.sub(r"[,\s]", "", text) + "E" + scale)


_PARTS = {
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


class _Context(NamedTuple):
    cik: str
    start: date | None
    end: date
    member: str = ""


def _contexts(root):
    result = {}
    for key, node in _resources(root, "context"):
        segment = node.find(f"{_X}entity/{_X}segment")
        if node.find(_X + "scenario") is not None:
            continue
        member = ""
        if segment is not None:
            if (
                len(segment) != 1
                or segment[0].tag != "{http://xbrl.org/2006/xbrldi}explicitMember"
            ):
                continue
            part = segment[0]
            axis = _concept(part, part.get("dimension"), _GAAP)
            if axis not in _PARTS:
                continue
            member = _PARTS[axis].get(_concept(part, part.text, _GAAP))
            if not member:
                continue
        cik = node.findtext(f"{_X}entity/{_X}identifier", "").strip()
        if not re.fullmatch(r"[0-9]{1,10}", cik):
            continue
        period = node.find(_X + "period")
        if period is None:
            continue
        start = period.findtext(_X + "startDate")
        end = period.findtext(_X + "endDate" if start else _X + "instant")
        if end:
            result[key] = _Context(
                cik.zfill(10),
                date.fromisoformat(start) if start else None,
                date.fromisoformat(end),
                member,
            )
    return result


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
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%m/%d/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("Unrecognized filing end date")


def _cover(root, contexts):
    covers = set()
    issuers = set()
    for node in root.iter(_IX + "nonNumeric"):
        ctx = contexts.get(node.get("contextRef"))
        if ctx is None or ctx.member:
            continue
        name = _concept(node, node.get("name"), _DEI)
        if name == "EntityCentralIndexKey":
            issuers.add("".join(node.itertext()).strip().zfill(10))
        if name != "DocumentPeriodEndDate" or not ctx.start:
            continue
        if ctx.end != _cover_date(node) or ctx.start > ctx.end:
            raise ValueError("Inconsistent filing period")
        covers.add(ctx)
    if len(covers) != 1:
        raise ValueError("Missing or ambiguous filing period")
    cover = covers.pop()
    if issuers - {cover.cik}:
        raise ValueError("Inconsistent filing issuer")
    return cover


def _resolve(candidates):
    result = {}
    for name, values in candidates.items():
        rank, precision, value = min(values)
        if all(
            r != rank
            or x == value
            or (p > precision and abs(x - value) <= Decimal("0.5").scaleb(p))
            for r, p, x in values
        ):
            result[name] = value
    if "noninterest_income" in result:
        if "interest_income_expense_net" in result:
            result["net_interest_income"] = result.pop("interest_income_expense_net")
        if "interest_expense" in result:
            result["operating_interest_expense"] = result.pop("interest_expense")
    return result


_BALANCE = {"Assets", "LiabilitiesAndStockholdersEquity"}
_CASH_FLOW = {
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInInvestingActivities",
}
_TAX_EQUIVALENT = "InterestIncomeExpenseNetTaxableEquivalentBasis"
_STATEMENT_ROWS = {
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
_EXTENSIONS = _STATEMENT_ROWS.keys() | {_TAX_EQUIVALENT}
_RELEVANT = _TAGS.keys() | _BALANCE | _EXTENSIONS


_IN_DEBT = {
    "current_maturities": "current_maturities_with_leases",
    "short_term_borrowings": "combined_current",
    "debt_current": "combined_current",
    "debt_noncurrent": "noncurrent_debt_with_leases",
}


def _labels(node):
    for cell in next(node.iterancestors("{*}tr"), ()):
        if next(cell.iter(_IX + "nonFraction"), None) is None:
            words = re.findall("[a-z]+", "".join(cell.itertext()).lower())
            if words:
                yield " ".join(words)


def _amounts(doc, contexts, cover, units):
    groups = defaultdict(list)
    lease_rows = defaultdict(set)
    parts = defaultdict(list)
    for node in doc.iter(_IX + "nonFraction"):
        ctx = contexts.get(node.get("contextRef"))
        if ctx is None or ctx.cik != cover.cik:
            continue
        prefix, _, tag = node.get("name", "").partition(":")
        if tag not in _RELEVANT:
            continue
        namespace = node.nsmap.get(prefix, "")
        standard = namespace.startswith(_GAAP)
        if not namespace or (not standard and tag not in _EXTENSIONS):
            continue
        unit = units.get(node.get("unitRef"))
        if unit != (_unit(_TAGS[tag][0]) if tag in _TAGS else "USD"):
            continue
        value = _number(node)
        if value is None:
            continue
        table = next(node.iterancestors("{*}table"), None)
        if ctx.member and ctx.member != "subsequent":
            if ctx.member.endswith("_amortization") != bool(ctx.start):
                continue
            expected = (
                "AmortizationOfIntangibleAssets"
                if ctx.start
                else "FinanceLeaseLiability"
            )
            if table is not None and tag == expected and ctx.end <= cover.end:
                parts[ctx._replace(member=""), table].append((ctx.member, value))
            continue
        if tag == "StockholdersEquityNoteStockSplitConversionRatio1":
            if (
                ctx.end < cover.start
                or value <= 0
                or (ctx.start and ctx.start.replace(day=1) != ctx.end.replace(day=1))
            ):
                continue
            if ctx.member == "subsequent" or ctx.end > cover.end:
                paragraph = next(node.iterancestors("{*}p", "{*}div"), node)
                text = " ".join("".join(paragraph.itertext()).lower().split())
                if not re.search(r"retro(?:actively|spectively) adjusted", text):
                    continue
            yield ctx, "stock_split_ratio", (0, 0, value)
            continue
        if ctx.member == "subsequent" or ctx.end > cover.end:
            continue
        if tag in {"FinanceLeaseLiabilityCurrent", "FinanceLeaseLiabilityNoncurrent"}:
            lease_rows[ctx, tag.endswith("Noncurrent")].update(
                label
                for label in _labels(node)
                if "debt" in label or "borrowings" in label
            )
        groups[ctx, table].append((tag, node, standard, value))

    for (ctx, table), rows in groups.items():
        tags = {row[0] for row in rows} if table is not None else set()
        primary = (_CASH_FLOW if ctx.start else _BALANCE) <= tags
        components = parts.get((ctx, table))
        if components:
            amounts = {tag: value for tag, _, _, value in rows}
            total = sum(value for _, value in components)
            if ctx.start:
                valid = (
                    "Depreciation" in amounts
                    and amounts.get("DepreciationDepletionAndAmortization")
                    == total + amounts["Depreciation"]
                )
            else:
                valid = amounts.get("FinanceLeaseLiability") == total
            if valid and len(components) == len(dict(components)) == 2:
                for component, value in components:
                    yield ctx, component, (0, 0, value)
        for tag, node, standard, value in rows:
            if tag == "Revenues" and _TAX_EQUIVALENT in tags:
                continue
            if (
                primary
                and tag in _STATEMENT_ROWS
                and re.fullmatch(_STATEMENT_ROWS[tag][1], next(_labels(node), ""))
            ):
                name, rank = _STATEMENT_ROWS[tag][0], 0
            elif standard and tag in _TAGS:
                name, rank = _TAGS[tag]
            else:
                continue
            if (ctx.start is None) != (
                name in BALANCE_TAGS or name == "unclassified_borrowings"
            ):
                continue
            if name == "cash_flow_da":
                label = next(_labels(node), "")
                if label and re.search(
                    r"depletion|accretion|impairment|exclu|other", label
                ):
                    continue
                if tag != "DepreciationAndAmortization" and not (
                    "depreciation" in label and "amortization" in label
                ):
                    continue
                if primary:
                    rank = -1
            if primary and name in _IN_DEBT:
                locations = lease_rows.get((ctx, name == "debt_noncurrent"))
                if locations and next(_labels(node), "") in locations:
                    name = _IN_DEBT[name]
            decimals = node.get("decimals", "INF")
            precision = -int(decimals) if re.fullmatch(r"-?\d{1,2}", decimals) else -100
            yield ctx, name, (rank, precision, value)


def _read(document, annual_report, quarter=False):
    parser = etree.XMLParser(resolve_entities=False, collect_ids=False)
    root = etree.fromstring(document, parser)
    contexts = _contexts(root)
    cover = _cover(root, contexts)
    units = _units(root)
    documents = [root]
    if annual_report is not None:
        attachment = etree.fromstring(annual_report, parser)
        title = root.findtext(".//{*}title", "").strip()
        attached_title = attachment.findtext(".//{*}title", "").strip()
        if (
            not title
            or not re.fullmatch(re.escape(title) + r"_d\d+", attached_title)
            or (cover.end - cover.start).days < 350
        ):
            raise ValueError("Unmatched annual report")
        for key, ctx in _contexts(attachment).items():
            if contexts.setdefault(key, ctx) != ctx or ctx.cik != cover.cik:
                raise ValueError("Conflicting annual report context")
        for key, unit in _units(attachment).items():
            if units.setdefault(key, unit) != unit:
                raise ValueError("Conflicting annual report unit")
        documents.append(attachment)

    periods = defaultdict(lambda: defaultdict(list))
    splits = {}
    for doc in documents:
        for ctx, name, candidate in _amounts(doc, contexts, cover, units):
            if name == "stock_split_ratio":
                ratio = candidate[2]
                if splits.setdefault(ctx.end, ratio) != ratio:
                    raise ValueError("Conflicting stock split ratios")
            else:
                periods[ctx][name].append(candidate)
    if splits:
        periods[cover]["stock_split_ratio"].append((0, 0, prod(splits.values())))
    if quarter:
        cover = _quarter(cover, periods)
        if cover is None:
            raise ValueError("No unambiguous reported quarter")
    return (
        cover,
        {ctx: _resolve(fields) for ctx, fields in periods.items()},
        tuple(splits.items()),
    )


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
    prior = []
    for ctx in periods:
        if (
            not ctx.start
            or ctx.end >= cover.start
            or abs((ctx.end - ctx.start - duration).days) > 7
        ):
            continue
        gap = (cover.end - ctx.end).days
        if abs(gap - round(gap / 365) * 365) <= 8:
            prior.append(ctx)
    return tuple(_filing(ctx, periods) for ctx in sorted(prior, reverse=True))


def read_report(document: bytes, annual_report: bytes | None = None) -> Report:
    cover, periods, splits = _read(document, annual_report)
    opening = _filing(
        _Context(cover.cik, None, cover.start - timedelta(days=1)), periods
    )
    quarter = _quarter(cover, periods)
    prior = _prior(cover, periods)
    if quarter != cover:
        prior += tuple(
            _filing(ctx, periods)
            for ctx in periods
            if ctx.start and ctx.end < cover.end and quarter_span(ctx.start, ctx.end)
        )
    return Report(
        _filing(cover, periods),
        _filing(quarter, periods) if quarter and quarter != cover else None,
        opening if opening.facts else None,
        prior,
        splits,
    )


def read_comparatives(
    document: bytes, *, quarter: bool = False, annual_report: bytes | None = None
) -> tuple[Filing, Filing | None]:
    cover, periods, _ = _read(document, annual_report, quarter)
    prior = _prior(cover, periods)
    return _filing(cover, periods), prior[0] if prior and (
        cover.end - date.fromisoformat(prior[0].end)
    ).days <= 373 else None


def read_filing(
    document: bytes, *, quarter: bool = False, annual_report: bytes | None = None
) -> Filing:
    cover, periods, _ = _read(document, annual_report, quarter)
    return _filing(cover, periods)


def read_facts(
    document: bytes,
    *,
    cik: str,
    start: str,
    end: str,
    annual_report: bytes | None = None,
) -> dict[str, Decimal]:
    cover, periods, _ = _read(document, annual_report)
    ctx = _Context(cik.zfill(10), date.fromisoformat(start), date.fromisoformat(end))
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
