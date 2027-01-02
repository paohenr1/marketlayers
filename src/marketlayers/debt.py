import re

from .models import LOAN_PARTS, reconciles

IFRS_LEASES = {
    "ifrs_leases": "LeaseLiabilities",
    "ifrs_current_leases": "CurrentLeaseLiabilities",
    "ifrs_noncurrent_leases": "NoncurrentLeaseLiabilities",
}

TAGS = {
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
    **IFRS_LEASES,
}

PRINCIPAL_SCHEDULE = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"

CURRENT_LOANS = (
    r"(?:short.term (?:borrowings|loans?|debts?)|lines? of credit) (?:and|including) "
    r"(?:the )?current (?:portion|maturities) of (?:long.term (?:debts?|loans?|borrowings)|term loans)"
)
COMBINED = re.compile(CURRENT_LOANS)

LEASES = {
    "current_finance_leases": "other_current_leases",
    "noncurrent_finance_leases": "other_noncurrent_leases",
}

IN_DEBT = {
    "current_maturities": ("current_maturities_with_leases", "current_finance_leases"),
    "short_term_borrowings": ("combined_current", "current_finance_leases"),
    "debt_current": ("combined_current", "current_finance_leases"),
    "debt_noncurrent": ("noncurrent_debt_with_leases", "noncurrent_finance_leases"),
}

_LOAN = (
    r"(?:(?:interest.bearing|finance|financial|bank|senior|secured|unsecured|convertible|exchangeable"
    r"|(?:junior )?subordinated|term|government|promissory|revolving) )*"
    r"(?:loans?|mortgages?|borrowings?|borrowed money|debentures?|(?:[\w-]+ )?(?:convertible debentures?|bonds?(?: mortgages)?)"
    r"|(?:loan )?notes?|debts?|indebtedness(?: to related parties)?|interest.bearing liabilities|credit lines?|(?:operating |pre-?payment |credit |debt )?facilit(?:y|ies))"
    r"(?: payables?| net| liabilit(?:y|ies)| (?:loan )?facilit(?:y|ies)| - liability component)?"
)
_TERM = r"non[- ]?current|current|long.term|short.term"
_SECTION = re.compile(
    r"(?:current|non-? ?current|long.term)(?: liabilities)?|short.term"
)
LOAN_ROW = re.compile(
    rf"(?:({_TERM}) (?:(?:portion|maturities) (?:of|on) )?)?"
    rf"(?:long.term )?({_LOAN}(?: (?:and|&) (?:(?:current portion of )?(?:long.term )?{_LOAN}"
    r"|other (?:long.term )?debt|conversion feature|financing(?: obligations)?))?)"
    r"(?: (?:- )?(non[- ]?current|current)(?: portion)?| and short.term (?:borrowings|debt))?"
)
BORROWING_TOTAL = re.compile(
    r"(?:(?:finance )?debt|borrowings|interest.bearing liabilities|loans and borrowings?|debt and financing(?: obligations)?)(?: net)?"
)
_CURRENT_TOTAL = re.compile("total current " + BORROWING_TOTAL.pattern)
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


def includes_leases(label):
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


LIABILITY_GROUP = re.compile(r"(?:total )?((?:non-? ?current|current) liabilities)")
_PREFIX = re.compile(rf"({_TERM}) ")


def combined_field(label, current):
    if current is None:
        if not (match := _PREFIX.match(label)):
            return "unclassified_borrowings"
        current = match[1].startswith(("current", "short"))
    return "combined_current" if current else "combined_noncurrent"


def finance_lease(section):
    if group := LIABILITY_GROUP.fullmatch(section):
        return (
            "current_finance_leases"
            if group[1].startswith("current")
            else "noncurrent_finance_leases"
        )


def classify_row(label, section):
    liabilities = "liabilities" in section
    if loan := LOAN_ROW.fullmatch(label):
        maturity = loan[3] or loan[1]
        term = maturity or section
        part = not BORROWING_TOTAL.fullmatch(loan[2])
        if term.startswith("long") and section == "current liabilities":
            return "current_maturities", part
        if term.startswith("financial liabilities"):
            return "other_borrowings", True
        if term == "liabilities":
            return _loan_field(None, part), part
        if maturity or _SECTION.fullmatch(term):
            current = term.startswith(("current", "short"))
            if current:
                part = part or "portion" in label or "maturities" in label
            elif liabilities and term.startswith("long"):
                part = True
            return _loan_field(current, part), part
    if liabilities and (name := borrowing_field(label)):
        if name == "borrowings_with_leases":
            current = section.startswith("current") if "current" in section else None
            return combined_field(label, current), False
        return name, True
    return None, False


