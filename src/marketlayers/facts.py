import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from lxml import etree

from .debt import DEBT_FIELDS
from .earnings import EARNINGS_FIELDS, OPERATING_COSTS, OTHER_ITEMS
from .equity import DIVIDEND_FIELDS, EQUITY_FIELDS

_X = "{http://www.xbrl.org/2003/instance}"
_IX = "{http://www.xbrl.org/2013/inlineXBRL}"
_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
_LEGACY = "http://www.xbrl.org/inlineXBRL/transformation/2015-02-26"
_TRANSFORMS = {
    "http://www.xbrl.org/inlineXBRL/transformation/2020-02-12",
    "http://www.xbrl.org/inlineXBRL/transformation/2022-02-16",
}
_GAAP = re.compile(r"http://fasb[.]org/us-gaap/[0-9]{4}")
_EQUITY_COMPONENTS = {
    "CommonStockMember": {
        "CommonStockSharesOutstanding": "common_shares",
        "CommonStockSharesIssued": "issued_shares",
        "SharesIssued": "issued_shares",
        "SharesOutstanding": "component_shares",
    },
    "TreasuryStockCommonMember": {"TreasuryStockCommonShares": "treasury_shares"},
}
_LEASE_LOCATIONS = {
    "OtherCurrentLiabilitiesMember": "other_current_leases",
    "OtherNoncurrentLiabilitiesMember": "other_noncurrent_leases",
}
_COMBINED = {
    "LongTermDebtAndFinanceLeasesCurrent": "combined_current",
    "LongTermDebtAndFinanceLeasesNoncurrent": "combined_noncurrent",
}
_SALES = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": "contract_revenue",
    "RevenueFromContractWithCustomerIncludingAssessedTax": "tax_inclusive_revenue",
    "RegulatedAndUnregulatedOperatingRevenue": "revenue",
    "SalesRevenueNet": "revenue",
    "Revenues": "revenue",
    "CostOfGoodsAndServicesSold": "cost_of_revenue",
    "CostOfRevenue": "cost_of_revenue",
}


_PER_SHARE = {
    "CommonStockDividendsPerShareCashPaid": "dividend_per_share",
    "CommonStockDividendsPerShareDeclared": "declared_dividend_per_share",
    "EarningsPerShareBasic": "basic_eps",
    "EarningsPerShareDiluted": "diluted_eps",
    "WeightedAverageNumberOfSharesOutstandingBasic": "basic_shares",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "diluted_shares",
}
_PROPERTY = {
    "PaymentsForConstructionInProcess": "construction_in_progress",
    "PaymentsToAcquireCommercialRealEstate": "property_purchases",
    "PaymentsForCapitalImprovements": "capital_improvements",
    "PaymentsForDepositsOnRealEstateAcquisitions": "property_deposits",
}
_PLANT = {
    "PlantAndEquipmentExpendituresUtility": "utility_plant",
    "PlantAndEquipmentExpendituresNonUtility": "nonutility_plant",
}


_ACTIVITIES = ("Operating", "Investing", "Financing")
_SPLIT_FLOWS = {
    f"{prefix}CashProvidedByUsedIn{activity}Activities{scope}Operations": f"{scope.lower()}_{activity.lower()}_cash_flow"
    for activity in _ACTIVITIES
    for prefix, scope in (("Net", "Continuing"), ("", "Discontinued"))
}
_CONTINUING_EPS = {
    "IncomeLossFromContinuingOperationsPerBasicShare": "basic_eps",
    "IncomeLossFromContinuingOperationsPerDilutedShare": "diluted_eps",
}

_DURATION = {
    **_SPLIT_FLOWS,
    **_PER_SHARE,
    **_SALES,
    **EARNINGS_FIELDS,
    **DIVIDEND_FIELDS,
    "EffectiveIncomeTaxRateReconciliationAtFederalStatutoryIncomeTaxRate": "statutory_tax_rate",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments": "pretax_before_affiliates",
    "GrossProfit": "gross_profit",
    "OperatingIncomeLoss": "operating_income",
    "NetIncomeLoss": "parent_net_income",
    "RevenuesNetOfInterestExpense": "net_revenue",
    "NoninterestIncome": "noninterest_income",
    "NetCashProvidedByUsedInOperatingActivities": "operating_cash_flow",
    "NetCashProvidedByUsedInInvestingActivities": "investing_cash_flow",
    "NetCashProvidedByUsedInFinancingActivities": "financing_cash_flow",
    "PaymentsToAcquirePropertyPlantAndEquipment": "ppe_purchases",
    "PaymentsToAcquireProductiveAssets": "productive_asset_purchases",
}
_CASH = {
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents": "cash_including_restricted",
    "CashCashEquivalentsAndShortTermInvestments": "cash_and_investments",
    "RestrictedCashAndCashEquivalents": "restricted_cash",
    "RestrictedCash": "restricted_cash",
}
_INSTANT = {
    **DEBT_FIELDS,
    **EQUITY_FIELDS,
    "Assets": "total_assets",
    "Deposits": "deposits",
    "AssetsCurrent": "current_assets",
    "Liabilities": "total_liabilities",
    "LiabilitiesCurrent": "current_liabilities",
    "CashAndCashEquivalentsAtCarryingValue": "cash_and_equivalents",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": "consolidated_equity",
    "StockholdersEquity": "parent_equity",
    "DisposalGroupIncludingDiscontinuedOperationAssetsNoncurrent": "noncurrent_disposal_assets",
}


class Sales(NamedTuple):
    revenue: Decimal
    cost_of_revenue: Decimal


def _name(node, value):
    prefix, _, local = value.partition(":")
    return node.nsmap.get(prefix, ""), local


_SMALL_INTEGERS = [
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
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]


def _amount(fact, field):
    text = "".join(fact.itertext()).strip()
    if _NIL in fact.attrib:
        raise ValueError("Expected a plain numeric fact")
    for child in fact.iterdescendants():
        if child.tag in ("span", "{http://www.w3.org/1999/xhtml}span"):
            continue
        if (
            child.tag != _IX + "nonFraction"
            or _NIL in child.attrib
            or len(child.getparent()) != 1
            or _name(child, child.get("format", ""))
            != _name(fact, fact.get("format", ""))
            or "".join(child.itertext()).strip() != text
        ):
            raise ValueError("Expected a plain numeric fact")
    if "format" in fact.attrib:
        namespace, transform = _name(fact, fact.get("format"))
        if (namespace, transform) == (
            "http://www.sec.gov/inlineXBRL/transformation/2015-08-31",
            "numwordsen",
        ):
            word = text.lower()
            if word in ("no", "none"):
                text = "0"
            elif field == "stock_split_ratio" and word in _SMALL_INTEGERS:
                text = str(_SMALL_INTEGERS.index(word))
            else:
                raise ValueError("Unsupported numeric format")
        elif (
            (namespace, transform) == (_LEGACY, "zerodash")
            and text in ("-", "\u2013", "\u2014")
        ) or (
            namespace in _TRANSFORMS
            and transform == "fixed-zero"
            and text.lower() in ("no", "none", "-", "\u2013", "\u2014", "0")
        ):
            text = "0"
        elif not (
            (namespace in _TRANSFORMS and transform == "num-dot-decimal")
            or (namespace, transform) == (_LEGACY, "numdotdecimal")
        ):
            raise ValueError("Unsupported numeric format")
        if re.fullmatch(r"[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?", text):
            text = text.replace(",", "")
    if text.startswith("."):
        text = "0" + text
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", text) or fact.get("sign", "") not in (
        "",
        "-",
    ):
        raise ValueError(f"Invalid number for {field}")
    if "sign" in fact.attrib and field in (
        *Sales._fields,
        "contract_revenue",
        "tax_inclusive_revenue",
    ):
        raise ValueError("Expected nonnegative sales and cost")
    scale = fact.get("scale", "0")
    if not re.fullmatch(r"[+-]?[0-9]+", scale):
        raise ValueError("Invalid numeric scale")
    return Decimal(f"{fact.get('sign', '')}{text}E{scale}")


def read_facts(
    document: bytes,
    *,
    cik: str,
    start: str,
    end: str,
    annual_report: bytes | None = None,
) -> dict[str, Decimal]:
    """Return available US GAAP amounts for a period and its closing date."""
    return _read(document, annual_report, cik, start, end, _DURATION, _INSTANT)


def read_sales(
    document: bytes,
    *,
    cik: str,
    start: str,
    end: str,
    annual_report: bytes | None = None,
) -> Sales:
    """Require both revenue and cost of revenue for the specified period."""
    values = _read(document, annual_report, cik, start, end, _SALES, {})
    for field in Sales._fields:
        if field not in values:
            raise ValueError(f"No matching USD fact for {field}")
    return Sales(**values)


def _read(document, annual_report, cik, start, end, duration, instant):
    if not re.fullmatch("[0-9]{10}", cik) or date.fromisoformat(
        start
    ) > date.fromisoformat(end):
        raise ValueError("Expected a ten-digit CIK and an ordered date range")
    return _values(*_parse(document, annual_report), cik, start, end, duration, instant)


