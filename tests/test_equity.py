from decimal import Decimal

import pytest
from test_sales import COVER, SHARE_UNITS

from marketlayers import calculate_metrics, read_filing


def test_tangible_book_deducts_each_claim_once():
    facts = {
        "parent_equity": 100,
        "preferred_equity": 10,
        "goodwill": 35,
        "other_intangibles": 25,
        "finite_intangibles": 15,
        "indefinite_intangibles": 10,
        "crypto_assets": 10,
        "common_shares": 12,
        "issued_shares": 15,
        "treasury_shares": 3,
    }
    values = calculate_metrics(facts)
    assert values["tangible_book_value"] == 30
    assert values["tangible_book_value_per_share"] == Decimal("2.5")
    assert not values.estimates
    del facts["other_intangibles"], facts["common_shares"]
    values = calculate_metrics(facts)
    assert values["common_shares"] == 12
    assert values["tangible_book_value_per_share"] == Decimal("2.5")
    del facts["indefinite_intangibles"]
    assert calculate_metrics(facts)["tangible_book_value"] == 30
    facts["tangible_common_equity"] = 24
    assert calculate_metrics(facts)["tangible_book_value_per_share"] == 2


def test_common_book_uses_closing_shares_and_labels_missing_deductions():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <ix:nonFraction name="g:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest" contextRef="closing" unitRef="money">70</ix:nonFraction>
    <ix:nonFraction name="g:MinorityInterest" contextRef="closing" unitRef="money">10</ix:nonFraction>
    <ix:nonFraction name="g:Goodwill" contextRef="closing" unitRef="money">90</ix:nonFraction>
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock">15</ix:nonFraction>
    </html>""",
    )
    values = calculate_metrics(read_filing(doc).facts)
    assert values["tangible_book_value_per_share"] == -2
    assert "tangible_book_value_per_share" in values.estimates
    for changed in (
        doc.replace(b'unitRef="stock"', b'unitRef="money"'),
        doc.replace(b">15<", b">0<"),
    ):
        partial = calculate_metrics(read_filing(changed).facts)
        assert "tangible_book_value_per_share" not in partial
        assert partial["tangible_book_value"] == -30


def test_closing_share_counts_prefer_the_complete_balance_over_a_component():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <x:context id="component">
      <x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
      <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:StatementEquityComponentsAxis">g:CommonStockMember</d:explicitMember></x:segment></x:entity>
      <x:period><x:instant>2023-12-31</x:instant></x:period>
    </x:context>
    <tr><td><ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="component" unitRef="stock">100</ix:nonFraction></td></tr>
    </html>""",
    )
    assert read_filing(doc).facts["common_shares"] == 100
    balance = doc.replace(
        b"</html>",
        b"""
    <ix:nonFraction name="g:CommonStockSharesIssued" contextRef="closing" unitRef="stock" decimals="INF">100</ix:nonFraction>
    <ix:nonFraction name="g:TreasuryStockCommonShares" contextRef="closing" unitRef="stock">12</ix:nonFraction>
    </html>""",
    )
    assert calculate_metrics(read_filing(balance).facts)["common_shares"] == 88


def test_nested_share_counts_must_agree_at_reported_precision():
    doc = COVER.replace(
        b"</html>",
        SHARE_UNITS
        + b"""
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock" decimals="INF"><ix:nonFraction name="g:CommonStockSharesIssued" contextRef="closing" unitRef="stock">102</ix:nonFraction></ix:nonFraction>
    <ix:nonFraction name="g:CommonStockSharesOutstanding" contextRef="closing" unitRef="stock" decimals="-1">100</ix:nonFraction>
    </html>""",
    )
    assert read_filing(doc).facts["common_shares"] == 102
    with pytest.raises(ValueError, match="Conflicting common_shares"):
        read_filing(doc.replace(b">100<", b">110<"))