def borrowing_field(label, tag=""):
    if includes_leases(label):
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
        if COMBINED.fullmatch(label):
            return "captioned_loan"
        if re.fullmatch(r"total (?:other )?short term borrowings", label):
            return "short_term_borrowings"
        dated = _MATURITY_TAG.search(tag)
        if (
            dated
            and " to " in label
            and (field := BORROWING_LABELS.get(label.partition(" to ")[0]))
        ):
            return field
        if CLASSIFIED_LOAN.fullmatch(tag):
            if "accounts payable" in label or (
                tag.startswith("Other") and not _LOAN_WORD.search(label)
            ):
                return
            return "classified_loan"
        if label in BORROWING_LABELS and "Excluding" not in tag:
            return "captioned_loan"
        if dated and "CurrentAndNon" not in tag and LOAN_ROW.fullmatch(label):
            return "classified_loan"
    if re.fullmatch(
        r"(?:revolving )?(?:credit facilit(?:y|ies)|lines? of credit)", label
    ):
        return "drawn_credit"
    if _BORROWING.fullmatch(label):
        return (
            "other_secured_financings" if "repurchase" in label else "other_borrowings"
        )


LABELS = {
    "short_term_borrowings": r"short.term (?:bank )?(?:borrowings?|loans?|debts?)|bank indebtedness",
    "other_short_term_borrowings": r"other short.term borrowings",
    "finance_leases": r"finance leases|finance lease liabilities",
    "current_finance_leases": r"current obligations related to finance leases|finance lease liabilities current(?: portion)?",
    "noncurrent_finance_leases": r"long.term obligations related to finance leases|finance lease liabilities non[- ]?current",
    "current_maturities": r"long.term (?:debt|borrowings) due within (?:one|1) year|current install?ments? of long.term debt",
    "total_debt": r"total (?:borrowings|debt)",
    "long_term_borrowings": r"(?:total )?long.term debt \(including current portion\)",
    "combined_current": CURRENT_LOANS,
    "debt_noncurrent": r"long.term (?:loans?|borrowings|debt) net of current (?:portion|maturities)",
}