def _xml(document):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    root = etree.fromstring(document, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Document type declarations are unsupported")

    return root


def _debt_segment(segment):
    if not 1 <= len(segment) <= 2:
        return
    group = None
    for member in segment:
        if member.tag != "{http://xbrl.org/2006/xbrldi}explicitMember":
            return
        ns, axis = _name(member, member.get("dimension", ""))
        domain, label = _name(member, (member.text or "").strip())
        srt = re.fullmatch(r"http://fasb[.]org/srt/[0-9]{4}", ns)
        if (
            srt
            and axis == "ConsolidationItemsAxis"
            and _GAAP.fullmatch(domain)
            and label == "OperatingSegmentsMember"
        ):
            continue
        if (
            group
            or not domain
            or not label.endswith("Member")
            or not (
                (_GAAP.fullmatch(ns) and axis == "StatementBusinessSegmentsAxis")
                or (srt and axis == "ProductOrServiceAxis")
            )
        ):
            return
        group = (axis, domain, label)
    return group


def _parse(document, annual_report=None):
    root = _xml(document)
    if annual_report is not None:
        report = _xml(annual_report)
        title = report.findtext(".//{*}title", "").strip()
        if not title or not any(
            a.get("href") == title + ".htm" for a in root.iter("{*}a")
        ):
            raise ValueError("Annual report does not match a filing link")
        for key in ("context", "unit"):
            ids = {item.get("id") for item in root.iter(_X + key)}
            if report.find(".//" + _X + key) is not None or any(
                fact.get(key + "Ref") not in ids
                for fact in report.iter(_IX + "nonFraction")
            ):
                raise ValueError("Annual report must use the filing contexts and units")
        root.append(report)

    ids = set()
    for item in root.iter(_X + "context", _X + "unit"):
        key = item.get("id")
        if not key or key in ids:
            raise ValueError("Missing or duplicate XBRL identifier")
        ids.add(key)

    contexts = {}
    locations = {}
    classes = {}
    other_members = {}
    for ctx in root.iter(_X + "context"):
        issuer = ctx.find(f"{_X}entity/{_X}identifier")
        period = ctx.find(_X + "period")
        if (
            issuer is None
            or issuer.get("scheme") != "http://www.sec.gov/CIK"
            or ctx.find(_X + "scenario") is not None
            or period is None
        ):
            continue
        segment = ctx.find(f"{_X}entity/{_X}segment")
        if segment is not None:
            if len(period) == 1 and (group := _debt_segment(segment)):
                locations[ctx.attrib["id"]] = (
                    issuer.text,
                    period.findtext(_X + "instant"),
                    group,
                )
                continue
            if (
                len(segment) == 1
                and segment[0].tag == "{http://xbrl.org/2006/xbrldi}explicitMember"
            ):
                member = segment[0]
                ns, axis = _name(member, member.get("dimension", ""))
                domain, label = _name(member, (member.text or "").strip())
                if (
                    _GAAP.fullmatch(ns)
                    and ns == domain
                    and axis == "StatementClassOfStockAxis"
                    and re.fullmatch(r"CommonClass[A-Z0-9]+Member", label)
                    and len(period) == 2
                ):
                    classes[ctx.attrib["id"]] = (
                        issuer.text,
                        period.findtext(_X + "startDate"),
                        period.findtext(_X + "endDate"),
                        label,
                    )
                elif (
                    _GAAP.fullmatch(ns)
                    and axis == "StatementClassOfStockAxis"
                    and domain
                    and len(period) == 1
                    and re.fullmatch(
                        r"(CommonClass[A-Z0-9]+|Series[A-Z0-9]+PreferredStock)Member",
                        label,
                    )
                ):
                    classes[ctx.attrib["id"]] = (
                        issuer.text,
                        None,
                        period.findtext(_X + "instant"),
                        label,
                    )
                if len(period) == 2 and (
                    (
                        axis == "ProductOrServiceAxis"
                        and re.fullmatch(r"http://fasb[.]org/srt/[0-9]{4}", ns)
                        and _GAAP.fullmatch(domain)
                        and label in ("ProductMember", "ServiceMember")
                    )
                    or (
                        axis == "FiniteLivedIntangibleAssetsByMajorClassAxis"
                        and _GAAP.fullmatch(ns)
                        and ns == domain
                        and label
                        in (
                            "ComputerSoftwareIntangibleAssetMember",
                            "OtherIntangibleAssetsMember",
                        )
                    )
                    or (
                        axis == "ComponentOfOtherNonoperatingIncomeExpenseAxis"
                        and ns.startswith(("https://", "http://"))
                        and domain
                        and (label != "InterestIncomeMember" or _GAAP.fullmatch(domain))
                    )
                ):
                    other_members[ctx.attrib["id"]] = (
                        issuer.text,
                        period.findtext(_X + "startDate"),
                        period.findtext(_X + "endDate"),
                        axis,
                        label,
                    )
                if (
                    _GAAP.fullmatch(ns)
                    and ns == domain
                    and axis == "StatementEquityComponentsAxis"
                    and label in _EQUITY_COMPONENTS
                    and len(period) == 1
                ):
                    locations[ctx.attrib["id"]] = (
                        issuer.text,
                        period.findtext(_X + "instant"),
                        label,
                    )
                elif (
                    _GAAP.fullmatch(ns)
                    and ns == domain
                    and axis == "BalanceSheetLocationAxis"
                    and label in _LEASE_LOCATIONS
                    and len(period) == 1
                ):
                    locations[ctx.attrib["id"]] = (
                        issuer.text,
                        period.findtext(_X + "instant"),
                        _LEASE_LOCATIONS[label],
                    )
            continue
        if len(period) == 1 and period.find(_X + "instant") is not None:
            contexts[ctx.attrib["id"]] = (
                issuer.text,
                None,
                period.findtext(_X + "instant"),
            )
        elif (
            len(period) == 2
            and period.find(_X + "startDate") is not None
            and period.find(_X + "endDate") is not None
        ):
            contexts[ctx.attrib["id"]] = (
                issuer.text,
                period.findtext(_X + "startDate"),
                period.findtext(_X + "endDate"),
            )
    return root, contexts, locations, classes, other_members


class Period(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]
    calculated: frozenset[str]
    estimates: dict[str, str]


class Filing(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]


def read_filing(
    document: bytes, *, annual_report: bytes | None = None, quarter: bool = False
) -> Filing:
    """Read the cover period or the directly reported quarter ending on the same date."""
    parsed = _parse(document, annual_report)
    return _reported(parsed, _cover(parsed[0], parsed[1], quarter), quarter)


def read_with_opening(
    document: bytes, *, annual_report: bytes | None = None, quarter: bool = False
) -> tuple[Filing, Filing]:
    """Read the period and the balance sheet immediately before its first day."""
    parsed = _parse(document, annual_report)
    current = _reported(parsed, _cover(parsed[0], parsed[1], quarter), quarter)
    day = (date.fromisoformat(current.start) - timedelta(days=1)).isoformat()
    balances = _values(*parsed, current.cik, day, day, {}, _INSTANT)
    return current, Filing(current.cik, day, day, balances)


def _year_apart(later, earlier):
    return 364 <= (date.fromisoformat(later) - date.fromisoformat(earlier)).days <= 371


def read_comparatives(
    document: bytes, *, annual_report: bytes | None = None, quarter: bool = False
) -> tuple[Filing, Filing]:
    """Read the current and preceding year's matching period from one filing."""
    parsed = _parse(document, annual_report)
    root, contexts = parsed[:2]
    current = _cover(root, contexts, quarter)
    prior = _prior_period(contexts, current)
    if prior is None:
        raise ValueError("Expected a unique prior-year comparative period")
    return _reported(parsed, current, quarter), _reported(
        parsed, prior, quarter, current[2]
    )


def _prior_period(contexts, current):
    cik, first, last = current
    prior = {
        (issuer, start, end)
        for issuer, start, end in contexts.values()
        if issuer == cik
        and start
        and _year_apart(last, end)
        and _year_apart(first, start)
    }
    return prior.pop() if len(prior) == 1 else None


def _cover(root, contexts, quarter):
    joint = set()
    cover = set()
    selected = None
    for fact in root.iter(_IX + "nonNumeric"):
        namespace, field = _name(fact, fact.get("name", ""))
        if field not in {
            "EntityCentralIndexKey",
            "DocumentPeriodEndDate",
        } or not re.fullmatch(r"http://xbrl\.sec\.gov/dei/[0-9]{4}", namespace):
            continue
        ref = fact.get("contextRef")
        period = contexts.get(ref)
        if period is None:
            if not joint:
                for ctx in root.iter(_X + "context"):
                    member = ctx.find(
                        f"{_X}entity/{_X}segment/{{http://xbrl.org/2006/xbrldi}}explicitMember"
                    )
                    if member is not None and _name(
                        member, member.get("dimension", "")
                    ) == (namespace, "LegalEntityAxis"):
                        joint.add(ctx.get("id"))
            if ref in joint:
                continue
        if not period or not period[1] or _NIL in fact.attrib:
            raise ValueError("Invalid filing cover context")
        cik, start, end = period
        text = "".join(fact.itertext())
        ref_id = fact.get("continuedAt")
        seen = set()
        while ref_id is not None:
            parts = [
                node
                for node in root.iter(_IX + "continuation")
                if node.get("id") == ref_id
            ]
            if len(parts) != 1 or ref_id in seen or not ref_id:
                raise ValueError("Invalid cover continuation")
            seen.add(ref_id)
            text += "".join(parts[0].itertext())
            ref_id = parts[0].get("continuedAt")
        text = " ".join(text.split())
        if field == "EntityCentralIndexKey":
            if (
                "format" in fact.attrib
                or text != cik
                or not re.fullmatch("[0-9]{10}", text)
            ):
                raise ValueError("Invalid filing CIK")
        else:
            if "format" in fact.attrib:
                ns, transform = _name(fact, fact.get("format"))
                if ns in _TRANSFORMS and transform == "date-month-day-year":
                    pattern = "%m/%d/%Y"
                elif (ns, transform) == (_LEGACY, "dateyearmonthday"):
                    pattern = "%Y-%m-%d"
                elif (
                    ns in _TRANSFORMS and transform == "date-monthname-day-year-en"
                ) or (ns, transform) == (_LEGACY, "datemonthdayyearen"):
                    pattern = "%B %d, %Y"
                else:
                    raise ValueError("Unsupported cover date format")
                text = datetime.strptime(text, pattern).date().isoformat()
            if text != end or date.fromisoformat(start) > date.fromisoformat(end):
                raise ValueError("Invalid filing period")
        cover.add(field)
        if selected and period != selected:
            raise ValueError("Conflicting cover contexts")
        selected = period
    if len(cover) != 2:
        raise ValueError("Missing filing CIK or report date")
    if quarter:
        selected = _quarter_period(contexts, selected)
        if selected is None:
            raise ValueError("No unique reported quarter ending on the filing date")
    return selected


def _quarter_period(contexts, selected):
    cik, first, end = selected
    starts = {
        start
        for issuer, start, last in contexts.values()
        if issuer == cik
        and last == end
        and start
        and start >= first
        and 84 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 112
    }
    return (cik, starts.pop(), end) if len(starts) == 1 else None


_QUARTER_TOTALS = {
    "revenue",
    "parent_net_income",
    "consolidated_net_income",
    "basic_eps",
    "diluted_eps",
    "operating_income",
    "operating_cash_flow",
}


def _reported(parsed, selected, quarter, cover_end=None):
    facts = _values(*parsed, *selected, _DURATION, _INSTANT, cover_end)
    if quarter and _QUARTER_TOTALS.isdisjoint(facts):
        raise ValueError("No directly reported quarterly income or cash flow")
    return Filing(*selected, facts)


_INTEREST_OFFSETS = {
    "InterestAndOtherIncome",
    "InvestmentIncomeNonoperating",
    "InterestIncomeDepositsWithFinancialInstitutions",
}


_INTEREST_TABLE_TAGS = _INTEREST_OFFSETS | {
    "InterestExpenseDebt",
    "InterestExpenseBorrowings",
}


_INTEREST_ROWS = _INTEREST_TABLE_TAGS | {
    "InterestIncomeExpenseNet",
    "NoninterestIncome",
    "RevenuesNetOfInterestExpense",
    "NetIncomeLoss",
    "Revenues",
    "CostsAndExpenses",
    "InterestExpense",
    "InterestExpenseNonoperating",
    "IncomeTaxExpenseBenefit",
    "OperatingIncomeLoss",
}


def _row_words(fact):
    row = next(fact.iterancestors("{*}tr"), None)
    if row is None:
        return ""
    return " ".join(re.findall("[a-z]+", " ".join(row.itertext()).lower()))


_OTHER_TOTALS = {
    "OtherNonoperatingIncomeExpense",
    "OtherIncomeAndExpense",
    "OtherExpenseAndIncome",
}


def _financial_revenue(values, income_rows, net_revenue_tables):
    net = values.pop("net_revenue", None)
    if net is not None:
        gross = values.get("revenue", net)
        if gross != net and gross - net != values.get(
            "operating_interest_expense", values.get("interest_expense")
        ):
            raise ValueError("Conflicting gross and net revenue facts")
        values["revenue"] = net
        if "interest_expense" in values and "operating_interest_expense" not in values:
            values["operating_interest_expense"] = values.pop("interest_expense")
    if "interest_income_expense_net" not in values:
        return
    for table, rows in income_rows.items():
        if not {"NetIncomeLoss", "IncomeTaxExpenseBenefit"} <= set(rows):
            continue
        if net is None and (
            "InterestIncomeExpenseNet" not in rows
            or ("NoninterestIncome" not in rows and table not in net_revenue_tables)
        ):
            continue
        interest = values.pop("interest_income_expense_net")
        values["operating_net_interest_income"] = interest
        if "NoninterestIncome" in rows:
            if "RevenuesNetOfInterestExpense" in rows or "Revenues" in rows:
                if values.get("revenue") != interest + values["noninterest_income"]:
                    raise ValueError("Conflicting bank revenue facts")
            else:
                values.pop("revenue", None)
                values.pop("contract_revenue", None)
                values.pop("tax_inclusive_revenue", None)
        return


def _total_eps(fact, field, contexts, usd):
    table = next(fact.iterancestors("{*}table"), None)
    basis = field.removesuffix("_eps")
    if table is None or _row_words(fact) not in (
        basis,
        basis + " net income per share",
        basis + " net loss per share",
    ):
        return False
    words = " ".join(re.findall("[a-z]+", " ".join(table.itertext()).lower()))
    return (
        "per share" in words
        and "continuing operations" not in words
        and "discontinued" not in words
        and any(
            contexts.get(n.get("contextRef")) is _DURATION
            and n.get("unitRef") in usd
            and n.get(_NIL) not in ("1", "true")
            and _GAAP.fullmatch(ns)
            and name == "NetIncomeLoss"
            for n in table.iter(_IX + "nonFraction")
            for ns, name in [_name(n, n.get("name", ""))]
        )
    )


def _reconciles(amounts, total, places, component):
    difference = abs(sum(amounts.values()) - total)
    if not difference:
        return True
    if len(places) != 1 or not re.fullmatch(r"-[0-9]+", next(iter(places))):
        return False
    unit = Decimal(1).scaleb(-int(places.pop()))
    return difference <= unit < component


def _note_interest(table, total, contexts, members, usd):
    parts = {}
    interest = None
    precision = set()
    for item in table.iter(_IX + "nonFraction"):
        ref = item.get("contextRef")
        member = members.get(ref)
        if member is None and contexts.get(ref) is not _DURATION:
            continue
        if item.get("unitRef") not in usd:
            continue
        ns, tag = _name(item, item.get("name", ""))
        if member and (
            tag != "OtherNonoperatingIncomeExpense" or not _GAAP.fullmatch(ns)
        ):
            return None
        key = member or tag
        if key in parts:
            return None
        value = _amount(item, key)
        precision.add(item.get("decimals", ""))
        if item is total:
            target = value if tag == "OtherNonoperatingIncomeExpense" else -value
            break
        if member == "InterestIncomeMember" or tag in (
            "InterestIncomeOther",
            "InterestIncomeExpenseNonoperatingNet",
        ):
            if (
                interest is not None
                or value < 0
                or not _GAAP.fullmatch(ns)
                or _row_words(item) != "interest income"
            ):
                return None
            interest = value
        parts[key] = value
    else:
        return None
    if interest is None or len(parts) < 2:
        return None
    return interest if _reconciles(parts, target, precision, interest) else None


def _statement_interest(table, contexts, usd):
    pair = {}
    amounts = {}
    anchors = set()
    for item in table.iter(_IX + "nonFraction"):
        if (
            contexts.get(item.get("contextRef")) is not _DURATION
            or item.get("unitRef") not in usd
        ):
            continue
        ns, tag = _name(item, item.get("name", ""))
        if tag == "OtherFinancialIncomeExpenseNet" and ns.startswith(
            ("https://", "http://")
        ):
            if (
                _row_words(item).removeprefix("total ")
                != "other financial income expense"
            ):
                return {}
        elif not _GAAP.fullmatch(ns):
            continue
        anchors.add(tag)
        if (
            tag
            in (
                "OtherNonoperatingIncomeExpense",
                "OtherFinancialIncomeExpenseNet",
                "OperatingIncomeLoss",
            )
            or EARNINGS_FIELDS.get(tag) == "pretax_income"
        ):
            key = EARNINGS_FIELDS.get(tag, tag)
            if key in amounts:
                return {}
            amounts[key] = _amount(item, key)
            continue
        if tag not in _INTEREST_TABLE_TAGS and tag not in (
            "InterestExpense",
            "InterestExpenseNonoperating",
            "InterestAndFeeIncomeLoansAndLeases",
        ):
            continue
        income = tag in _INTEREST_OFFSETS or tag == "InterestAndFeeIncomeLoansAndLeases"
        key = "interest_income" if income else "interest_expense"
        if _row_words(item) != key.replace("_", " "):
            return {}
        amount = _amount(item, key)
        if amount < 0 or key in pair:
            return {}
        pair[key] = amount
    expense = pair.get("interest_expense")
    if expense is None:
        return {}
    if anchors & _INTEREST_OFFSETS:
        net = pair["interest_income"] - expense
        other = amounts.get("OtherNonoperatingIncomeExpense")
        if "OperatingIncomeLoss" in amounts:
            if amounts["OperatingIncomeLoss"] + net + (other or 0) != amounts.get(
                "pretax_income"
            ):
                return {}
        elif (
            "OtherFinancialIncomeExpenseNet" not in amounts
            or net + amounts["OtherFinancialIncomeExpenseNet"] != other
        ):
            return {}
        return pair
    if not {"ProfitLoss", "IncomeTaxExpenseBenefit"} <= anchors:
        return {}
    if "InterestExpenseBorrowings" in anchors and "interest_income" not in pair:
        return {}
    if "InterestExpenseDebt" in anchors and "OperatingIncomeLoss" not in anchors:
        return {}
    return pair


_OPERATING_ROWS = {
    **{tag.lower(): key for tag, key in OPERATING_COSTS.items()},
    "operatingincome": "operating_income",
    "operatingprofit": "operating_income",
    "incomefromoperations": "operating_income",
    "operatingincomeloss": "operating_income",
    "intellectualpropertyincome": "operating_credits",
    "intellectualpropertyandcustomdevelopmentincome": "operating_credits",
    "licensingincome": "operating_credits",
}


def _operating_rows(anchor, contexts, usd):
    table = next(anchor.iterancestors("{*}table"), None)
    if table is None:
        return {}
    rows = {}
    for item in table.iter(_IX + "nonFraction"):
        if item is anchor:
            break
        if (
            contexts.get(item.get("contextRef")) is not _DURATION
            or item.get("unitRef") not in usd
        ):
            continue
        ns, tag = _name(item, item.get("name", ""))
        if not ns.startswith(("http://", "https://")):
            continue
        if tag in {"CostsAndExpenses", "CostsExpensesAndOther"}:
            key = "total_expenses"
        elif _GAAP.fullmatch(ns):
            key = OPERATING_COSTS.get(tag) or OTHER_ITEMS.get(tag)
        else:
            words = _row_words(item)
            if tag in _OTHER_TOTALS and re.fullmatch(
                r"other income and expense(?: [a-z])?", words
            ):
                key = "other_nonoperating_income"
            elif words == "total expense and other income":
                key = "net_expenses"
            elif words.replace(" ", "") == tag.lower():
                key = _OPERATING_ROWS.get(tag.lower())
            else:
                continue
        if key:
            amount = _amount(item, key)
            if tag in {"OtherIncomeAndExpense", "OtherExpenseAndIncome"}:
                amount = -amount
            if rows.setdefault(key, amount) != amount:
                return {}
    if "operating_income" in rows:
        return {"operating_income": rows["operating_income"]}
    return rows if "selling_general_administrative" in rows else {}


def _capital_components(fields):
    if fields >= set(_PLANT.values()):
        return tuple(_PLANT.values())
    property_rows = fields & _PROPERTY.values()
    for group in (
        ("property_purchases", "capital_improvements", "property_deposits"),
        ("construction_in_progress", "capital_improvements"),
    ):
        if property_rows == set(group):
            return group
    return ()


def _investment_rows(anchor, contexts, usd):
    table = next(anchor.iterancestors("{*}table"), None)
    if table is None:
        return {}
    rows = {}
    for fact in table.iter(_IX + "nonFraction"):
        if (
            contexts.get(fact.get("contextRef")) is not _DURATION
            or fact.get("unitRef") not in usd
        ):
            continue
        ns, tag = _name(fact, fact.get("name", ""))
        if _GAAP.fullmatch(ns):
            field = _PROPERTY.get(tag)
        elif tag in _PLANT and ns.startswith(("http://", "https://")):
            row = next(fact.iterancestors("{*}tr"), None)
            label = (
                " ".join(" ".join(row.itertext()).lower().split())
                if row is not None
                else ""
            )
            match = re.match(
                r"plant and equipment expenditures[\W_]+(non[- ]?)?utility\b", label
            )
            if not match or bool(match[1]) != tag.endswith("NonUtility"):
                continue
            field = _PLANT[tag]
        else:
            continue
        if field:
            amount = _amount(fact, field)
            if amount < 0 or rows.setdefault(field, amount) != amount:
                return {}
    return rows


def _separate_lease_depreciation(fact):
    table = next(fact.iterancestors("{*}table"), None)
    if table is None:
        return False
    captions = {
        "Depreciation": ("depreciation",),
        "Depletion": ("depletion",),
        "AssetRetirementObligationAccretionExpense": ("accretion", "accretion expense"),
        "FinanceLeaseRightOfUseAssetAmortization": (
            "depreciation of finance leases",
            "finance lease depreciation",
        ),
        "AmortizationOfIntangibleAssets": (
            "amortization of intangibles",
            "intangible asset amortization",
        ),
        "DepreciationDepletionAndAmortization": (
            "total",
            "total depreciation depletion accretion and amortization",
        ),
    }
    amounts = {}
    places = set()
    for item in table.iter(_IX + "nonFraction"):
        if any(item.get(key) != fact.get(key) for key in ("contextRef", "unitRef")):
            continue
        ns, tag = _name(item, item.get("name", ""))
        if not _GAAP.fullmatch(ns) or tag not in captions:
            continue
        row = next(item.iterancestors("{*}tr"), None)
        if (
            row is None
            or tag in amounts
            or next(row.iterancestors("{*}table"), None) != table
        ):
            return False
        label = " ".join(re.findall("[a-z]+", " ".join(row.itertext()).lower()))
        if label not in captions[tag]:
            return False
        places.add(item.get("decimals", ""))
        amounts[tag] = _amount(item, tag)
    if amounts.keys() != captions.keys() or min(amounts.values()) < 0:
        return False
    total = amounts.pop("DepreciationDepletionAndAmortization")
    return _reconciles(
        amounts, total, places, amounts["FinanceLeaseRightOfUseAssetAmortization"]
    )


def _split_amortization(total, contexts, members, usd):
    table = next(total.iterancestors("{*}table"), None)
    if table is None:
        return None
    parts = {}
    for item in table.iter(_IX + "nonFraction"):
        ref = item.get("contextRef")
        if item.get("unitRef") not in usd:
            continue
        ns, tag = _name(item, item.get("name", ""))
        if not _GAAP.fullmatch(ns):
            continue
        if ref in members and tag == "AmortizationOfIntangibleAssets":
            key = members[ref]
        elif contexts.get(ref) is _DURATION and tag == "Depreciation":
            key = "depreciation"
        else:
            continue
        amount = _amount(item, key)
        if amount < 0 or key in parts:
            return None
        parts[key] = amount
    if len(parts) == 3 and sum(parts.values()) == _amount(total, "da"):
        return sum(parts.values()) - parts["depreciation"]
    return None


def _da_source(fact, concept, contexts, usd):
    table = next(fact.iterancestors("{*}table"), None)
    if table is None:
        return "note_da" if concept == "DepreciationAndAmortization" else None
    row = next(fact.iterancestors("{*}tr"), None)
    label = " ".join(row.itertext()).lower() if row is not None else ""
    if _row_words(fact) == "total" and table.getparent().tag == _IX + "nonNumeric":
        block = table.getparent()
        heading = block.getprevious()
        if heading is not None and all(
            child is table or not "".join(child.itertext()).strip(" \n\t\r\xa0\u200b")
            for child in block
        ):
            label = " ".join(" ".join(heading.itertext()).lower().split())
            if not re.match(
                r"depreciation and amortization (expense )?by segment for the ", label
            ):
                return None
    if "impairment" in label or "lease expense" in label or "and other" in label:
        return None
    if "depletion" in label or "accretion" in label:
        return None
    if concept != "DepreciationAndAmortization" and not (
        "depreciation" in label and "amortization" in label
    ):
        return None
    source = "note_da"
    for item in table.iter(_IX + "nonFraction"):
        if (
            contexts.get(item.get("contextRef")) is not _DURATION
            or item.get("unitRef") not in usd
        ):
            continue
        namespace, name = _name(item, item.get("name", ""))
        if _GAAP.fullmatch(namespace):
            if name == "NetCashProvidedByUsedInOperatingActivities":
                return "cash_flow_da"
            if name == "OperatingIncomeLoss":
                source = "income_da"
    return source


def _reconciles_maturities(fact, namespace):
    row = next(fact.iterancestors("{*}tr"), None)
    if row is None:
        return False
    parts = [
        item
        for item in row.iter(_IX + "nonFraction")
        if item.get("contextRef") == fact.get("contextRef")
        and item.get("unitRef") == fact.get("unitRef")
    ]
    return (
        len(parts) >= 3
        and parts[0] is fact
        and _name(parts[-1], parts[-1].get("name", ""))
        == (
            namespace,
            "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        )
        and sum(_amount(item, "maturity") for item in parts[:-1])
        == _amount(parts[-1], "maturity")
    )


def _paper_limit(fact, root):
    if re.match(
        r"\s*(?:(?:million|billion)\s+)?commercial paper program",
        fact.tail or "",
        re.IGNORECASE,
    ):
        return True
    parent = next(fact.iterancestors(_IX + "continuation"), None)
    if (
        parent is None
        or not parent.get("id")
        or next(parent.iter(_IX + "nonFraction"), None) is not fact
    ):
        return False
    return any(
        node.get("continuedAt") == parent.get("id")
        and " ".join("".join(node.itertext()).lower().split()).endswith("not to exceed")
        for node in root.iter(_IX + "continuation", _IX + "nonNumeric")
    )


def _cash_fallback(candidates, balance_tables):
    amounts = {}
    for fact, field in candidates:
        row = next(fact.iterancestors("{*}tr"), None)
        if field != "restricted_cash":
            if row is None:
                continue
            label = " ".join(" ".join(row.itertext()).lower().split())
            if next(row.iterancestors("{*}table"), None) in balance_tables and re.match(
                r"cash and (?:cash )?equivalents\s+(?=[$0-9])", label
            ):
                field = "cash_and_equivalents"
            elif field == "cash_and_investments" or (
                "restricted cash" not in label and "deposits with banks" not in label
            ):
                continue
        amount = _amount(fact, field)
        if amount < 0 or amounts.setdefault(field, amount) != amount:
            return {}
    if "cash_and_equivalents" in amounts and not amounts.get("restricted_cash"):
        return {"cash_and_equivalents": amounts["cash_and_equivalents"]}
    if "cash_including_restricted" in amounts and "restricted_cash" in amounts:
        return {
            key: amounts[key]
            for key in ("cash_including_restricted", "restricted_cash")
        }
    return {}


def _prefer_debt_split(values, precision):
    total = "debt_including_maturities"
    due = "current_maturities_with_leases"
    long = "debt_and_leases"
    fields = {total, due, long, "debt_current", "debt_noncurrent"}
    if (
        not fields <= precision.keys()
        or not fields <= values.keys()
        or "debt_discount" in values
    ):
        return
    if (
        values[due] > values["debt_current"]
        or values[long] != values["debt_noncurrent"]
        or values[total] == values[due] + values[long]
    ):
        return
    places = {str(d) for k in fields for _, d in precision[k]}
    parts = {due: values[due], long: values[long]}
    if _reconciles(parts, values[total], places, min(parts.values())):
        del values[total]


def _debt_schedule(table, contexts, usd):
    items = {}
    for fact in table.iter(_IX + "nonFraction"):
        if (
            contexts.get(fact.get("contextRef")) is not _INSTANT
            or fact.get("unitRef") not in usd
        ):
            continue
        ns, tag = _name(fact, fact.get("name", ""))
        if (
            tag
            == "LongTermDebtExcludingDebtDiscountsAndIssuanceCostsAndFinancingAndCapitalLeaseObligations"
            and _row_words(fact) == "subtotal"
        ):
            key = "subtotal"
        elif not _GAAP.fullmatch(ns):
            continue
        elif tag == "DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet":
            words = _row_words(fact)
            if "discount" not in words or "premium" in words:
                return
            key = "discount"
        elif (
            tag in ("LongTermDebt", "DebtInstrumentCarryingAmount")
            and _row_words(fact) == "total face value of long term debt"
        ):
            key = "principal"
        elif tag in DEBT_FIELDS:
            key = DEBT_FIELDS[tag]
        else:
            continue
        if key in items:
            return
        items[key] = _amount(fact, key)
    if "discount" not in items or "current_maturities" not in items:
        return
    cost = abs(items.pop("discount"))
    due = items.pop("current_maturities")
    if items.keys() == {"principal", "debt_noncurrent"}:
        if items["principal"] - cost - due == items["debt_noncurrent"]:
            return "separate", items["debt_noncurrent"]
    elif items.keys() == {
        "subtotal",
        "finance_leases",
        "long_term_borrowings",
        "debt_noncurrent",
    }:
        if (
            items["subtotal"] - cost + items["finance_leases"]
            == items["long_term_borrowings"]
            == due + items["debt_noncurrent"]
        ):
            return "included", items["debt_noncurrent"]
    elif items.keys() == {
        "finance_leases",
        "debt_including_maturities",
        "current_finance_leases",
        "debt_and_leases",
    }:
        return "discount", cost


def _locate_leases(values, locations, tables, contexts, usd):
    layouts = {_debt_schedule(t, contexts, usd) for t in tables}
    layouts.discard(None)
    outside = False
    for labels in locations.values():
        current = re.sub(
            r"^(?:finance leases?|current finance lease liability|current lease liabilities) ",
            "",
            labels.get("current_finance_leases", ""),
        )
        later = re.sub(
            r"^(?:finance leases?|noncurrent finance lease liability|noncurrent lease liabilities) ",
            "",
            labels.get("noncurrent_finance_leases", ""),
        )
        if current in {
            "other current liabilities",
            "accrued expenses and other liabilities",
            "accounts payable and accrued liabilities",
            "short term financing lease liabilities",
            "obligations due within one year",
        } and later in {
            "other noncurrent liabilities",
            "other long term liabilities",
            "other liabilities noncurrent",
            "other liabilities",
            "financing lease liabilities",
            "long term finance lease obligations",
        }:
            outside = True
        if (
            current
            in {
                "current maturities of long term debt",
                "current portion of long term debt",
                "short term borrowings and current maturities of long term debt",
            }
            and later in {"long term debt", "long term debt less current maturities"}
            and "debt_noncurrent" in values
            and values["current_finance_leases"]
            <= values.get("current_maturities", values.get("debt_current", 0))
            and values["noncurrent_finance_leases"] <= values["debt_noncurrent"]
        ):
            layouts.add(("included", values["debt_noncurrent"]))
    if len(layouts) > 1 or (
        outside and layouts and layouts != {("separate", values.get("debt_noncurrent"))}
    ):
        values["conflicting_lease_locations"] = Decimal(1)
        return
    if outside:
        for key in ("current", "noncurrent"):
            location = "other_" + key + "_leases"
            amount = values[key + "_finance_leases"]
            if values.setdefault(location, amount) != amount:
                raise ValueError(f"Conflicting {key} lease locations")
    if len(layouts) != 1:
        return
    kind, amount = layouts.pop()
    if kind == "included":
        if values.get("debt_and_leases", values.get("debt_noncurrent")) != amount:
            values["conflicting_lease_locations"] = Decimal(1)
        elif "debt_and_leases" not in values:
            values["debt_and_leases"] = values.pop("debt_noncurrent")
    elif kind == "separate" and outside and values.get("debt_and_leases") == amount:
        del values["debt_and_leases"]
    elif kind == "discount":
        values["debt_discount"] = amount


def _classified_borrowings(table, values, contexts, usd):
    amounts = {}
    current = True
    for fact in table.iter(_IX + "nonFraction"):
        if (
            contexts.get(fact.get("contextRef")) is not _INSTANT
            or fact.get("unitRef") not in usd
        ):
            continue
        ns, tag = _name(fact, fact.get("name", ""))
        if not _GAAP.fullmatch(ns):
            continue
        if tag == "LiabilitiesCurrent":
            if (
                not current
                or _row_words(fact).removeprefix("total ") != "current liabilities"
            ):
                return
            current = False
            continue
        if tag in ("Liabilities", "LiabilitiesNoncurrent"):
            break
        if tag in amounts:
            return
        if current:
            if (
                tag != "NotesPayableCurrent"
                or _row_words(fact) != "notes payable and other borrowings current"
            ):
                continue
        elif tag in ("LongTermDebt", "ConvertibleLongTermNotesPayable"):
            if not re.fullmatch(
                r"(?:long term )?debt(?: net)?(?: [a-z])*", _row_words(fact)
            ):
                return
        elif tag == "LongTermNotesAndLoans":
            if (
                _row_words(fact).replace("non current", "noncurrent")
                != "notes payable and other borrowings noncurrent"
            ):
                return
        elif tag not in (
            "SecuredLongTermDebt",
            "OtherLongTermDebtNoncurrent",
        ) or not _row_words(fact).endswith("long term debt"):
            continue
        amounts[tag] = _amount(fact, tag)
    else:
        return
    if current or any(amount < 0 for amount in amounts.values()):
        return
    if amounts.keys() == {"SecuredLongTermDebt", "OtherLongTermDebtNoncurrent"}:
        total = sum(amounts.values())
        if total + values.get("current_maturities", 0) == values.get(
            "long_term_borrowings"
        ):
            return None, total
    elif amounts.keys() == {"NotesPayableCurrent", "LongTermNotesAndLoans"}:
        return amounts["NotesPayableCurrent"], amounts["LongTermNotesAndLoans"]
    elif len(amounts) == 1 and amounts.keys() & {
        "LongTermDebt",
        "ConvertibleLongTermNotesPayable",
    }:
        return None, next(iter(amounts.values()))


def _segment_debt(table, values, contexts, segments, usd):
    groups = {}
    totals = {}
    current_other = {
        "AccountsPayableAndAccruedLiabilitiesCurrent",
        "AccountsPayableCurrent",
        "AccruedLiabilitiesCurrent",
        "EmployeeRelatedLiabilitiesCurrent",
        "ContractWithCustomerLiabilityCurrent",
        "DividendsPayableCurrent",
        "OtherLiabilitiesCurrent",
    }
    later_other = {
        "OtherLiabilitiesNoncurrent",
        "DeferredIncomeTaxLiabilitiesNet",
        "DeferredTaxLiabilitiesOther",
        "PensionAndOtherPostretirementAndPostemploymentBenefitPlansLiabilitiesNoncurrent",
    }
    other = current_other | later_other | {"Liabilities", "LiabilitiesCurrent"}
    for fact in table.iter(_IX + "nonFraction"):
        ref = fact.get("contextRef")
        ns, tag = _name(fact, fact.get("name", ""))
        if fact.get("unitRef") not in usd or not _GAAP.fullmatch(ns):
            continue
        if ref in segments and tag in {
            "DebtCurrent",
            "ShortTermBorrowings",
            "LongTermDebtAndCapitalLeaseObligationsCurrent",
            "LongTermDebtAndCapitalLeaseObligations",
        }:
            group = groups.setdefault(tag, {})
            member = segments[ref]
            if member in group:
                return
            group[member] = _amount(fact, tag)
        elif contexts.get(ref) is _INSTANT and tag in other:
            if tag in totals:
                return
            totals[tag] = _amount(fact, tag)
    long = groups.pop("LongTermDebtAndCapitalLeaseObligations", {})
    short = groups.pop("ShortTermBorrowings", {})
    if (
        len(long) < 2
        or len(groups) != 1
        or not short.keys() <= long.keys()
        or ("DebtCurrent" in groups and short)
    ):
        return
    current = next(iter(groups.values()))
    if current.keys() != long.keys():
        return
    due = sum(current.values()) + sum(short.values())
    later = sum(long.values())
    current_total = due + sum(totals[k] for k in current_other & totals.keys())
    full_total = (
        current_total + later + sum(totals[k] for k in later_other & totals.keys())
    )
    if (
        current_total
        == totals.get("LiabilitiesCurrent")
        == values["current_liabilities"]
        and full_total == totals.get("Liabilities") == values["total_liabilities"]
    ):
        return due, later


def _unclassified_borrowings(tables, values, contexts, usd):
    custom_debt = {
        "LineOfCreditAndCommercialPaper",
        "RevolvingCreditFacilityAndCommercialPaper",
        "SecuredDebtExcludingPrivatePlacement",
        "UnsecuredShortTermBorrowingsIncludingCurrentPortionOfUnsecuredLongTermBorrowings",
    }
    custom_other = {
        "CustomerAndOtherPayables",
        "PayablesToBrokerDealersAndClearingOrganizations",
        "PensionAndOtherPostretirementDefinedBenefitPlansAndOtherLiabilitiesCurrentAndNoncurrent",
        "LeaseLiability",
    }
    combined = {
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebtAndFinanceLeasesNoncurrent",
    }
    debt = (
        combined
        | custom_debt
        | {
            "LongTermDebt",
            "DebtCurrent",
            "ShortTermBorrowings",
            "OtherShortTermBorrowings",
            "AdvancesFromFederalHomeLoanBanks",
            "DebtLongtermAndShorttermCombinedAmount",
            "FederalFundsPurchasedAndSecuritiesSoldUnderAgreementsToRepurchase",
            "SecuritiesSoldUnderAgreementsToRepurchase",
            "SecuritiesLoaned",
            "OtherSecuredFinancings",
            "UnsecuredLongTermDebt",
            "SecuredDebtOther",
            "BeneficialInterest",
            "CollateralizedFinancings",
            "OtherBorrowings",
            "SeniorNotes",
            "LineOfCredit",
            "LoansPayable",
            "NotesPayable",
            "SecuredDebt",
            "UnsecuredDebt",
        }
    )
    other = custom_other | {
        "UnearnedPremiums",
        "LiabilityForClaimsAndClaimsAdjustmentExpense",
        "DeferredIncomeTaxLiabilitiesNet",
        "LiabilitiesOfDisposalGroupIncludingDiscontinuedOperation",
        "AccruedLiabilitiesCurrentAndNoncurrent",
        "Deposits",
        "TradingLiabilities",
        "DerivativeLiabilities",
        "PayablesToCustomers",
        "EmployeeRelatedLiabilitiesCurrentAndNoncurrent",
        "OtherLiabilities",
        "DividendsPayableCurrentAndNoncurrent",
        "AccountsPayableAndAccruedLiabilitiesCurrentAndNoncurrent",
        "BelowMarketLeaseNet",
        "AccruedLiabilitiesAndOtherLiabilities",
    }
    custom = (
        custom_debt
        | custom_other
        | {"LongTermDebtAndFinanceLeasesNoncurrent", "OtherLiabilitiesAcquisitions"}
    )
    lease_details = {
        "OtherLiabilitiesAcquisitions",
        "FinanceLeaseLiability",
        "OperatingLeaseLiability",
        "DeferredCreditsAndOtherLiabilities",
        "SecurityDepositLiability",
        "OtherSundryLiabilities",
    }
    relevant = debt | other | lease_details | {"Liabilities"}
    balances = []
    locations = set()
    for table in tables:
        parts = {}
        for fact in table.iter(_IX + "nonFraction"):
            if (
                contexts.get(fact.get("contextRef")) is not _INSTANT
                or fact.get("unitRef") not in usd
            ):
                continue
            namespace, tag = _name(fact, fact.get("name", ""))
            if tag not in relevant:
                continue
            if tag == "BeneficialInterest" and not _row_words(fact).startswith(
                "beneficial interests issued by consolidated"
            ):
                continue
            if not _GAAP.fullmatch(namespace) and not (
                namespace.startswith(("http://", "https://"))
                and tag in custom
                or tag == "PayablesToCustomers"
                and re.fullmatch(r"http://fasb[.]org/srt/[0-9]{4}", namespace)
            ):
                continue
            if tag in parts:
                break
            parts[tag] = _amount(fact, tag)
        else:
            if (
                "FinanceLeaseLiability" in parts
                and parts["FinanceLeaseLiability"] == values.get("finance_leases")
                and not debt.intersection(parts)
            ):
                for label in ("OtherLiabilities", "LeaseLiability"):
                    if (
                        label in parts
                        and sum(v for k, v in parts.items() if k != label)
                        == parts[label]
                    ):
                        locations.add((label, parts[label]))
            if (
                parts.pop("Liabilities", None) == values["total_liabilities"]
                and debt.intersection(parts)
                and parts.keys() <= debt | other
                and sum(parts.values()) == values["total_liabilities"]
            ):
                balances.append(parts)
    if len(balances) != 1:
        return
    face = balances[0]
    total = sum(face[k] for k in debt.intersection(face))
    includes_lease = bool(combined.intersection(face))
    if "finance_leases" in values:
        separate = bool(locations.intersection(face.items()))
        if separate == includes_lease or (
            includes_lease
            and values["finance_leases"]
            > sum(face[k] for k in combined.intersection(face))
        ):
            return
        if separate:
            total += values["finance_leases"]
    elif {"LeaseLiability", "BelowMarketLeaseNet"}.intersection(face):
        return
    values["unclassified_borrowings"] = total


def _listed_class(root, periods, classes, cik, end):
    titles = set()
    for fact in root.iter(_IX + "nonNumeric"):
        namespace, tag = _name(fact, fact.get("name", ""))
        if (
            tag != "Security12bTitle"
            or not re.fullmatch(r"http://xbrl[.]sec[.]gov/dei/[0-9]{4}", namespace)
            or _NIL in fact.attrib
        ):
            continue
        ref = fact.get("contextRef")
        scope = periods.get(ref) or classes.get(ref)
        if not scope or scope[0] != cik or scope[2] != end:
            continue
        title = " ".join(" ".join(fact.itertext()).split())
        match = re.match(r"Class ([A-Z0-9]+) Common Stock\b", title, re.IGNORECASE)
        if match:
            label = f"CommonClass{match[1].upper()}Member"
            if ref in classes and classes[ref][3] != label:
                return None
            titles.add(label)
    return next(iter(titles)) if len(titles) == 1 else None


def _unit(unit):
    def measure(element):
        if len(element) == 1 and element[0].tag == _X + "measure":
            return _name(element[0], (element[0].text or "").strip())
        return None

    dollar = ("http://www.xbrl.org/2003/iso4217", "USD")
    share = (_X[1:-1], "shares")
    if measure(unit) == (_X[1:-1], "pure"):
        return "pure"
    if measure(unit) == dollar:
        return "usd"
    if measure(unit) == share:
        return "shares"
    if len(unit) == 1 and unit[0].tag == _X + "divide" and len(unit[0]) == 2:
        top, bottom = unit[0]
        if (
            top.tag == _X + "unitNumerator"
            and bottom.tag == _X + "unitDenominator"
            and measure(top) == dollar
            and measure(bottom) == share
        ):
            return "eps"
    return None


def _common_class_count(items, units, start, basic, listed):
    closing = {}
    averages = {}
    eps = {}
    dividends = {}
    table = None
    for fact, first, member in items:
        ns, tag = _name(fact, fact.get("name", ""))
        if not _GAAP.fullmatch(ns):
            continue
        unit = units.get(fact.get("unitRef"))
        if first is None and tag == "CommonStockSharesOutstanding":
            row = next(fact.iterancestors("{*}tr"), None)
            current = next(fact.iterancestors("{*}table"), None)
            if (
                row is None
                or current is None
                or (table is not None and current != table)
            ):
                return None
            table = current
            label = " ".join(" ".join(row.itertext()).lower().split())
            letter = member.removeprefix("CommonClass").removesuffix("Member")
            if not label.startswith(f"class {letter.lower()} common stock"):
                return None
            group = closing
        elif first == start and tag == "WeightedAverageNumberOfSharesOutstandingBasic":
            group = averages
        elif first == start and tag == "EarningsPerShareBasic":
            group = eps
        elif first and first >= start and tag == "CommonStockDividendsPerShareDeclared":
            group = dividends.setdefault(first, {})
        else:
            continue
        shares = group is closing or group is averages
        if unit != ("shares" if shares else "eps"):
            return None
        try:
            amount = _amount(fact, "common_shares" if shares else "basic_eps")
        except ValueError:
            return None
        if group.setdefault(member, amount) != amount:
            return None
    if (
        listed not in closing
        or len(closing) < 2
        or closing.keys() != {member for _, first, member in items if first is None}
        or any(value <= 0 for value in averages.values())
        or closing.keys() != averages.keys()
        or min(closing.values()) <= 0
    ):
        return None
    if basic is not None:
        if sum(averages.values()) != basic:
            return None
    elif not eps or not any(min(group.values()) > 0 for group in dividends.values()):
        return None
    for group in [eps, *dividends.values()]:
        if group and (group.keys() != closing.keys() or len(set(group.values())) != 1):
            return None
    return sum(closing.values())


def _converted_common_shares(total, classes, listed, cik, end, units):
    table = next(total.iterancestors("{*}table"), None)
    if table is None or units.get(total.get("unitRef")) != "shares":
        return None
    name = listed.removeprefix("CommonClass").removesuffix("Member")
    text = " ".join(" ".join(table.itertext()).split()).lower()
    if f"as-converted class {name.lower()} common stock" not in text:
        return None
    parts = {}
    for fact in table.iter(_IX + "nonFraction"):
        scope = classes.get(fact.get("contextRef"))
        if (
            not scope
            or scope[:3] != (cik, None, end)
            or fact.get("name") != total.get("name")
        ):
            continue
        if units.get(fact.get("unitRef")) != "shares" or scope[3] in parts:
            return None
        row = next(fact.iterancestors("{*}tr"), None)
        if row is None:
            return None
        label = " ".join(" ".join(row.itertext()).lower().split()).replace("-", "")
        member = scope[3].removesuffix("Member")
        if member.startswith("CommonClass"):
            expected = f"class {member.removeprefix('CommonClass')} common stock"
        else:
            expected = f"series {member.removeprefix('Series').removesuffix('PreferredStock')} preferred stock"
        if not label.startswith(expected.lower()):
            return None
        parts[scope[3]] = _amount(fact, "converted_shares")
    if (
        listed not in parts
        or min(parts.values()) < 0
        or sum(parts.values()) != _amount(total, "converted_shares")
    ):
        return None
    return sum(
        count for label, count in parts.items() if label.startswith("CommonClass")
    )


def _quarterly_declarations(declarations, periods, units, cik, start, end):
    quarters = set()
    for fact in declarations:
        scope = periods.get(fact.get("contextRef"))
        if (
            not scope
            or scope[0] != cik
            or not scope[1]
            or not start <= scope[1] <= scope[2] <= end
        ):
            continue
        ns, tag = _name(fact, fact.get("name"))
        if (
            not _GAAP.fullmatch(ns)
            or tag not in _PER_SHARE
            or units.get(fact.get("unitRef")) != "eps"
        ):
            continue
        first, last = map(date.fromisoformat, scope[1:])
        if 84 <= (last - first).days + 1 <= 112:
            quarters.add((first, last, _amount(fact, "declared_dividend_per_share")))
    cursor = date.fromisoformat(start)
    total = Decimal(0)
    for first, last, amount in sorted(quarters):
        if first != cursor or amount < 0:
            return None
        cursor = last + timedelta(days=1)
        total += amount
    if cursor == date.fromisoformat(end) + timedelta(days=1):
        return total
    return None


def _no_common_distribution(anchors, periods, cik, start, end, usd):
    opening = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
    cash = equity = False
    for table in anchors:
        text = " ".join(" ".join(table.itertext()).lower().split())
        flows = set()
        balances = set()
        for fact in table.iter(_IX + "nonFraction"):
            ref = periods.get(fact.get("contextRef"))
            if (
                not ref
                or ref[0] != cik
                or fact.get("unitRef") not in usd
                or _NIL in fact.attrib
            ):
                continue
            ns, tag = _name(fact, fact.get("name", ""))
            if not _GAAP.fullmatch(ns):
                continue
            field = _INSTANT.get(tag)
            if ref[1] is None and field in ("parent_equity", "consolidated_equity"):
                balances.add((field, ref[2]))
            if ref[1:] == (start, end):
                flows.add(_DURATION.get(tag))
        cf = {
            "operating_cash_flow",
            "investing_cash_flow",
            "financing_cash_flow",
        } <= flows
        eq = (
            "retained earnings" in text
            and "balance" in text
            and re.search(r"net (income|earnings|loss)", text)
            and any(
                (key, opening) in balances and (key, end) in balances
                for key in ("parent_equity", "consolidated_equity")
            )
        )
        if not (eq or cf):
            continue
        for row in table.iter("{*}tr"):
            label = " ".join(" ".join(row.itertext()).lower().split())
            if re.search(r"\b(dividends?|distributions?)\b", label) and not re.match(
                r"(preferred stock cash dividends declared|dividends paid on preferred stock|distributions (paid )?to noncontrolling interests(?: in subsidiaries)?)\s+[$(0-9\u2013\u2014-]",
                label,
            ):
                return False
        cash |= cf
        equity |= eq
    return cash and equity


def _values(
    root,
    periods,
    locations,
    classes,
    other_members,
    cik,
    start,
    end,
    duration,
    instant,
    cover_end=None,
):
    contexts = {
        key: instant if first is None else duration
        for key, (issuer, first, last) in periods.items()
        if issuer == cik and last == end and first in (None, start)
    }
    segments = {}
    component_refs = {}
    if instant:
        for key, (issuer, closing, label) in locations.items():
            if issuer == cik and closing == end:
                if isinstance(label, tuple):
                    segments[key] = label
                elif label in _EQUITY_COMPONENTS:
                    component_refs[key] = _EQUITY_COMPONENTS[label]
                else:
                    contexts[key] = {"FinanceLeaseLiability": label}
    listed = None
    if classes and duration is _DURATION:
        listed = _listed_class(root, periods, classes, cik, cover_end or end)
        contexts.update(
            {
                ref: _PER_SHARE
                for ref, scope in classes.items()
                if scope == (cik, start, end, listed)
            }
        )
    units = {unit.attrib["id"]: _unit(unit) for unit in root.iter(_X + "unit")}
    usd = {key for key, kind in units.items() if kind == "usd"}
    total_revenue = False
    tables = set()
    balance_tables = set()
    investing = []
    equity_tables = set()
    income_rows = {}
    net_revenue_tables = set()
    other_totals = {}
    declarations = []
    pretax = []
    cash = []
    noncurrent_rows = {}
    lease_locations = {}
    precision = {}
    eps_scales = {}
    values = {}
    share_rows = {}
    class_items = []
    sales_members, interest_members, amortization_members = {}, {}, {}
    groups = {
        "ProductOrServiceAxis": sales_members,
        "ComponentOfOtherNonoperatingIncomeExpenseAxis": interest_members,
        "FiniteLivedIntangibleAssetsByMajorClassAxis": amortization_members,
    }
    for ref, scope in other_members.items():
        if scope[:3] == (cik, start, end):
            groups[scope[3]][ref] = scope[4]
    sales_tables = {}
    da_tables = {}
    amortizations = set()
    cumulative = {
        ref: first
        for ref, (issuer, first, last) in periods.items()
        if duration is _DURATION
        and issuer == cik
        and last == end
        and first
        and first < start
    }
    windows = {}
    splits = set()
    for fact in root.iter(_IX + "nonFraction"):
        ref = fact.get("contextRef")
        if duration is _DURATION and fact.get("name", "").endswith(
            ":StockholdersEquityNoteStockSplitConversionRatio1"
        ):
            event = periods.get(ref)
            if (
                event
                and event[0] == cik
                and event[1]
                and start <= event[1] <= event[2] <= end
                and units.get(fact.get("unitRef")) == "pure"
                and _GAAP.fullmatch(_name(fact, fact.get("name"))[0])
                and _NIL not in fact.attrib
            ):
                splits.add((event, _amount(fact, "stock_split_ratio")))
            continue
        concepts = contexts.get(ref)
        scope = classes.get(ref)
        if (
            listed
            and scope
            and scope[0] == cik
            and scope[2] == end
            and scope[3].startswith("CommonClass")
        ):
            class_items.append((fact, scope[1], scope[3]))
        if not concepts:
            if ref in cumulative:
                ns, tag = _name(fact, fact.get("name", ""))
                field = _DURATION.get(tag, "") if _GAAP.fullmatch(ns) else ""
                if "dividend" in field and "preferred" not in field:
                    cumulative.clear()
                    windows.clear()
                elif field == "investing_cash_flow":
                    windows.setdefault(cumulative[ref], set()).update(
                        fact.iterancestors("{*}table")
                    )
            if ref in sales_members and fact.get("unitRef") in usd:
                ns, tag = _name(fact, fact.get("name", ""))
                table = next(fact.iterancestors("{*}table"), None)
                if tag in _SALES and _GAAP.fullmatch(ns) and table is not None:
                    sales_tables.setdefault(table, []).append(
                        (sales_members[ref], tag, fact)
                    )
            if fact.get("name", "").endswith("CommonStockDividendsPerShareDeclared"):
                declarations.append(fact)
            if ref in component_refs and units.get(fact.get("unitRef")) == "shares":
                ns, tag = _name(fact, fact.get("name", ""))
                key = component_refs[ref].get(tag)
                row = next(fact.iterancestors("{*}tr"), None)
                if key and row is not None and _GAAP.fullmatch(ns):
                    share_rows.setdefault(row, {}).setdefault(key, set()).add(
                        _amount(fact, key)
                    )
            continue
        namespace, concept = _name(fact, fact.get("name", ""))
        if (
            concepts is _DURATION
            and concept in _OTHER_TOTALS
            and fact.get("unitRef") in usd
            and namespace.startswith(("http://", "https://"))
        ):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None:
                other_totals.setdefault((namespace, concept), []).append((table, fact))
        if _GAAP.fullmatch(namespace):
            field = concepts.get(concept)
            if concepts is _DURATION and concept in _CONTINUING_EPS:
                field = _CONTINUING_EPS[concept]
                if not _total_eps(fact, field, contexts, usd):
                    continue
            if (
                concepts is _DURATION
                and concept == "OtherNonoperatingIncomeExpense"
                and _row_words(fact)
                in (
                    "investment income expense and other",
                    "investment income and other",
                )
            ):
                field = "investment_income_and_other"
            if (
                concepts is _DURATION
                and concept in _INTEREST_ROWS
                and fact.get("unitRef") in usd
            ):
                table = next(fact.iterancestors("{*}table"), None)
                if table is not None:
                    income_rows.setdefault(table, []).append(concept)
                    if (
                        concept == "InterestIncomeExpenseNet"
                        and _row_words(fact) == "net interest revenue"
                    ):
                        net_revenue_tables.add(table)
            if (
                concepts is _DURATION
                and concept == "PreferredStockDividendsAndOtherAdjustments"
            ):
                row = next(fact.iterancestors("{*}tr"), None)
                if row is not None and re.match(
                    r"\s*(less:\s*)?preferred stock dividends declared\s+[0-9\u2014-]",
                    " ".join(row.itertext()),
                    re.IGNORECASE,
                ):
                    field = "preferred_dividends"
            if concepts is _INSTANT and concept == "SharePrice" and listed:
                share_class = listed.removeprefix("CommonClass").removesuffix("Member")
                if re.search(
                    rf"\bclass {share_class} common stock closing (?:stock )?price\b",
                    " ".join((fact.tail or "").split()),
                    re.IGNORECASE,
                ):
                    field = "closing_price"
            if concepts is _INSTANT and concept in _CASH and fact.get("unitRef") in usd:
                cash.append((fact, _CASH[concept]))
        elif (
            concepts is _DURATION
            and "amortiz" in concept.lower()
            and namespace.startswith(("https://", "http://"))
            and _row_words(fact)
            == "amortization of intangible assets and product certification costs"
        ):
            field = "combined_amortization"
        elif (
            concepts is _INSTANT
            and concept == "EntityCommonStockSharesOutstanding"
            and re.fullmatch(r"http://xbrl[.]sec[.]gov/dei/[0-9]{4}", namespace)
        ):
            field = "cover_shares"
        elif (
            concepts is _DURATION
            and namespace.startswith(("https://", "http://"))
            and concept
            == "PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents"
        ):
            row = next(fact.iterancestors("{*}tr"), None)
            if row is None or not re.search(
                r"cash dividends and dividend equivalents",
                " ".join(row.itertext()),
                re.IGNORECASE,
            ):
                continue
            field = "common_dividends_with_equivalents"
        elif concepts is _INSTANT and namespace.startswith(("https://", "http://")):
            if listed and concept == "SharesOutstandingAsConvertedBasis":
                count = _converted_common_shares(fact, classes, listed, cik, end, units)
                if (
                    count
                    and values.setdefault("converted_common_shares", count) != count
                ):
                    raise ValueError("Conflicting converted common shares")
                continue
            field = _COMBINED.get(concept)
            if concept.startswith("LongTermDebtExcludingCurrentMaturities"):
                row = next(fact.iterancestors("{*}tr"), None)
                if row is not None and re.search(
                    r"long[- ]term debt\b", " ".join(row.itertext()), re.IGNORECASE
                ):
                    field = "additional_noncurrent_debt"
        else:
            continue
        if not field:
            continue
        if (
            concept in EQUITY_FIELDS
            and fact.get(_NIL) in ("true", "1")
            and not "".join(fact.itertext()).strip()
        ):
            continue
        expected = (
            field.split("_")[-1] if field.endswith(("_shares", "_eps")) else "usd"
        )
        if field == "closing_price" or field.endswith("_per_share"):
            expected = "eps"
        if field == "statutory_tax_rate":
            expected = "pure"
        if units.get(fact.get("unitRef")) != expected:
            continue
        if concepts is _PER_SHARE:
            field = "listed_" + field
        if field in ("additional_noncurrent_debt", "debt_noncurrent"):
            table = next(fact.iterancestors("{*}table"), None)
            noncurrent_rows.setdefault(table, set()).add(field)
        if field in ("pretax_income", "pretax_before_affiliates"):
            pretax.append(fact)
        if field in ("parent_equity", "consolidated_equity"):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None:
                equity_tables.add(table)
        if field in ("operating_cash_flow", "depreciation", "combined_amortization"):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None and (
                field != "depreciation" or _row_words(fact) == "depreciation"
            ):
                da_tables.setdefault(table, set()).add(field)
        if field in ("investing_cash_flow", "continuing_investing_cash_flow"):
            investing.append(fact)
        if field in ("total_assets", "total_liabilities", "finance_leases"):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None:
                if field == "total_assets":
                    balance_tables.add(table)
                else:
                    tables.add(table)
        if field == "short_term_borrowings":
            paragraph = next(fact.iterancestors("{*}p", "{*}div"), None)
            if paragraph is not None and re.search(
                r"\btotal short[- ]term debt [^.]{0,160}?(?:consisted of|includes?) current maturities of long[- ]term debt\b",
                " ".join(" ".join(paragraph.itertext()).split()),
                re.IGNORECASE,
            ):
                field = "debt_current"
        if field == "scheduled_maturities" and not _reconciles_maturities(
            fact, namespace
        ):
            continue
        if field == "commercial_paper" and _paper_limit(fact, root):
            continue
        if field in ("current_finance_leases", "noncurrent_finance_leases"):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None:
                labels = lease_locations.setdefault(table, {})
                label = _row_words(fact).replace("non current", "noncurrent")
                if labels.setdefault(field, label) != label:
                    labels[field] = ""
        if field == "cost_of_revenue":
            label = _row_words(fact)
            if label == "inventory cost of sales":
                continue
            if label == "cost of goods sold":
                table = next(fact.iterancestors("{*}table"), None)
                if table is not None and any(
                    n.get("name", "").endswith(":FinancingInterestExpense")
                    for n in table.iter(_IX + "nonFraction")
                ):
                    continue
        if concept == "RevenuesNetOfInterestExpense":
            total_revenue = True
        if concept == "Revenues" and field == "revenue":
            row = next(fact.iterancestors("{*}tr"), None)
            if row is not None and re.match(
                r"(?:total (?:operating )?|(?:consolidated )?sales and other operating )revenues?\b",
                " ".join(" ".join(row.itertext()).split()),
                re.IGNORECASE,
            ):
                total_revenue = True
        if concept == "InterestIncomeExpenseNet" and not _row_words(fact):
            paragraph = next(fact.iterancestors("{*}p", "{*}div"), None)
            if paragraph is not None:
                note = " ".join(" ".join(paragraph.itertext()).lower().split())
                if (
                    note.startswith(("interest income ", "interest income,"))
                    and "recognized in other non-operating" in note
                    and "of interest income" in note
                ):
                    field = "separate_interest_income"
        if concept == "InterestIncomeExpenseNonoperatingNet":
            row = next(fact.iterancestors("{*}tr"), None)
            if row is None or not re.match(
                r"(?:net interest\b|interest(?:\W+(?:income|expense))*\W+net\b)",
                " ".join(row.itertext()).strip(),
                re.IGNORECASE,
            ):
                continue
        if field == "finance_lease_depreciation" and not _separate_lease_depreciation(
            fact
        ):
            continue
        if field == "da":
            if (
                amortization_members
                and _row_words(fact) == "total depreciation amortization and impairment"
            ):
                amount = _split_amortization(fact, contexts, amortization_members, usd)
                if amount is not None:
                    amortizations.add(amount)
            field = _da_source(fact, concept, contexts, usd)
        if not field:
            continue
        value = _amount(fact, field)
        if field in ("interest_expense", "interest_income_expense_net") and _row_words(
            fact
        ) in ("net interest expense", "interest expense net"):
            if field == "interest_expense":
                field = "interest_income_expense_net"
                value = -value
            elif value > 0:
                continue
        decimals = fact.get("decimals", "")
        places = int(decimals) if re.fullmatch(r"-?[0-9]+", decimals) else None
        if decimals == "INF":
            places = float("inf")
        seen = precision.setdefault(field, {})
        for (tag, prev), other in seen.items():
            if other == value:
                continue
            if (
                tag != concept
                or prev is None
                or places is None
                or prev == places
                or abs(value - other) > Decimal("0.5").scaleb(-min(prev, places))
            ):
                raise ValueError(f"Conflicting {field} facts")
        if not seen or (
            places is not None
            and all(prev is None or prev < places for _, prev in seen)
        ):
            values[field] = value
            if field in {"basic_eps", "diluted_eps"}:
                eps_scales[field] = int(fact.get("scale", "0"))
        seen[concept, places] = value

    for field, scale in eps_scales.items():
        if scale <= 0 or not values[field]:
            continue
        shares = values.get(field.replace("_eps", "_shares"))
        income = values.get("parent_net_income")
        if (
            not shares
            or shares < 0
            or income is None
            or values.get("common_income", income) != income
            or values.get("preferred_income_claim")
            or values.get("preferred_dividends")
        ):
            del values[field]
            continue
        per_share = income / shares
        printed = values[field].scaleb(-scale)
        half = Decimal("0.5").scaleb(printed.as_tuple().exponent)
        if abs(printed - per_share) <= half:
            values[field] = printed
        elif abs(values[field] - per_share) > half:
            del values[field]

    separate = values.pop("separate_interest_income", None)
    if separate is not None:
        if (
            "interest_income_expense_net" in values
            and values["interest_income_expense_net"] <= 0 <= separate
        ):
            values["interest_income_expense_net"] += separate
        elif values.setdefault("interest_income", separate) != separate:
            raise ValueError("Conflicting interest income facts")
    if len(splits) == 1 and (ratio := splits.pop()[1]) > 0:
        values["stock_split_ratio"] = ratio
    _financial_revenue(values, income_rows, net_revenue_tables)
    if len(amortizations) == 1:
        values.setdefault("intangible_amortization", amortizations.pop())
    amortization = values.pop("combined_amortization", None)
    if amortization is not None and any(len(rows) == 3 for rows in da_tables.values()):
        combined = values["depreciation"] + amortization
        if values.setdefault("cash_flow_da", combined) != combined:
            raise ValueError("Conflicting cash_flow_da facts")
    face = {
        table
        for table, rows in income_rows.items()
        if "IncomeTaxExpenseBenefit" in rows
        and ("InterestExpense" in rows or "InterestExpenseNonoperating" in rows)
    }
    if "interest_expense" in values and "operating_interest_expense" not in values:
        for table in face:
            rows = income_rows[table]
            if (
                {"Revenues", "InterestExpense", "CostsAndExpenses"} <= set(rows)
                and rows.index("Revenues")
                < rows.index("InterestExpense")
                < rows.index("CostsAndExpenses")
                and "OperatingIncomeLoss" not in rows
            ):
                values["operating_interest_expense"] = values.pop("interest_expense")
                break
    interest_tables = [
        table
        for table, rows in income_rows.items()
        if not _INTEREST_TABLE_TAGS.isdisjoint(rows)
    ]
    if interest_tables and values.keys().isdisjoint(
        {"interest_income", "interest_income_expense_net"}
    ):
        candidates = [
            _statement_interest(table, contexts, usd) for table in interest_tables
        ]
        if all(candidate == candidates[0] for candidate in candidates) and all(
            values.get(k, v) == v for k, v in candidates[0].items()
        ):
            values.update(candidates[0])
    if (
        other_totals
        and "interest_expense" in values
        and values.keys().isdisjoint({"interest_income", "interest_income_expense_net"})
    ):
        offsets = set()
        for group in other_totals.values():
            if len(group) < 2:
                continue
            targets = {
                _amount(item, "other_income") for table, item in group if table in face
            }
            if len(targets) != 1:
                continue
            for table, item in group:
                if table not in face and _amount(item, "other_income") in targets:
                    offsets.add(
                        _note_interest(table, item, contexts, interest_members, usd)
                    )
        offsets.discard(None)
        if len(offsets) == 1:
            values["interest_income"] = offsets.pop()
    if "operating_income" not in values:
        statements = [
            rows
            for anchor in pretax
            if (rows := _operating_rows(anchor, contexts, usd))
        ]
        if statements and all(rows == statements[0] for rows in statements):
            values.update(statements[0])
    if "additional_noncurrent_debt" in values and not any(
        len(noncurrent_rows.get(table, ())) == 2 for table in balance_tables
    ):
        values.pop("additional_noncurrent_debt")
    if cash and "cash_and_equivalents" not in values:
        values.update(_cash_fallback(cash, balance_tables))
    if "total_liabilities" in values:
        if segments and "current_liabilities" in values:
            splits = {
                _segment_debt(table, values, contexts, segments, usd)
                for table in tables
            }
            splits.discard(None)
            if len(splits) == 1:
                due, long = splits.pop()
                if (
                    due != values.get("debt_current", due)
                    or long != values.get("debt_noncurrent", long)
                    or long != values.get("debt_and_leases", long)
                ):
                    raise ValueError("Conflicting segment debt facts")
                values["debt_current"] = due
                values["debt_and_leases"] = long
        elif "current_liabilities" not in values:
            _unclassified_borrowings(tables, values, contexts, usd)
    if "current_liabilities" in values and values.keys().isdisjoint(
        {"debt_noncurrent", "noncurrent_debt_with_leases", "debt_and_leases"}
    ):
        pairs = {
            _classified_borrowings(t, values, contexts, usd) for t in balance_tables
        }
        pairs.discard(None)
        if len(pairs) == 1:
            due, later = pairs.pop()
            if due is not None and values.setdefault("debt_current", due) != due:
                raise ValueError("Conflicting current borrowings")
            values["debt_noncurrent"] = later
    if values.keys().isdisjoint({"ppe_purchases", "productive_asset_purchases"}):
        for anchor in investing:
            rows = _investment_rows(anchor, contexts, usd)
            for key in _capital_components(rows.keys()):
                if values.setdefault(key, rows[key]) != rows[key]:
                    raise ValueError(f"Conflicting {key} facts")
    if duration is _DURATION and not any(
        "dividend" in k and "preferred" not in k for k in values
    ):
        if declarations and "diluted_eps" in values:
            dividends = _quarterly_declarations(
                declarations, periods, units, cik, start, end
            )
            if dividends is not None:
                values["summed_dividend_per_share"] = dividends
        if equity_tables and "summed_dividend_per_share" not in values:
            first = start
            if investing:
                for anchor in investing:
                    equity_tables.update(anchor.iterancestors("{*}table"))
            elif len(windows) == 1:
                first, tables = windows.popitem()
                equity_tables.update(tables)
            if _no_common_distribution(equity_tables, periods, cik, first, end, usd):
                values["estimated_common_dividends_paid"] = Decimal(0)
    if "cover_shares" in values:
        values.setdefault("common_shares", values.pop("cover_shares"))
    if (
        "common_shares" not in values
        and not {"issued_shares", "treasury_shares"} <= values.keys()
    ):
        pairs = set()
        outstanding = set()
        for row in share_rows.values():
            outstanding.update(row.get("common_shares", ()))
            issued = row.get("issued_shares", ())
            if "issued_shares" in values and row.get("component_shares") == {
                values["issued_shares"]
            }:
                issued = (values["issued_shares"],)
            pairs.update((i, t) for i in issued for t in row.get("treasury_shares", ()))
        if len(pairs) == 1:
            issued, treasury = pairs.pop()
            if (
                values.get("issued_shares", issued) == issued
                and values.get("treasury_shares", treasury) == treasury
            ):
                values.update(issued_shares=issued, treasury_shares=treasury)
        elif not pairs and len(outstanding) == 1 and "treasury_shares" not in values:
            values["common_shares"] = outstanding.pop()
    if (
        class_items
        and values.keys().isdisjoint({"common_shares", "converted_common_shares"})
        and not {"issued_shares", "treasury_shares"} <= values.keys()
    ):
        count = _common_class_count(
            class_items, units, start, values.get("basic_shares"), listed
        )
        if count:
            values["pooled_common_shares"] = count
    for field in _PER_SHARE.values():
        if "listed_" + field in values:
            values.setdefault(field, values.pop("listed_" + field))
    if lease_locations or "finance_leases" in values:
        _locate_leases(
            values,
            lease_locations,
            tables | (noncurrent_rows.keys() - {None}),
            contexts,
            usd,
        )
    _prefer_debt_split(values, precision)
    if "contract_revenue" in values:
        contracts = values.pop("contract_revenue")
        if values.setdefault("revenue", contracts) != contracts and not total_revenue:
            raise ValueError("Conflicting revenue facts")
    if "tax_inclusive_revenue" in values:
        values.setdefault("revenue", values.pop("tax_inclusive_revenue"))
    if "cost_of_revenue" not in values and "revenue" in values:
        costs = {_split_cost(rows, values["revenue"]) for rows in sales_tables.values()}
        costs.discard(None)
        if len(costs) == 1:
            values["cost_of_revenue"] = costs.pop()
    return values


def _split_cost(rows, revenue):
    if len(rows) != 4 or len({tag for _, tag, _ in rows}) != 2:
        return None
    amounts = {}
    for member, tag, fact in rows:
        field = _SALES[tag]
        key = "cost" if field == "cost_of_revenue" else "sales"
        if (member, key) in amounts or re.search(
            r"exclu(?:ding|sive)|before depreciation", _row_words(fact)
        ):
            return None
        try:
            amounts[member, key] = _amount(fact, field)
        except ValueError:
            return None
    if amounts["ProductMember", "sales"] + amounts["ServiceMember", "sales"] == revenue:
        return amounts["ProductMember", "cost"] + amounts["ServiceMember", "cost"]
    return None
