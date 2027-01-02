from decimal import Decimal

from .models import (
    LOAN_PARTS,
    NOTE_FIELDS,
    Filing,
    Metrics,
    Period,
    is_annual,
    reconciles,
)


def _first(facts, *names):
    for name in names:
        if name in facts:
            return facts[name]


def _add(left, right):
    if left is not None and right is not None:
        return Decimal(0) + left + right


def _less(amount, deduction):
    if amount is not None and deduction is not None:
        return Decimal(amount) - deduction


def _ratio(amount, base):
    if amount is not None and base:
        return Decimal(amount) / base


def gross_margin(revenue, cost_of_revenue):
    return _ratio(_less(revenue, cost_of_revenue), revenue)


def revenue(facts):
    if "revenue" in facts:
        return facts["revenue"]
    return _add(facts.get("net_interest_income"), facts.get("noninterest_income"))


_COST_PARTS = {"product_cost", "service_cost", "other_cost_of_revenue"}


def cost_fields(facts):
    return {k for k in facts if k in _COST_PARTS or k.startswith("direct_cost:")}


def _gross(facts, sales):
    if "gross_profit" in facts:
        return facts["gross_profit"]
    if "net_interest_income" in facts:
        return _add(facts["net_interest_income"], facts.get("noninterest_income"))
    if "cost_of_revenue" in facts:
        return _less(sales, facts["cost_of_revenue"])
    if fields := cost_fields(facts):
        return _less(sales, sum(facts[k] for k in fields))


def margin(facts):
    if "gross_margin" in facts:
        return facts["gross_margin"]
    sales = revenue(facts)
    return _ratio(_gross(facts, sales), sales)


def earnings(facts, sales, gross, *, allow_pretax):
    operating = facts.get("operating_income")
    if operating is None:
        operating = _less(sales, facts.get("costs_and_expenses"))
    if operating is None and (
        "gross_profit" in facts
        or "cost_of_revenue" in facts
        or not any(k.startswith("direct_cost:") for k in facts)
    ):
        operating = _less(gross, facts.get("operating_expenses"))
    ebit = _ebit(facts, operating)
    if operating is None and ebit is None and allow_pretax:
        operating = ebit = pretax_income(facts)
    return (
        operating if operating is not None else ebit,
        ebit if ebit is not None else operating,
    )


def parent_income(facts):
    if "parent_net_income" in facts:
        return facts["parent_net_income"]
    return _less(
        facts.get("consolidated_net_income"), facts.get("noncontrolling_income", 0)
    )


def pretax_income(facts):
    if "pretax_income" in facts:
        return facts["pretax_income"]
    income = _first(facts, "continuing_income", "consolidated_net_income")
    if income is not None and "income_tax" in facts:
        return income + facts["income_tax"]
    return _add(
        facts.get("pretax_before_affiliates"), facts.get("equity_method_income")
    )


def _ebit(facts, operating):
    if "ebit" in facts:
        return facts["ebit"]
    pretax = pretax_income(facts)
    if (
        "combined_interest_expense" in facts
        and not {"interest_expense", "interest_income_expense_net"} & facts.keys()
    ):
        return (
            operating
            if operating is not None
            else _add(pretax, facts["combined_interest_expense"])
        )
    if "operating_interest_expense" in facts or "net_interest_income" in facts:
        return pretax
    if "interest_income_expense_net" in facts:
        return _less(pretax, facts["interest_income_expense_net"])
    if "interest_expense" in facts:
        return _add(pretax, facts["interest_expense"] - facts.get("interest_income", 0))
    if operating is None:
        return _add(pretax, _first(facts, "net_finance_costs", "finance_costs"))


def amortization(facts):
    if "intangible_amortization" in facts:
        return facts["intangible_amortization"]
    return _add(facts.get("software_amortization"), facts.get("other_amortization"))


def _da(facts):
    combined = _first(
        facts, "depreciation_and_amortization", "cash_flow_da", "income_da", "note_da"
    )
    if combined is not None:
        return combined
    amort = amortization(facts)
    if "da_excluding_intangible_amortization" in facts and amort is not None:
        return facts["da_excluding_intangible_amortization"] + amort
    depreciation = facts.get("depreciation")
    if "depletion_and_amortization" in facts and depreciation is not None:
        return facts["depletion_and_amortization"] + depreciation
    if "depreciation_and_depletion" in facts:
        return facts["depreciation_and_depletion"] + (amort or 0)
    if "depletion_and_amortization" in facts:
        return facts["depletion_and_amortization"]
    if not depreciation and amort is None:
        return _sum_available(
            depreciation,
            facts.get("finance_lease_depreciation"),
            facts.get("software_amortization"),
            facts.get("other_amortization"),
        )
    return amort if depreciation is None else depreciation + (amort or 0)


