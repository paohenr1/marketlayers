import re
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple

from lxml import etree

from .debt import DEBT_FIELDS
from .earnings import EARNINGS_FIELDS

_X = "{http://www.xbrl.org/2003/instance}"
_IX = "{http://www.xbrl.org/2013/inlineXBRL}"
_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"
_LEGACY = "http://www.xbrl.org/inlineXBRL/transformation/2015-02-26"
_TRANSFORMS = {
    "http://www.xbrl.org/inlineXBRL/transformation/2020-02-12",
    "http://www.xbrl.org/inlineXBRL/transformation/2022-02-16",
}
_GAAP = re.compile(r"http://fasb[.]org/us-gaap/[0-9]{4}")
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


_DURATION = {
    **_SALES,
    **EARNINGS_FIELDS,
    "GrossProfit": "gross_profit",
    "OperatingIncomeLoss": "operating_income",
    "NetIncomeLoss": "parent_net_income",
    "NetCashProvidedByUsedInOperatingActivities": "operating_cash_flow",
    "NetCashProvidedByUsedInInvestingActivities": "investing_cash_flow",
    "NetCashProvidedByUsedInFinancingActivities": "financing_cash_flow",
    "PaymentsToAcquirePropertyPlantAndEquipment": "ppe_purchases",
}
_INSTANT = {
    **DEBT_FIELDS,
    "Assets": "total_assets",
    "AssetsCurrent": "current_assets",
    "Liabilities": "total_liabilities",
    "LiabilitiesCurrent": "current_liabilities",
    "CashAndCashEquivalentsAtCarryingValue": "cash_and_equivalents",
    "StockholdersEquity": "parent_equity",
}


class Sales(NamedTuple):
    revenue: Decimal
    cost_of_revenue: Decimal


def _name(node, value):
    prefix, _, local = value.partition(":")
    return node.nsmap.get(prefix, ""), local


def _amount(fact, field):
    text = "".join(fact.itertext()).strip()
    if _NIL in fact.attrib or any(
        child.tag not in ("span", "{http://www.w3.org/1999/xhtml}span")
        and not (
            child.tag == _IX + "nonFraction"
            and child.get("name") == fact.get("name")
            and child.get("format") == fact.get("format")
            and _NIL not in child.attrib
        )
        for child in fact.iterdescendants()
    ):
        raise ValueError("Expected a plain numeric fact")
    if "format" in fact.attrib:
        namespace, transform = _name(fact, fact.get("format"))
        if (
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
    document: bytes, *, cik: str, start: str, end: str
) -> dict[str, Decimal]:
    """Return available US GAAP dollar amounts for a period and its closing date."""
    return _read(document, cik, start, end, _DURATION, _INSTANT)


def read_sales(document: bytes, *, cik: str, start: str, end: str) -> Sales:
    """Require both revenue and cost of revenue for the specified period."""
    values = _read(document, cik, start, end, _SALES, {})
    for field in Sales._fields:
        if field not in values:
            raise ValueError(f"No matching USD fact for {field}")
    return Sales(**values)


def _read(document, cik, start, end, duration, instant):
    if not re.fullmatch("[0-9]{10}", cik) or date.fromisoformat(
        start
    ) > date.fromisoformat(end):
        raise ValueError("Expected a ten-digit CIK and an ordered date range")
    return _values(*_parse(document), cik, start, end, duration, instant)