_NOTES = re.compile(
    r"(?:(?P<senior>Senior)|Junior|(?:Junior)?Subordinated)(?:Notes|Debentures)(?:AndOtherDebt)?"
)
CLASSIFIED_LOAN = re.compile(
    r"(?:Convertible|Senior|Secured|Other|JuniorSubordinated)?"
    r"(?:LongTerm(?:Notes(?:Payable|AndLoans)?|Loans(?:Payable|FromBank)|LineOfCredit)"
    r"|(?:LongTerm)?(?:Debt|Notes(?:AndLoansPayable)?|(?:Notes|Loans)Payable(?:ToBank)?|Lines?OfCredit)(?:Noncurrent|Current))"
    r"|ShortTerm(?:Debt|BankLoansAndNotesPayable|BorrowingsAndLongTermDebtCurrent)"
    r"|Lines?OfCreditAndTermLoans(?:Noncurrent|Current)Maturities"
)
SHORT_LOANS = {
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

SPLIT_DEBT = {
    *IN_DEBT,
    *LEASES,
    "total_debt",
    "long_term_borrowings",
    "notes_payable",
    "current_maturities_with_leases",
    "noncurrent_debt_with_leases",
}
BALANCES = {
    "current_maturities",
    "debt_noncurrent",
    "noncurrent_debt_with_leases",
}
FIELDS = (
    _NONCURRENT.keys()
    | IN_DEBT.keys()
    | {"current_maturities_with_leases", "total_debt", "unclassified_borrowings"}
)
ROWS = (
    FIELDS
    | LOAN_PARTS
    | SPLIT_DEBT
    | {
        "classified_loan",
        "captioned_loan",
        "borrowings_with_leases",
        "commercial_paper",
    }
)
_SHORT_DEBT = {"short term debt", "short term debt obligations"}
_MATURITIES = {"debt_current", "current_maturities", "current_maturities_with_leases"}
BORROWING_LABELS = {
    "short term debt": "debt_current",
    "short term borrowings": "short_term_borrowings",
    "long term borrowings": "debt_noncurrent",
    "term borrowings": "debt_noncurrent",
    "other short term borrowings": "other_short_term_borrowings",
    "long term debt": "debt_noncurrent",
}
DUE_TAGS = {tag for name in _MATURITIES for tag in TAGS[name].split()}
_DUE = ("current portion", "current maturities")
_TERM_TOTAL = ("total long term debt", "total including current portion of")
_DUE_LABELS = {
    "short term debt and current maturities of long term debt",
    "debt maturing within one year",
    "debt due within one year",
}
LEASE_DEBT_LABELS = {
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


def other_liabilities(label):
    return "other" in label and "liabilities" in label


LONG_TERM = ("long term debt", "long term borrowings")

TOTALS = {"total_debt", "debt_and_leases", "unclassified_borrowings"}
_OTHER_LOANS = {"other_borrowings", "other_secured_financings"}
LOAN_ROWS = _OTHER_LOANS | {"classified_loan", "other_short_term_borrowings"}
LOAN_CAPTIONS = LOAN_PARTS | {"captioned_loan"}
LOANS = LOAN_ROWS | LOAN_CAPTIONS | {"combined_current", "unclassified_borrowings"}
BORROWINGS = ROWS | LOANS
AMOUNTS = BORROWINGS | IFRS_LEASES.keys() | {"finance_leases"}
LEASE_LABEL = re.compile("(?:finance|capital) lease")


def _loan_part(name, tag, tags, current, label):
    if current is not None and "RelatedPart" in tag and tags & SHORT_LOANS:
        return "additional_current_debt" if current else "additional_noncurrent_debt"
    if current:
        if "ShortTermBorrowings" in tags:
            if not label:
                return None
            if tag.startswith("ShortTerm") and tag not in SHORT_LOANS:
                return "additional_current_debt"
        if label.startswith(_DUE):
            return "current_maturities"
    elif current is None:
        if name in _OTHER_LOANS:
            return name
        current = re.search(r"ShortTerm|(?<!Non)(?<!NetOf)Current", tag)
    if current and (tags & DUE_TAGS or "OtherShortTermBorrowings" in tags):
        if "CommercialPaper" in tags:
            return "other_short_term_borrowings"
        return "short_term_borrowings"
    return _loan_field(bool(current), not tag.startswith("ShortTerm"))


def classify_balance(name, label, tags, current):
    label = label.removesuffix(" note").removesuffix(" net")
    if label.startswith(_DUE) and (
        name == "total_debt" or name == "debt_current" and tags & SHORT_LOANS
    ):
        return "current_maturities"
    if name == "total_debt" and label in LONG_TERM:
        return "debt_noncurrent"
    if name in _NONCURRENT:
        later = current is False or current is None and tags & SHORT_LOANS
        if label in {"total debt", "total borrowings", "total borrowed funds"} or (
            label == "debt" and not later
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
        and not tags & DUE_TAGS
        and (
            label in _SHORT_DEBT
            or label.startswith("current portion of long term debt")
        )
        and not any("Current" in t and CLASSIFIED_LOAN.fullmatch(t) for t in tags)
    ):
        return "debt_current"
    if (
        name in _MATURITIES
        and label in _DUE_LABELS
        and "LongTermDebtAndCapitalLeaseObligations" in tags
    ):
        return "combined_current"
    return name


def classify_note(name, label, value, table):
    tags = table.keys()
    if PRINCIPAL_SCHEDULE in tags:
        if name in _NONCURRENT and "carrying" not in label:
            return None
        if (
            name == "unclassified_borrowings"
            or name == "total_debt"
            and "debt" not in label
        ):
            return None
    if name == "unclassified_borrowings":
        if (
            re.fullmatch(r"total (?:debt|borrowings) net(?: of .*costs)?", label)
            or label == "total debt"
            and (tags & SHORT_LOANS or TAGS["combined_current"] in tags)
            or label == "total"
            and "LongTermDebt" in tags
            and tags & SHORT_LOANS
        ):
            return "total_borrowings"
        return
    if name == "debt_current" and label.startswith(_DUE):
        return "current_maturities"
    due = table.get("LongTermDebtCurrent")
    if due is not None and "LongTermDebt" in tags and "FinanceLeaseLiability" in tags:
        if name in IN_DEBT:
            return IN_DEBT[name][0]
        if name == "long_term_borrowings":
            return "debt_and_leases"

    if name == "short_term_borrowings":
        if label == "total debt":
            return "total_debt"
        if "CommercialPaper" in tags and label.startswith("bank "):
            return "short_term_bank_loans"
        return "short_term_total" if label == "total" else name
    long = table.get("LongTermDebtAndCapitalLeaseObligations")
    short = table.get("ShortTermBorrowings", table.get("CommercialPaper"))
    if name == "current_maturities":
        if _CURRENT_TOTAL.fullmatch(label):
            return "debt_current"
        if reconciles(table.get(TAGS["total_debt"]), short, value, long):
            return "current_maturities_with_leases"
        return name
    later = table.get("LongTermDebtNoncurrent")
    if name == "total_debt":
        if label == "opening balance" or "including interest" in label:
            return None
        if label.startswith("balance ") and due is None and later is None:
            return None
        portion = table.get("LongTermDebtAndCapitalLeaseObligationsCurrent", due)
        if long is None and "LongTermDebtAndCapitalLeaseObligationsCurrent" in tags:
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

    term = table.get("LongTermDebt")
    combined = table.get(TAGS["debt_and_leases"])
    if name == "debt_current" and long is not None:
        total = table.get(TAGS["total_debt"])
        if any(reconciles(x, value, long) for x in (total, combined)):
            return "combined_current"
        leases = table.get("FinanceLeaseLiability")
        if leases is not None and reconciles(term, value + long, -leases):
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


ISSUED_DEBT = {"DebtSecurities", "SubordinatedLiabilities"}


def classify_loan(name, tag, tags, current, label, balance, liabilities, rank):
    if name == "captioned_loan" and current and label.startswith("long term "):
        name = "classified_loan"
    if name in LOAN_ROWS or current is not None and name in LOAN_PARTS:
        if not balance or not liabilities and tag not in ISSUED_DEBT:
            return None, False, rank
        return _loan_part(name, tag, tags, current, label), True, 1
    if balance and COMBINED.fullmatch(label):
        return "debt_current", False, -1
    if name in LOAN_CAPTIONS:
        if balance and (field := BORROWING_LABELS.get(label)):
            return field, False, 1 if field == "short_term_borrowings" else -1
        if name == "captioned_loan" or not (balance and liabilities):
            return None, False, rank
    return name, False, rank