_CAPEX_PARTS = {
    "utility_plant",
    "nonutility_plant",
    "property_purchases",
    "capital_improvements",
    "construction_in_progress",
    "real_estate_development",
    "tenant_improvements_and_commissions",
    "property_improvements",
}


def operating_cash_flow(facts):
    if "operating_cash_flow" in facts:
        return facts["operating_cash_flow"]
    return _add(
        facts.get("continuing_operating_cash_flow"),
        facts.get("discontinued_operating_cash_flow"),
    )


def cash_flows(facts, capex=None):
    operating = operating_cash_flow(facts)
    if capex is None and "free_cash_flow" in facts:
        return operating, facts["free_cash_flow"]
    if operating is None:
        return None, None
    if capex is None:
        purchases = _first(facts, "productive_asset_purchases", "ppe_purchases")
        capex = purchases or _first(facts, "net_capex", "combined_capex")
        if capex is None:
            parts = [
                abs(v)
                for k, v in facts.items()
                if k in _CAPEX_PARTS or k.startswith("capex:")
            ]
            capex = sum(parts) if parts else purchases
    return operating, operating - abs(capex) if capex is not None else None


def cash(facts):
    if "cash_and_equivalents" in facts:
        return facts["cash_and_equivalents"]
    if "cash" in facts:
        if "cash_equivalents" in facts:
            return facts["cash"] + facts["cash_equivalents"]
        return facts.get("period_end_cash", facts["cash"])
    unrestricted = _less(
        facts.get("cash_including_restricted"), facts.get("restricted_cash", 0)
    )
    if unrestricted is not None and unrestricted >= 0:
        return unrestricted
    return facts.get("period_end_cash")


def parent_equity(facts):
    if "parent_equity" in facts:
        return facts["parent_equity"]
    return _less(
        facts.get("consolidated_equity"), facts.get("noncontrolling_equity", 0)
    )


def _sum_available(*values):
    total = None
    for value in values:
        if value is not None:
            total = value if total is None else total + value
    return total


def _lease_balances(total, current, long):
    if total is None:
        if current is None and long is None:
            return None, None, None
        total = (current or 0) + (long or 0)
    elif total:
        if current is None:
            current = _less(total, long)
        elif long is None:
            long = total - current
    if min(current or 0, long or 0) < 0 or total == 0 and (current or long):
        current = long = None
    return current, long, total


def _debt_balances(facts, reported, limit):
    get = facts.get
    current = _first(facts, "current_debt", "combined_current")
    long = _first(
        facts, "long_term_debt", "combined_noncurrent", "noncurrent_debt_with_leases"
    )
    due, later = get("debt_current"), get("debt_noncurrent")
    term, schedule = get("long_term_borrowings"), get("debt_and_leases")
    maturity = get("current_maturities")
    inclusive = get("current_maturities_with_leases")
    if (
        current is None
        and due is not None
        and (reconciles(inclusive, due) or reconciles(reported, due, long))
    ):
        current = due
    if None not in (current, long):
        return current, long, reported
    loans = get("total_borrowings")
    if later is None and long is None and loans is None and reported is None:
        parts = facts.keys() & LOAN_PARTS
        if parts and (term is None and schedule is None or parts & NOTE_FIELDS):
            loans = sum(facts[k] for k in parts) + get("short_term_borrowings", 0)
    current_lease, long_lease, leases = _lease_balances(
        get("finance_leases"),
        _first(facts, "current_finance_leases", "other_current_leases"),
        _first(facts, "noncurrent_finance_leases", "other_noncurrent_leases"),
    )
    if (
        long is not None
        and "long_term_debt" not in facts
        and "combined_noncurrent" not in facts
        and long == later
        and ("other_noncurrent_leases" in facts or reconciles(loans, due, later))
    ):
        long = None
    separate = current is None and long is None and inclusive is None
    total = reported
    if total is None and long is None and loans is not None:
        total = loans + (leases or 0)
        if later is None:
            later = _less(loans, due)
    if long is None and (later is not None or term is None and schedule is None):
        long = _sum_available(later, long_lease)
    if current is None and due is not None:
        current = due + (current_lease or 0)
    if current is not None and (total is not None or long is not None and not separate):
        return current, long, total

    short = get("short_term_borrowings")
    if short is None:
        short = _sum_available(
            _first(facts, "other_short_term_borrowings", "short_term_bank_loans"),
            get("commercial_paper"),
        )
    if current is None:
        if inclusive is not None:
            current = (short or 0) + inclusive
        else:
            if maturity is None and None not in (term, later) and term >= later:
                maturity = term - later
            current = _sum_available(short, maturity, current_lease)
        short = short or 0
    elif inclusive is not None:
        short = current - inclusive
    elif due is not None and maturity is not None:
        short = 0 if due < maturity and reconciles(due, maturity) else due - maturity
    if total is not None or not 0 <= (current or 0) <= limit or (short or 0) < 0:
        return current, long, total
    if None in (current, long):
        total = _add(short, schedule)
    if total is None and separate:
        if later is None and term is not None and short is not None:
            total = short + term + (leases or 0)
        elif leases is not None and not (current_lease or long_lease):
            total = (current or 0) + (long or 0) + leases
    return current, long, total


