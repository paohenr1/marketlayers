from decimal import Decimal

from .models import Filing, Period, is_annual


def _first(facts, *names):
    return next((facts[name] for name in names if name in facts), None)


def _sum(*amounts):
    if None not in amounts:
        return sum(amounts, Decimal(0))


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
    return _sum(facts.get("net_interest_income"), facts.get("noninterest_income"))


def _gross(facts, sales):
    if "gross_profit" in facts:
        return facts["gross_profit"]
    return _less(sales, facts.get("cost_of_revenue"))


def margin(facts):
    if "gross_margin" in facts:
        return facts["gross_margin"]
    sales = revenue(facts)
    return _ratio(_gross(facts, sales), sales)


def operating_income(facts):
    if "operating_income" in facts:
        return facts["operating_income"]
    sales = revenue(facts)
    if "costs_and_expenses" in facts:
        return _less(sales, facts["costs_and_expenses"])
    return _less(_gross(facts, sales), facts.get("operating_expenses"))


def parent_income(facts):
    if "parent_net_income" in facts:
        return facts["parent_net_income"]
    return _less(
        facts.get("consolidated_net_income"), facts.get("noncontrolling_income")
    )


def pretax_income(facts):
    if "pretax_income" in facts:
        return facts["pretax_income"]
    return _sum(
        _first(facts, "continuing_income", "consolidated_net_income"),
        facts.get("income_tax"),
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
        return _sum(pretax, facts["interest_expense"] - facts.get("interest_income", 0))


def _da(facts):
    combined = _first(
        facts, "depreciation_and_amortization", "cash_flow_da", "income_da", "note_da"
    )
    if combined is not None:
        return combined
    return _sum(
        facts.get("depreciation"),
        facts.get("intangible_amortization", 0),
    )


def free_cash_flow(facts, capex=None):
    if capex is None:
        if "free_cash_flow" in facts:
            return facts["free_cash_flow"]
        capex = _first(facts, "productive_asset_purchases", "ppe_purchases")
    if capex is None:
        for pair in (
            ("utility_plant", "nonutility_plant"),
            ("property_purchases", "capital_improvements"),
            ("construction_in_progress", "capital_improvements"),
        ):
            if all(key in facts for key in pair):
                capex = sum(abs(facts[key]) for key in pair)
                break
    if capex is not None:
        return _less(facts.get("operating_cash_flow"), abs(capex))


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


def debt(facts):
    short = facts.get("short_term_borrowings")
    if short is None and (
        "short_term_bank_loans" in facts or "commercial_paper" in facts
    ):
        short = facts.get("short_term_bank_loans", 0) + facts.get("commercial_paper", 0)
    current = _first(facts, "current_debt", "combined_current")
    long = _first(
        facts, "long_term_debt", "combined_noncurrent", "noncurrent_debt_with_leases"
    )
    current_lease = facts.get("current_finance_leases", 0)
    long_lease = facts.get("noncurrent_finance_leases", 0)
    split_includes_leases = current is not None or long is not None
    if current is None:
        if "debt_current" in facts:
            current = facts["debt_current"] + current_lease
        elif "current_maturities_with_leases" in facts:
            current = (short or 0) + facts["current_maturities_with_leases"]
            split_includes_leases = True
        elif short is not None or "current_maturities" in facts:
            current = (short or 0) + facts.get("current_maturities", 0) + current_lease
    if long is None and "debt_noncurrent" in facts:
        long = (
            facts["debt_noncurrent"]
            + long_lease
            + facts.get("additional_noncurrent_debt", 0)
        )

    if "debt_current" in facts and "current_maturities" in facts:
        short = facts["debt_current"] - facts["current_maturities"]
    total = _first(facts, "total_debt", "unclassified_borrowings")
    liabilities = facts.get("total_liabilities", Decimal("Infinity"))
    current_limit = min(liabilities, facts.get("current_liabilities", liabilities))
    valid_current = current is None or 0 <= current <= current_limit
    if total is None and valid_current and (short is None or short >= 0):
        leases = facts.get("finance_leases", current_lease + long_lease)
        if "debt_and_leases" in facts and (short is not None or current is None):
            total = (short or 0) + facts["debt_and_leases"]
        elif long is not None and long >= 0:
            total = (current or 0) + long
            if not split_includes_leases:
                total += (
                    leases - long_lease - (current_lease if current is not None else 0)
                )
        elif "long_term_borrowings" in facts and (short is not None or current is None):
            total = (short or 0) + facts["long_term_borrowings"] + leases
    result = {}
    if current is not None and valid_current:
        result["current_debt"] = current
    if long is not None and 0 <= long <= liabilities:
        result["long_term_debt"] = long
    if total is not None and 0 <= total <= liabilities:
        result["total_debt"] = total
        net = facts.get("net_debt", _less(total, cash(facts)))
        if net is not None:
            result["net_debt"] = net
    return result


def _payout(facts, parent):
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
    if per_share is not None:
        if facts.get("diluted_eps", 0) > 0:
            return _ratio(abs(per_share), facts["diluted_eps"])
    elif earnings is not None:
        return Decimal(0)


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
    if book is not None:
        yield "tangible_book_value", book
        count = facts.get("pooled_common_shares", shares)
        if count is not None and count > 0:
            yield "tangible_book_value_per_share", book / count
    market = facts.get("market_cap") if price is None else None
    if market is None and price is None:
        price = facts.get("closing_price")
    if price is not None and shares is not None and shares > 0:
        market = price * shares
    if market is not None:
        yield "market_cap", market
        if net_debt is not None:
            minority = facts.get("noncontrolling_equity", 0)
            yield "enterprise_value", market + net_debt + preferred + minority


def calculate_metrics(facts, *, capex=None, closing_price=None):
    annual = False
    if isinstance(facts, (Filing, Period)):
        annual = is_annual(facts)
        facts = facts.facts
    facts = {k: Decimal(v) for k, v in facts.items() if v is not None}
    sales = revenue(facts)
    gross = _gross(facts, sales)
    operating = operating_income(facts)
    parent = parent_income(facts)
    ebit = _ebit(facts)
    da = _da(facts)
    ebitda = facts.get("ebitda")
    if ebitda is None:
        ebitda = _sum(ebit if ebit is not None else operating, da)
    fcf = free_cash_flow(facts, capex)
    assets = facts.get("current_assets")
    due = facts.get("current_liabilities")
    equity = parent_equity(facts)
    amounts = debt(facts)
    total = amounts.get("total_debt")
    amounts.update(
        revenue=sales,
        gross_profit=gross,
        operating_income=operating,
        parent_net_income=parent,
        gross_margin=_ratio(gross, sales),
        operating_margin=_ratio(operating, sales),
        net_margin=_ratio(parent, sales),
        ebit=ebit,
        depreciation_and_amortization=da,
        ebitda=ebitda,
        ebitda_margin=_ratio(ebitda, sales),
        free_cash_flow=fcf,
        free_cash_flow_margin=_ratio(fcf, sales),
        working_capital=_less(assets, due),
        current_ratio=_ratio(assets, due),
        cash_ratio=_ratio(cash(facts), due),
        debt_to_equity=_ratio(total, equity),
        debt_to_assets=_ratio(total, facts.get("total_assets")),
        dividend_payout_ratio=_payout(facts, parent),
    )
    if annual and ebitda is not None and ebitda > 0:
        amounts["debt_to_ebitda"] = _ratio(total, ebitda)
    amounts.update(_valuation(facts, equity, amounts.get("net_debt"), closing_price))
    for key in (
        "gross_margin",
        "operating_margin",
        "net_margin",
        "ebitda_margin",
        "working_capital",
        "current_ratio",
        "cash_ratio",
        "tangible_book_value_per_share",
        "dividend_payout_ratio",
    ):
        if key in facts:
            amounts[key] = facts[key]
    if capex is None and "free_cash_flow_margin" in facts:
        amounts["free_cash_flow_margin"] = facts["free_cash_flow_margin"]
    if closing_price is None and "enterprise_value" in facts:
        amounts["enterprise_value"] = facts["enterprise_value"]
    return {k: v for k, v in amounts.items() if v is not None}
