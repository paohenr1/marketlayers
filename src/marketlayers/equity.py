from decimal import Decimal

from .earnings import Metrics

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


def equity_metrics(facts):
    result = Metrics()
    shares = facts.get("common_shares")
    if shares is None and "issued_shares" in facts and "treasury_shares" in facts:
        shares = Decimal(facts["issued_shares"]) - facts["treasury_shares"]
        if 0 < shares <= facts["issued_shares"]:
            result["common_shares"] = shares
        else:
            shares = None

    book = facts.get("tangible_common_equity")
    if book is None:
        equity = facts.get("parent_equity")
        if (
            equity is None
            and "consolidated_equity" in facts
            and "noncontrolling_equity" in facts
        ):
            equity = facts["consolidated_equity"] - facts["noncontrolling_equity"]
        if equity is None:
            return result
        missing = []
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
    if shares is not None and shares > 0:
        result["tangible_book_value_per_share"] = Decimal(book) / shares
        if "tangible_book_value" in result.estimates:
            result.estimates["tangible_book_value_per_share"] = result.estimates[
                "tangible_book_value"
            ]
    return result
