from decimal import Decimal

from .models import Filing, Period, is_annual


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


def cost_of_revenue(facts):
    if "cost_of_revenue" in facts:
        return facts["cost_of_revenue"]
    return _add(facts.get("product_cost"), facts.get("service_cost"))


def _gross(facts, sales):
    if "gross_profit" in facts:
        return facts["gross_profit"]
    return _less(sales, cost_of_revenue(facts))


def margin(facts):
    if "gross_margin" in facts:
        return facts["gross_margin"]
    sales = revenue(facts)
    return _ratio(_gross(facts, sales), sales)


OPERATING_BREAKDOWN = {
    "selling_general_administrative",
    "research_and_development",
    "acquired_research",
    "restructuring_and_impairment",
    "operating_amortization",
}


def operating_expenses(facts):
    if "operating_expenses" in facts:
        return facts["operating_expenses"]
    if "selling_general_administrative" in facts:
        return sum(facts[k] for k in OPERATING_BREAKDOWN if k in facts)


def operating_income(facts, totals=None):
    if "operating_income" in facts:
        return facts["operating_income"]
    gross = facts.get("gross_profit") if totals is None else totals[1]
    if "costs_and_expenses" in facts:
        sales = revenue(facts) if totals is None else totals[0]
        if sales is not None:
            return _less(sales, facts["costs_and_expenses"])
    expenses = operating_expenses(facts)
    if totals is None and gross is None and expenses is not None:
        gross = _gross(facts, revenue(facts))
    return _less(gross, expenses)