def _xml(document):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    root = etree.fromstring(document, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Document type declarations are unsupported")

    return root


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
    return root, contexts, locations


class Filing(NamedTuple):
    cik: str
    start: str
    end: str
    facts: dict[str, Decimal]


def read_filing(document: bytes, *, annual_report: bytes | None = None) -> Filing:
    """Read the cover duration and closing balances, including year-to-date periods."""
    root, contexts, locations = _parse(document, annual_report)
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
        if period is None and field == "EntityCentralIndexKey":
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
        if "continuedAt" in fact.attrib:
            parts = [
                node
                for node in root.iter(_IX + "continuation")
                if node.get("id") == fact.get("continuedAt")
            ]
            if len(parts) != 1 or "continuedAt" in parts[0].attrib:
                raise ValueError("Invalid cover continuation")
            text += "".join(parts[0].itertext())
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
    return Filing(
        *selected, _values(root, contexts, locations, *selected, _DURATION, _INSTANT)
    )


def _da_source(fact, concept, contexts, usd):
    table = next(fact.iterancestors("{*}table"), None)
    if table is None:
        return "note_da" if concept == "DepreciationAndAmortization" else None
    row = next(fact.iterancestors("{*}tr"), None)
    label = " ".join(row.itertext()).lower() if row is not None else ""
    if "impairment" in label or "lease expense" in label or "and other" in label:
        return None
    if concept == "DepreciationDepletionAndAmortization" and not (
        "depreciation" in label and "amortization" in label and "depletion" not in label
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


def _unclassified_borrowings(tables, values, contexts, usd):
    debt = {
        "LineOfCredit",
        "LoansPayable",
        "NotesPayable",
        "SecuredDebt",
        "UnsecuredDebt",
        "LineOfCreditAndCommercialPaper",
        "SecuredDebtExcludingPrivatePlacement",
    }
    other = {
        "OtherLiabilities",
        "LeaseLiability",
        "DividendsPayableCurrentAndNoncurrent",
        "AccountsPayableAndAccruedLiabilitiesCurrentAndNoncurrent",
        "BelowMarketLeaseNet",
        "AccruedLiabilitiesAndOtherLiabilities",
    }
    lease_details = {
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
            if not _GAAP.fullmatch(namespace) and not (
                namespace.startswith(("http://", "https://"))
                and tag
                in {
                    "LineOfCreditAndCommercialPaper",
                    "SecuredDebtExcludingPrivatePlacement",
                    "LeaseLiability",
                }
            ):
                continue
            if tag not in relevant:
                continue
            if tag in parts:
                break
            parts[tag] = _amount(fact, tag)
        else:
            if parts.get("FinanceLeaseLiability") == values[
                "finance_leases"
            ] and not debt.intersection(parts):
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
    if len(balances) == 1 and locations.intersection(balances[0].items()):
        values["unclassified_borrowings"] = sum(
            v for k, v in balances[0].items() if k in debt
        )


def _values(root, periods, locations, cik, start, end, duration, instant):
    contexts = {
        key: instant if first is None else duration
        for key, (issuer, first, last) in periods.items()
        if issuer == cik and last == end and first in (None, start)
    }
    if instant:
        for key, (issuer, closing, label) in locations.items():
            if issuer == cik and closing == end:
                contexts[key] = {"FinanceLeaseLiability": label}
    usd = {
        unit.attrib["id"]
        for unit in root.iter(_X + "unit")
        if len(unit) == 1
        and unit[0].tag == _X + "measure"
        and _name(unit[0], (unit[0].text or "").strip())
        == ("http://www.xbrl.org/2003/iso4217", "USD")
    }
    total_revenue = False
    tables = set()
    lease_locations = {}
    precision = {}
    values = {}
    for fact in root.iter(_IX + "nonFraction"):
        concepts = contexts.get(fact.get("contextRef"))
        if not concepts or fact.get("unitRef") not in usd:
            continue
        namespace, concept = _name(fact, fact.get("name", ""))
        if _GAAP.fullmatch(namespace):
            field = concepts.get(concept)
        elif concepts is _INSTANT and namespace.startswith(("https://", "http://")):
            field = _COMBINED.get(concept)
        else:
            continue
        if field in ("total_liabilities", "finance_leases"):
            table = next(fact.iterancestors("{*}table"), None)
            if table is not None:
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
            row = next(fact.iterancestors("{*}tr"), None)
            label = (
                " ".join(" ".join(row.itertext()).lower().split())
                if row is not None
                else ""
            )
            if field == "current_finance_leases" and (
                "other current liabilities" in label
                or label.startswith("short-term financing lease liabilities")
            ):
                lease_locations[field] = "other_current_leases"
            elif field == "noncurrent_finance_leases" and (
                "other noncurrent liabilities" in label
                or label.startswith("financing lease liabilities")
            ):
                lease_locations[field] = "other_noncurrent_leases"
        if concept == "Revenues" and field == "revenue":
            row = next(fact.iterancestors("{*}tr"), None)
            if row is not None and re.match(
                r"total (?:operating )?revenues?\b",
                " ".join(" ".join(row.itertext()).split()),
                re.IGNORECASE,
            ):
                total_revenue = True
        if field == "da":
            field = _da_source(fact, concept, contexts, usd)
        if not field:
            continue
        value = _amount(fact, field)
        decimals = fact.get("decimals", "")
        places = int(decimals) if re.fullmatch(r"-?[0-9]+", decimals) else None
        if field in values:
            previous, tag = precision[field]
            if previous is None or places is None or tag != concept:
                if values[field] != value:
                    raise ValueError(f"Conflicting {field} facts")
                continue
            common = min(previous, places)
            if round(values[field], common) != round(value, common):
                raise ValueError(f"Conflicting {field} facts")
            if previous >= places:
                continue
        precision[field] = places, concept
        values[field] = value

    if (
        "current_liabilities" not in values
        and "finance_leases" in values
        and "total_liabilities" in values
    ):
        _unclassified_borrowings(tables, values, contexts, usd)
    for field, location in lease_locations.items():
        if values.setdefault(location, values[field]) != values[field]:
            raise ValueError(f"Conflicting {field} locations")
    if "contract_revenue" in values:
        contracts = values.pop("contract_revenue")
        if values.setdefault("revenue", contracts) != contracts and not total_revenue:
            raise ValueError("Conflicting revenue facts")
    if "tax_inclusive_revenue" in values:
        values.setdefault("revenue", values.pop("tax_inclusive_revenue"))
    return values
