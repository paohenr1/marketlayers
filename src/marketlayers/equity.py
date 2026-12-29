from decimal import Decimal

_CONVERTED = "common classes converted to listed shares"

EQUITY_FIELDS = {
    "CommonStockSharesOutstanding": "common_shares",
    "CommonStockSharesIssued": "issued_shares",
    "TreasuryStockCommonShares": "treasury_shares",
    "CryptoAssetFairValue": "crypto_assets",
    "Goodwill": "goodwill",
    "IntangibleAssetsNetExcludingGoodwill": "other_intangibles",
    "FiniteLivedIntangibleAssetsNet": "finite_intangibles",
    "IndefiniteLivedIntangibleAssetsExcludingGoodwill": "indefinite_intangibles",
    "IndefiniteLivedLicenseAgreements": "licenses",
    "IndefiniteLivedTrademarks": "trademarks",
    "OtherIntangibleAssetsNet": "residual_intangibles",
    "PreferredStockValue": "preferred_equity",
    "PreferredStockValueOutstanding": "preferred_equity",
    "PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount": "preferred_equity",
    "MinorityInterest": "noncontrolling_equity",
}


DIVIDEND_FIELDS = {
    "NetIncomeLossAvailableToCommonStockholdersBasic": "common_income",
    "PaymentsOfDividendsCommonStock": "common_dividends_paid",
    "PaymentsOfDividends": "dividends_paid",
    "PaymentsOfOrdinaryDividends": "ordinary_dividends_paid",
    "PaymentsOfDividendsPreferredStockAndPreferenceStock": "preferred_dividends_paid",
    "PreferredStockDividendsIncomeStatementImpact": "preferred_income_claim",
    "DividendsPreferredStock": "preferred_dividends",
    "DividendsCommonStock": "common_dividends_declared",
    "DividendsCommonStockCash": "common_cash_dividends_declared",
}


def _payout(facts, result):
    claim = facts.get("preferred_income_claim", facts.get("preferred_dividends"))
    income = facts.get("common_income")
    reasons = []
    if income is None:
        income = facts.get("parent_net_income", result.get("parent_net_income"))
        if income is None and "consolidated_net_income" in facts:
            income = facts["consolidated_net_income"]
            reasons.append("consolidated income")
        if income is not None:
            income -= claim or 0
    if income is not None and income <= 0:
        return

    paid = facts.get(
        "common_dividends_with_equivalents", facts.get("common_dividends_paid")
    )
    if paid is None:
        paid = facts.get("dividends_paid", facts.get("ordinary_dividends_paid"))
        if paid is not None:
            preferred = facts.get("preferred_dividends_paid")
            if preferred is None and claim:
                preferred = claim
                reasons.append("preferred earnings deduction used for cash payments")
            elif preferred is None and facts.get("preferred_equity"):
                reasons.append("undivided dividend payments")
            paid -= preferred or 0
        else:
            paid = facts.get(
                "common_cash_dividends_declared", facts.get("common_dividends_declared")
            )
            reasons.append("declared dividends")

    if paid is None and "estimated_common_dividends_paid" in facts:
        paid = facts["estimated_common_dividends_paid"]
        reasons = ["no common distribution in cash flow or equity statement"]
    if paid is None or income is None:
        paid = facts.get(
            "dividend_per_share",
            facts.get(
                "declared_dividend_per_share", facts.get("summed_dividend_per_share")
            ),
        )
        income = facts.get("diluted_eps")
        reasons = ["per-share basis"]
    if paid is not None and paid >= 0 and income and income > 0:
        result["dividend_payout_ratio"] = Decimal(paid) / income
        if reasons:
            result.estimates["dividend_payout_ratio"] = ", ".join(reasons)


def add_equity_metrics(facts, result):
    _payout(facts, result)
    shares = facts.get("common_shares")
    if shares is None and "issued_shares" in facts and "treasury_shares" in facts:
        shares = Decimal(facts["issued_shares"]) - facts["treasury_shares"]
        if 0 < shares <= facts["issued_shares"]:
            result["common_shares"] = shares
        else:
            shares = None

    equity = facts.get("parent_equity")
    missing = []
    if equity is None and "consolidated_equity" in facts:
        if "noncontrolling_equity" not in facts:
            missing.append("noncontrolling equity")
        equity = facts["consolidated_equity"] - facts.get("noncontrolling_equity", 0)
    if equity and "total_debt" in result:
        result["debt_to_equity"] = result["total_debt"] / equity
        reasons = [result.estimates.get("total_debt")]
        if missing:
            reasons.append("noncontrolling equity assumed zero")
        if reason := ", ".join(filter(None, reasons)):
            result.estimates["debt_to_equity"] = reason

    book = facts.get("tangible_common_equity")
    if book is None:
        if equity is None:
            return
        for key in ("preferred_equity", "goodwill"):
            if key not in facts:
                missing.append(key)
        other = facts.get("other_intangibles")
        if other is None:
            finite = facts.get(
                "finite_intangibles", facts.get("residual_intangibles", 0)
            )
            indefinite = facts.get(
                "indefinite_intangibles",
                facts.get("licenses", 0)
                + facts.get("trademarks", 0)
                + facts.get("crypto_assets", 0),
            )
            other = finite + indefinite
            if not {"finite_intangibles", "indefinite_intangibles"} <= facts.keys():
                missing.append("remaining intangibles")
        book = (
            Decimal(equity)
            - facts.get("preferred_equity", 0)
            - facts.get("goodwill", 0)
            - other
        )
        if missing:
            result.estimates["tangible_book_value"] = "assumed zero: " + ", ".join(
                missing
            ).replace("_", " ")
    result["tangible_book_value"] = Decimal(book)
    reasons = [result.estimates.get("tangible_book_value")]
    if "converted_common_shares" in facts:
        shares = facts["converted_common_shares"]
        reasons.append(_CONVERTED)
    elif shares is None and "pooled_common_shares" in facts:
        shares = facts["pooled_common_shares"]
        reasons.append("equal participation across common classes")
    if shares is not None and shares > 0:
        result["tangible_book_value_per_share"] = Decimal(book) / shares
        if reason := ", ".join(filter(None, reasons)):
            result.estimates["tangible_book_value_per_share"] = reason


def add_valuation(facts, result, closing_price):
    if closing_price is None:
        closing_price = facts.get("closing_price")
    if closing_price is None:
        return
    price = Decimal(str(closing_price))
    if not price.is_finite() or price <= 0:
        raise ValueError("Closing price must be finite and positive")
    shares = facts.get(
        "converted_common_shares",
        facts.get("common_shares", result.get("common_shares")),
    )
    if not shares or shares <= 0:
        return
    result["market_cap"] = price * shares
    if "converted_common_shares" in facts:
        result.estimates["market_cap"] = _CONVERTED
    if "net_debt" in result:
        claims = facts.get("preferred_equity", 0) + facts.get(
            "noncontrolling_equity", 0
        )
        result["enterprise_value"] = result["market_cap"] + result["net_debt"] + claims
        reasons = [
            "ownership claims at book value, missing claims assumed zero",
            result.estimates.get("net_debt"),
            result.estimates.get("market_cap"),
        ]
        result.estimates["enterprise_value"] = ", ".join(filter(None, reasons))