def parent_income(facts):
    if "parent_net_income" in facts:
        return facts["parent_net_income"]
    return _less(
        facts.get("consolidated_net_income"), facts.get("noncontrolling_income")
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


def _ebit(facts):
    if "ebit" in facts:
        return facts["ebit"]
    pretax = pretax_income(facts)
    if "operating_interest_expense" in facts or "net_interest_income" in facts:
        return pretax
    if "interest_income_expense_net" in facts:
        return _less(pretax, facts["interest_income_expense_net"])
    if "interest_expense" in facts:
        return _add(pretax, facts["interest_expense"] - facts.get("interest_income", 0))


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
    if "depreciation" in facts:
        return facts["depreciation"] + (amort or 0)


def free_cash_flow(facts):
    if "free_cash_flow" in facts:
        return facts["free_cash_flow"]
    operating = facts.get("operating_cash_flow")
    if operating is None:
        return None
    capex = _first(facts, "productive_asset_purchases", "ppe_purchases")
    if capex is not None:
        return _less(operating, abs(capex))
    for first, second in (
        ("utility_plant", "nonutility_plant"),
        ("property_purchases", "capital_improvements"),
        ("construction_in_progress", "capital_improvements"),
    ):
        if first in facts and second in facts:
            return _less(operating, abs(facts[first]) + abs(facts[second]))


def cash(facts):
    if "cash_and_equivalents" in facts:
        return facts["cash_and_equivalents"]
    unrestricted = _less(
        facts.get("cash_including_restricted"), facts.get("restricted_cash")
    )
    if unrestricted is not None and unrestricted >= 0:
        return unrestricted


def parent_equity(facts):
    if "parent_equity" in facts:
        return facts["parent_equity"]
    return _less(facts.get("consolidated_equity"), facts.get("noncontrolling_equity"))


def _lease_balances(facts):
    total = facts.get("finance_leases")
    if total == 0:
        return 0, 0, 0
    current = _first(facts, "current_finance_leases", "other_current_leases")
    long = _first(facts, "noncurrent_finance_leases", "other_noncurrent_leases")
    if total is None:
        return current or 0, long or 0, (current or 0) + (long or 0)
    if current is None:
        current = _less(total, long)
    elif long is None:
        long = total - current
    if current is None or min(current, long) < 0:
        return None, None, total
    return current, long, total


def _debt_balances(facts, total, limit):
    get = facts.get
    current = _first(facts, "current_debt", "combined_current")
    long = _first(
        facts, "long_term_debt", "combined_noncurrent", "noncurrent_debt_with_leases"
    )
    schedule = get("debt_and_leases") if total is None else None
    due = get("debt_current")
    inclusive = get("current_maturities_with_leases")
    if current is None and (
        due == inclusive or total is not None and total == _add(due, long)
    ):
        current = due
    if current is not None and long is not None and None in (schedule, inclusive):
        return current, long, total

    current_lease, long_lease, leases = _lease_balances(facts)
    term, later = get("long_term_borrowings"), get("debt_noncurrent")
    loans = get("total_borrowings")
    if loans is None and term is None and "drawn_credit" in facts:
        loans = _add(get("secured_debt"), get("unsecured_notes"))
        if loans is not None:
            loans += facts["drawn_credit"]
    if long == later and (
        "other_noncurrent_leases" in facts
        or (loans is not None and loans == _add(due, later))
    ):
        long = None
    if long is None and total is None and loans is not None:
        total = loans + leases
        if later is None:
            later = _less(loans, due)

    separate = current is None and long is None
    maturity = get("current_maturities")
    if current is None and due is not None:
        current = _add(due, current_lease)
    if current is not None and inclusive is not None:
        short = current - inclusive
    elif due is not None and maturity is not None:
        short = due - maturity
    else:
        short = get("short_term_borrowings")
        if short is None:
            other = get("other_short_term_borrowings", get("short_term_bank_loans"))
            if other is not None or "commercial_paper" in facts:
                short = (other or 0) + get("commercial_paper", 0)

    if current is None and due is None:
        if inclusive is None and maturity is None:
            maturity = _less(term, later)
        if inclusive is not None:
            current = (short or 0) + inclusive
            separate = False
        elif short is not None or maturity is not None or current_lease:
            due = (short or 0) + (maturity or 0)
            current = _add(due, current_lease)
        short = short or 0
    if long is None:
        long = _add(later, long_lease)
    balance = current if current is not None else due or 0
    if min(short or 0, maturity or 0) < 0:
        return None, long, total
    if total is None and 0 <= balance <= limit:
        missing = current is None or long is None
        if (missing or inclusive is not None) and None not in (schedule, short):
            total = short + schedule
        elif missing and separate:
            base = (due or 0) + later if later is not None else _add(short, term)
            total = _add(base, leases)
        elif current is None and due is None and current_lease == 0:
            total = long
    return current, long, total


def debt(facts):
    if facts.get("conflicting_lease_locations"):
        return {}
    get = facts.get
    liabilities = get("total_liabilities", Decimal("Infinity"))
    limit = min(liabilities, get("current_liabilities", liabilities))
    reported = _first(facts, "total_debt", "unclassified_borrowings")
    current, long, total = _debt_balances(facts, reported, limit)
    due = 0 if "current_debt" in facts else get("additional_current_debt", 0)
    later = 0 if "long_term_debt" in facts else get("additional_noncurrent_debt", 0)
    if due or later:
        current, long = _add(current, due), _add(long, later)
        if total is not None and reported is None:
            total = total + due + later if None in (current, long) else None

    result = {}
    if current is not None and 0 <= current <= limit:
        result["current_debt"] = current
    if long is not None and 0 <= long <= liabilities:
        result["long_term_debt"] = long
    if total is None:
        total = _add(result.get("current_debt"), result.get("long_term_debt"))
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
        earnings = _less(
            parent if parent is not None else facts.get("consolidated_net_income"),
            preferred,
        )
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


def _valuation(facts, equity, net_debt, price):
    preferred = facts.get("preferred_equity", 0)
    shares = _first(facts, "converted_common_shares", "common_shares")
    if shares is None:
        shares = _less(facts.get("issued_shares"), facts.get("treasury_shares"))
    book = facts.get("tangible_book_value")
    if book is None and equity is not None:
        intangible = facts.get("other_intangibles")
        if intangible is None:
            indefinite = facts.get("indefinite_intangibles")
            if indefinite is None:
                indefinite = sum(
                    facts.get(k, 0)
                    for k in ("licenses", "trademarks", "residual_intangibles")
                )
            intangible = facts.get("finite_intangibles", 0) + indefinite
        book = (
            equity
            - preferred
            - facts.get("goodwill", 0)
            - intangible
            - facts.get("crypto_assets", 0)
        )
    yield "tangible_book_value", book
    per_share = facts.get("tangible_book_value_per_share")
    count = facts.get("pooled_common_shares", shares)
    if per_share is None and book is not None and count is not None and count > 0:
        per_share = book / count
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
    if type(facts) is dict and all(type(v) is Decimal for v in facts.values()):
        return facts
    return {k: Decimal(v) for k, v in facts.items() if v is not None}


def _income_amounts(facts, capex=None):
    sales = revenue(facts)
    gross = _gross(facts, sales)
    operating = operating_income(facts, (sales, gross))
    ebit = _ebit(facts)
    da = _da(facts)
    ebitda = facts.get("ebitda")
    if ebitda is None:
        ebitda = _add(ebit if ebit is not None else operating, da)
    cash_flow = facts.get("operating_cash_flow")
    if cash_flow is None:
        cash_flow = _add(
            facts.get("continuing_operating_cash_flow"),
            facts.get("discontinued_operating_cash_flow"),
        )
    return {
        "revenue": sales,
        "gross_profit": gross,
        "operating_income": operating,
        "parent_net_income": parent_income(facts),
        "ebit": ebit,
        "depreciation_and_amortization": da,
        "ebitda": ebitda,
        "operating_cash_flow": cash_flow,
        "free_cash_flow": free_cash_flow(facts)
        if capex is None
        else _less(cash_flow, abs(capex)),
    }


def calculate_metrics(facts, *, capex=None, closing_price=None):
    annual = False
    if isinstance(facts, (Filing, Period)):
        annual = is_annual(facts)
        facts = facts.facts
    facts = _decimal_facts(facts)
    amounts = debt(facts)
    total = amounts.get("total_debt")
    funds = cash(facts)
    amounts["net_debt"] = (
        facts["net_debt"] if "net_debt" in facts else _less(total, funds)
    )
    amounts.update(_income_amounts(facts, capex))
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
        "gross_margin": (amounts["gross_profit"], sales),
        "operating_margin": (amounts["operating_income"], sales),
        "net_margin": (amounts["parent_net_income"], sales),
        "ebitda_margin": (ebitda, sales),
        "free_cash_flow_margin": (amounts["free_cash_flow"], sales),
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
    return {k: v for k, v in amounts.items() if v is not None}