def debt(facts):
    get = facts.get
    liabilities = get("total_liabilities", Decimal("Infinity"))
    limit = min(liabilities, get("current_liabilities", liabilities))
    reported = _first(facts, "total_debt", "unclassified_borrowings")
    if get("conflicting_lease_locations"):
        if reported is not None and 0 <= reported <= liabilities:
            return {"total_debt": reported}
        return {}
    current, long, total = _debt_balances(facts, reported, limit)
    if (
        current is None
        and long is None
        and total is None
        and not facts.keys()
        & {
            "additional_borrowings",
            "other_secured_financings",
            "additional_current_debt",
            "additional_noncurrent_debt",
        }
    ):
        current, long, total = _lease_balances(
            get("ifrs_leases"),
            get("ifrs_current_leases"),
            get("ifrs_noncurrent_leases"),
        )
    result = {}
    invalid = False
    for field, value, extra, ceiling in (
        ("current_debt", current, "additional_current_debt", limit),
        ("long_term_debt", long, "additional_noncurrent_debt", liabilities),
    ):
        addition = 0 if field in facts else get(extra, 0)
        if addition and total is not None and reported is None:
            total = total + addition if None in (current, long) else None
        if value is not None:
            if 0 <= value + addition <= ceiling:
                result[field] = value + addition
            else:
                invalid = True
    if reported is None and (total is not None or not invalid):
        if total is None and result:
            total = sum(result.values())
        total = _sum_available(
            total,
            get("other_secured_financings"),
            None if "total_borrowings" in facts else get("additional_borrowings"),
        )
    if total is not None and 0 <= total <= liabilities:
        result["total_debt"] = total
    return result


def _payout(facts, parent):
    if "dividend_payout_ratio" in facts:
        return facts["dividend_payout_ratio"]
    earnings = facts.get("common_income")
    if earnings is None:
        preferred = facts.get(
            "preferred_income_claim", facts.get("preferred_dividends", 0)
        )
        earnings = _less(parent, preferred)
    if earnings is not None and earnings <= 0:
        return None
    paid = _first(
        facts,
        "common_dividends_with_equivalents",
        "common_dividends_paid",
        "ordinary_dividends_paid",
    )
    if paid is None and "dividends_paid" in facts:
        paid = abs(facts["dividends_paid"]) - abs(
            facts.get("preferred_dividends_paid", 0)
        )
        if paid < 0:
            return None
    if paid is None:
        paid = _first(
            facts, "common_cash_dividends_declared", "common_dividends_declared"
        )
    if paid is not None and earnings is not None:
        return _ratio(abs(paid), earnings)
    per_share = _first(facts, "dividend_per_share", "declared_dividend_per_share")
    if per_share is None:
        return Decimal(0) if earnings is not None else None
    if facts.get("diluted_eps", 0) > 0:
        return _ratio(abs(per_share), facts["diluted_eps"])


def _share_counts(facts):
    shares = _first(facts, "converted_common_shares", "common_shares")
    if shares is None:
        shares = _less(facts.get("issued_shares"), facts.get("treasury_shares", 0))
        if shares is not None and shares < 0:
            shares = None
    count = facts.get("pooled_common_shares", shares)
    if count is None:
        count = _first(
            facts, "basic_shares", "quarterly_basic_shares", "annual_basic_shares"
        )
    return shares, count


