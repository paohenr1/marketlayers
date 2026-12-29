from collections.abc import Mapping
from decimal import Decimal

DEBT_FIELDS = {
    "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextRollingTwelveMonths": "scheduled_maturities",
    "DebtCurrent": "debt_current",
    "ShortTermBorrowings": "short_term_borrowings",
    "ShortTermBankLoansAndNotesPayable": "short_term_bank_loans",
    "CommercialPaper": "commercial_paper",
    "LongTermDebtCurrent": "current_maturities",
    "LongTermDebtNoncurrent": "debt_noncurrent",
    "LongTermDebt": "long_term_borrowings",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": "debt_including_maturities",
    "LongTermDebtAndCapitalLeaseObligations": "debt_and_leases",
    "LongTermDebtAndCapitalLeaseObligationsCurrent": "current_maturities_with_leases",
    "LongTermDebtAndCapitalLeaseObligationsNoncurrent": "noncurrent_debt_with_leases",
    "FinanceLeaseLiability": "finance_leases",
    "FinanceLeaseLiabilityCurrent": "current_finance_leases",
    "FinanceLeaseLiabilityNoncurrent": "noncurrent_finance_leases",
}


def available_cash(facts):
    if "cash_and_equivalents" in facts:
        return facts["cash_and_equivalents"]
    cash = facts.get("cash_including_restricted")
    restricted = facts.get("restricted_cash")
    if cash is not None and restricted is not None and 0 <= restricted <= cash:
        return cash - restricted
    return None


def debt_metrics(facts: Mapping[str, int | Decimal]) -> dict[str, Decimal]:
    if facts.get("conflicting_lease_locations"):
        return {}
    if "unclassified_borrowings" in facts:
        return _totals(facts, {}, Decimal(facts["unclassified_borrowings"]))
    if "deposits" in facts and "current_liabilities" not in facts:
        return {}
    short = facts.get("short_term_borrowings")
    if short is None and (
        "short_term_bank_loans" in facts or "commercial_paper" in facts
    ):
        short = facts.get("short_term_bank_loans", 0) + facts.get("commercial_paper", 0)
    due = facts.get("current_maturities_with_leases", facts.get("current_maturities"))
    if due is None and "debt_including_maturities" in facts:
        due = facts.get("scheduled_maturities")
    current = facts.get("debt_current")
    if current is None and (due is not None or short is not None):
        current = (short or 0) + (due or 0)
    long = facts.get("noncurrent_debt_with_leases", facts.get("debt_noncurrent"))
    combined = facts.get("debt_and_leases")
    borrowings = facts.get("long_term_borrowings")
    if "additional_noncurrent_debt" in facts:
        if long is None or borrowings != long + facts["additional_noncurrent_debt"] + (
            due or 0
        ):
            return {}
        long += facts["additional_noncurrent_debt"]
    lease_due = facts.get("current_finance_leases")
    lease_long = facts.get("noncurrent_finance_leases")
    leases = facts.get("finance_leases")
    if current is not None and current < (due or 0):
        return {}
    if (
        lease_due is not None
        and lease_long is not None
        and leases is not None
        and lease_due + lease_long != leases
        and not (
            combined is not None
            and "current_maturities_with_leases" in facts
            and "debt_including_maturities" in facts
            and "debt_current" in facts
        )
    ):
        return {}
    if "combined_current" in facts or "combined_noncurrent" in facts:
        if (
            current is None
            or borrowings is None
            or lease_due is None
            or lease_long is None
        ):
            return {}
        if (
            current + lease_due != facts.get("combined_current")
            or borrowings + lease_long != facts.get("combined_noncurrent")
            or long not in (None, borrowings)
        ):
            return {}
        current, long = facts["combined_current"], facts["combined_noncurrent"]
    elif "other_current_leases" in facts or "other_noncurrent_leases" in facts:
        first = facts.get("other_current_leases")
        last = facts.get("other_noncurrent_leases")
        if (
            first is None
            or last is None
            or (leases is not None and first + last != leases)
            or "debt_noncurrent" not in facts
            or "noncurrent_debt_with_leases" in facts
            or "current_maturities_with_leases" in facts
            or combined is not None
        ):
            return {}
        current = (current or 0) + first
        long += last
    elif combined is not None:
        if long not in (None, combined):
            return {}
        inclusive = facts.get("debt_including_maturities")
        if (
            inclusive is None
            and "current_maturities_with_leases" not in facts
            and long is None
        ):
            inclusive = borrowings
        if "debt_discount" in facts:
            if (
                None in (due, lease_due, leases, inclusive)
                or not 0 <= lease_due <= leases
                or "debt_current" in facts
                or "current_maturities_with_leases" in facts
            ):
                return {}
            inclusive -= facts["debt_discount"]
            due += lease_due
            current += lease_due
        if inclusive is not None and due is not None and inclusive != combined + due:
            return {}
        long = combined
    elif (lease_due or lease_long or leases) and not (
        "noncurrent_debt_with_leases" in facts
        and "current_maturities_with_leases" in facts
    ):
        return {}

    result = {}
    if current is not None:
        result["current_debt"] = Decimal(current)
    if long is not None:
        result["long_term_debt"] = Decimal(long)
        total = Decimal(long) + (current or 0)
    elif "debt_including_maturities" in facts and "debt_current" not in facts:
        total = Decimal(facts["debt_including_maturities"]) + (short or 0)
        if due is None:
            result.pop("current_debt", None)
        elif 0 <= due <= facts["debt_including_maturities"]:
            result["long_term_debt"] = Decimal(facts["debt_including_maturities"]) - due
        else:
            return {}
    else:
        total = None
    return _totals(facts, result, total)


def _totals(facts, result, total):
    liabilities = facts.get("total_liabilities")
    current = facts.get("current_liabilities")
    due = result.get("current_debt", 0)
    if current is not None and due > current:
        return {}
    if liabilities is not None and (
        (total if total is not None else due) > liabilities
        or result.get("long_term_debt", 0) > liabilities - (current or 0)
    ):
        return {}
    if total is None:
        return result
    result["total_debt"] = total
    if (cash := available_cash(facts)) is not None:
        result["net_debt"] = total - cash
    if facts.get("total_assets"):
        result["debt_to_assets"] = total / facts["total_assets"]
    return result