def _valuation(facts, equity, net_debt, price):
    preferred = facts.get("preferred_equity", 0)
    shares, count = _share_counts(facts)
    book = facts.get("tangible_book_value")
    if book is None and equity is not None:
        intangible = facts.get("goodwill_and_intangibles")
        if intangible is None:
            intangible = facts.get("other_intangibles")
            if intangible is None:
                indefinite = facts.get("indefinite_intangibles")
                if indefinite is None:
                    indefinite = sum(
                        facts.get(k, 0)
                        for k in ("licenses", "trademarks", "residual_intangibles")
                    )
                intangible = facts.get("finite_intangibles", 0) + indefinite
            intangible += facts.get("goodwill", 0)
        book = equity - preferred - intangible - facts.get("crypto_assets", 0)
    yield "tangible_book_value", book
    per_share = facts.get("tangible_book_value_per_share")
    if per_share is None and book is not None and count is not None and count > 0:
        common_book = book - facts.get("general_partner_equity", 0)
        if "preferred_equity" not in facts:
            common_book -= facts.get("preferred_partner_equity", 0)
        per_share = common_book / count
    yield "tangible_book_value_per_share", per_share

    market = facts.get("market_cap") if price is None else None
    enterprise = facts.get("enterprise_value") if price is None else None
    if market is None and price is None:
        price = facts.get("closing_price")
    if price is not None and shares is not None and shares > 0:
        market = price * shares
    yield "market_cap", market
    if enterprise is None and market is not None and net_debt is not None:
        enterprise = (
            market + net_debt + preferred + facts.get("noncontrolling_equity", 0)
        )
    yield "enterprise_value", enterprise


def _decimal_facts(facts):
    if isinstance(facts, dict) and all(type(v) is Decimal for v in facts.values()):
        return facts
    return {k: Decimal(v) for k, v in facts.items() if v is not None}


def _income_amounts(facts, capex=None, *, allow_pretax=False):
    sales = revenue(facts)
    gross = _gross(facts, sales)
    operating, ebit = earnings(facts, sales, gross, allow_pretax=allow_pretax)
    da = _da(facts)
    ebitda = facts.get("ebitda")
    if ebitda is None:
        ebitda = _add(ebit, da)
    cash_flow, free = cash_flows(facts, capex)
    return {
        "revenue": sales,
        "gross_profit": gross,
        "operating_income": operating,
        "parent_net_income": parent_income(facts),
        "ebit": ebit,
        "depreciation_and_amortization": da,
        "ebitda": ebitda,
        "operating_cash_flow": cash_flow,
        "free_cash_flow": free,
    }


_MARGINS = {
    "gross_margin": "gross_profit",
    "operating_margin": "operating_income",
    "net_margin": "parent_net_income",
    "ebitda_margin": "ebitda",
    "free_cash_flow_margin": "free_cash_flow",
}


def calculate_metrics(facts, *, capex=None, closing_price=None):
    annual = False
    if isinstance(facts, (Filing, Period)):
        annual = is_annual(facts)
        facts = facts.facts
    currency = getattr(facts, "currency", "USD")
    facts = _decimal_facts(facts)
    amounts = debt(facts)
    total = amounts.get("total_debt")
    funds = cash(facts)
    amounts["net_debt"] = (
        facts["net_debt"] if "net_debt" in facts else _less(total, funds)
    )
    amounts.update(_income_amounts(facts, capex, allow_pretax=True))
    sales = amounts["revenue"]
    ebitda = amounts["ebitda"]
    assets = facts.get("current_assets")
    due = facts.get("current_liabilities")
    equity = parent_equity(facts)
    amounts.update(
        working_capital=facts["working_capital"]
        if "working_capital" in facts
        else _less(assets, due),
        dividend_payout_ratio=_payout(facts, amounts["parent_net_income"]),
    )
    ratios = {
        **{k: (amounts[key], sales) for k, key in _MARGINS.items()},
        "current_ratio": (assets, due),
        "cash_ratio": (funds, due),
        "debt_to_equity": (total, equity),
        "debt_to_assets": (total, facts.get("total_assets")),
    }
    if annual and ebitda is not None and ebitda > 0:
        ratios["debt_to_ebitda"] = total, ebitda
    for name, inputs in ratios.items():
        reported = name in facts and (capex is None or name != "free_cash_flow_margin")
        amounts[name] = facts[name] if reported else _ratio(*inputs)
    amounts.update(_valuation(facts, equity, amounts["net_debt"], closing_price))
    return Metrics(
        ((k, v) for k, v in amounts.items() if v is not None), currency=currency
    )
