from decimal import Decimal

import pytest
from test_sales import FILING, PERIOD

from marketlayers import Filing, calculate_metrics, read_facts, trailing_year


def balance(**amounts):
    extra = "".join(
        f'<ix:nonFraction name="g:{name}" contextRef="closing" unitRef="money">{value}</ix:nonFraction>'
        for name, value in amounts.items()
    )
    return read_facts(FILING.replace(b"</html>", extra.encode() + b"</html>"), **PERIOD)


def test_combined_total_replaces_components():
    facts = balance(
        DebtCurrent=30,
        ShortTermBorrowings=20,
        CommercialPaper=15,
        LongTermDebtCurrent=10,
        LongTermDebtNoncurrent=70,
        OperatingLeaseLiabilityCurrent=4,
        StockholdersEquity=50,
        CashAndCashEquivalentsAtCarryingValue=110,
    )
    result = calculate_metrics(facts)
    assert result["current_debt"] == 30
    assert result["long_term_debt"] == 70
    assert result["total_debt"] == 100
    assert result["net_debt"] == -10
    assert result["debt_to_equity"] == 2
    assert result["debt_to_assets"] == Decimal(100) / 92000


def test_debt_and_book_use_the_same_parent_equity():
    facts = balance(
        DebtCurrent=10,
        LongTermDebtNoncurrent=50,
        StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest=40,
        MinorityInterest=10,
    )
    values = calculate_metrics(facts)
    assert values["debt_to_equity"] == 2 and values["tangible_book_value"] == 30
    assert "debt_to_equity" not in values.estimates
    del facts["noncontrolling_equity"]
    estimate = calculate_metrics(facts)
    assert estimate["debt_to_equity"] == Decimal("1.5")
    assert "noncontrolling" in estimate.estimates["debt_to_equity"]
    assert "debt_to_equity" not in calculate_metrics(dict(facts, parent_equity=0))
    assert calculate_metrics(dict(facts, parent_equity=20))["debt_to_equity"] == 3


def test_lease_included_in_debt_schedule():
    facts = balance(
        ShortTermBankLoansAndNotesPayable=349,
        LongTermDebtCurrent=71,
        LongTermDebt=19401,
        LongTermDebtAndCapitalLeaseObligations=19330,
        FinanceLeaseLiabilityCurrent=5,
        FinanceLeaseLiabilityNoncurrent=188,
        FinanceLeaseLiability=193,
    )
    assert calculate_metrics(facts)["total_debt"] == 19750
    facts["debt_and_leases"] += 1
    assert "total_debt" not in calculate_metrics(facts)


def test_missing_debt_is_not_zero():
    assert "total_debt" not in calculate_metrics({})
    assert "total_debt" not in calculate_metrics({"debt_current": 4})
    result = calculate_metrics({"debt_noncurrent": 30, "parent_equity": 0})
    assert result == {"long_term_debt": 30, "total_debt": 30, "tangible_book_value": 0}


def test_rounded_short_term_paper_and_precise_balance():
    note = b'<ix:nonFraction name="g:CommercialPaper" contextRef="closing" unitRef="money" decimals="-8" scale="9">6.7</ix:nonFraction>'
    face = b'<ix:nonFraction name="g:CommercialPaper" contextRef="closing" unitRef="money" decimals="-6" scale="6">6693</ix:nonFraction>'
    for pair in (note + face, face + note):
        facts = read_facts(FILING.replace(b"</html>", pair + b"</html>"), **PERIOD)
        assert facts["commercial_paper"] == 6693000000

    with pytest.raises(ValueError, match="commercial_paper"):
        read_facts(
            FILING.replace(
                b"</html>", face + note.replace(b"6.7", b"6.8") + b"</html>"
            ),
            **PERIOD,
        )


def test_leases_outside_debt_must_reconcile():
    facts = {
        "commercial_paper": 6693,
        "current_maturities": 2249,
        "debt_noncurrent": 42688,
        "other_current_leases": 2349,
        "other_noncurrent_leases": 24796,
        "finance_leases": 27145,
    }
    assert calculate_metrics(facts) == {
        "current_debt": 11291,
        "long_term_debt": 67484,
        "total_debt": 78775,
    }
    facts["other_current_leases"] += 1
    assert "total_debt" not in calculate_metrics(facts)


def test_combined_columns_require_both_lease_components():
    facts = {
        "debt_current": 1962,
        "long_term_borrowings": 4994,
        "current_finance_leases": 78,
        "noncurrent_finance_leases": 186,
        "combined_current": 2040,
        "combined_noncurrent": 5180,
    }
    assert calculate_metrics(facts)["total_debt"] == 7220
    facts["combined_noncurrent"] += 1
    assert "total_debt" not in calculate_metrics(facts)


def test_noncurrent_leases_and_borrowings_once():
    facts = balance(
        ShortTermBorrowings=130,
        LongTermDebtAndCapitalLeaseObligationsCurrent=579,
        LongTermDebtAndCapitalLeaseObligations=6384,
    )
    result = calculate_metrics(facts)
    assert result["current_debt"] == 709
    assert result["total_debt"] == 7093
    assert "total_debt" not in result.estimates
    result = calculate_metrics(balance(LongTermDebtAndCapitalLeaseObligations=7783))
    assert result["total_debt"] == 7783
    assert "total_debt" in result.estimates
    assert "current_debt" not in result


def row(label, tag, value):
    return f'<tr><td>{label}</td><td><ix:nonFraction name="g:{tag}" contextRef="closing" unitRef="money">{value}</ix:nonFraction></td></tr>'


@pytest.mark.parametrize(
    "current,later,expected",
    [
        ("Other current liabilities", "Other non-current liabilities", 60),
        ("Accrued expenses and other liabilities", "Other long-term liabilities", 60),
        (
            "Finance lease obligations due within one year",
            "Long-term finance lease obligations",
            60,
        ),
        (
            "Finance leases: current portion of long-term debt",
            "Finance leases: long-term debt",
            55,
        ),
    ],
)
def test_lease_location_determines_whether_to_add_the_amount(current, later, expected):
    def total(label, value=5):
        rows = (
            row("Total assets", "Assets", 92000)
            + row("Current maturities", "LongTermDebtCurrent", 5)
            + row("Long-term debt", "LongTermDebtNoncurrent", 50)
            + row(label, "FinanceLeaseLiabilityCurrent", 2)
            + row(later, "FinanceLeaseLiabilityNoncurrent", 3)
            + row("Lease total", "FinanceLeaseLiability", value)
        )
        doc = FILING.replace(
            b"</html>", b"<table>" + rows.encode() + b"</table></html>"
        )
        return calculate_metrics(read_facts(doc, **PERIOD)).get("total_debt")

    assert total(current) == expected
    assert total("Current maturities") is None
    assert total("Excluded from " + current) is None
    assert total(current, 6) is None


def test_lease_in_a_debt_rollup_needs_both_equations():
    rows = (
        row(
            "Subtotal",
            "LongTermDebtExcludingDebtDiscountsAndIssuanceCostsAndFinancingAndCapitalLeaseObligations",
            56,
        )
        + row(
            "Debt discounts and issuance costs",
            "DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet",
            2,
        )
        + row("Finance lease obligations", "FinanceLeaseLiability", 6)
        + row("Total long-term debt", "LongTermDebt", 60)
        + row("Less current portion", "LongTermDebtCurrent", 8)
        + row("Long-term debt less current portion", "LongTermDebtNoncurrent", 52)
    )
    doc = FILING.replace(b"</html>", f"<table>{rows}</table></html>".encode())
    assert calculate_metrics(read_facts(doc, **PERIOD))["total_debt"] == 60
    for bad in (doc.replace(b">56<", b">55<"), doc.replace(b">8<", b">9<")):
        assert "total_debt" not in calculate_metrics(read_facts(bad, **PERIOD))


def test_borrowing_limit_is_not_outstanding_debt():
    doc = FILING.replace(
        b"</html>",
        b'<p>Our $<ix:nonFraction name="g:CommercialPaper" contextRef="closing" unitRef="money">1600</ix:nonFraction> million commercial paper program.</p></html>',
    )
    assert "commercial_paper" not in read_facts(doc, **PERIOD)
    outstanding = doc.replace(
        b"commercial paper program", b"commercial paper outstanding"
    )
    assert read_facts(outstanding, **PERIOD)["commercial_paper"] == 1600


def test_maturity_schedule_must_reconcile_to_the_carrying_total():
    cells = "".join(
        f'<td><ix:nonFraction name="g:{name}" unitRef="money" contextRef="closing">{value}</ix:nonFraction></td>'
        for name, value in [
            (
                "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextRollingTwelveMonths",
                10,
            ),
            ("LaterMaturities", 90),
            ("LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities", 100),
        ]
    )
    doc = FILING.replace(b"</html>", f"<table><tr>{cells}</tr></table></html>".encode())
    result = calculate_metrics(read_facts(doc, **PERIOD))
    assert result["current_debt"] == 10 and result["long_term_debt"] == 90
    changed = calculate_metrics(read_facts(doc.replace(b">90<", b">80<"), **PERIOD))
    assert changed["total_debt"] == 100 and "current_debt" not in changed


def test_short_debt_includes_current_maturities():
    note = b'<p>Total short-term debt of <ix:nonFraction name="g:ShortTermBorrowings" contextRef="closing" unitRef="money">15</ix:nonFraction> primarily consisted of current maturities of long-term debt.</p>'
    rows = (
        row("Current maturities", "LongTermDebtAndCapitalLeaseObligationsCurrent", 14)
        + row("Long-term debt", "LongTermDebtAndCapitalLeaseObligations", 80)
        + row(
            "Debt including maturities",
            "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
            94,
        )
    )
    doc = FILING.replace(
        b"</html>", note + b"<table>" + rows.encode() + b"</table></html>"
    )
    facts = read_facts(doc, **PERIOD)
    facts.update(
        finance_leases=10, current_finance_leases=4, noncurrent_finance_leases=7
    )
    assert calculate_metrics(facts)["total_debt"] == 95
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b">94<", b">93<"), **PERIOD)
    )
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b">15<", b">12<"), **PERIOD)
    )


def test_unclassified_debt_reconciles_lease_location_and_balance():
    face = (
        row("Assets", "Assets", 92000)
        + row("Credit line", "LineOfCredit", 10)
        + row("Senior unsecured notes", "UnsecuredDebt", 80)
        + row("Other liabilities", "OtherLiabilities", 30)
        + row("Total liabilities", "Liabilities", 120)
    )
    note = (
        row("Operating leases", "OperatingLeaseLiability", 25)
        + row("Finance leases", "FinanceLeaseLiability", 5)
        + row("Total", "OtherLiabilities", 30)
    )
    doc = FILING.replace(
        b"</html>", f"<table>{face}</table><table>{note}</table></html>".encode()
    )
    result = calculate_metrics(read_facts(doc, **PERIOD))
    assert (
        result["total_debt"] == 95
        and "current_debt" not in result
        and "long_term_debt" not in result
    )
    for old, new in [
        (b">120<", b">121<"),
        (b">25<", b">24<"),
        (b"UnsecuredDebt", b"UnknownDebt"),
    ]:
        changed = calculate_metrics(read_facts(doc.replace(old, new), **PERIOD))
        assert (
            "total_debt" not in changed
            and changed["gross_margin"] == result["gross_margin"]
        )


def test_debt_must_fit_the_matching_liability_totals():
    facts = {
        "debt_current": 3,
        "debt_noncurrent": 70,
        "cash_and_equivalents": 2,
        "total_assets": 90,
        "parent_equity": 10,
    }
    assert calculate_metrics({**facts, "total_liabilities": 60}) == {
        "tangible_book_value": 10
    }
    facts["total_liabilities"] = 80
    for current in (2, 11):
        assert calculate_metrics({**facts, "current_liabilities": current}) == {
            "tangible_book_value": 10,
            "cash_ratio": Decimal(2) / current,
        }
    assert calculate_metrics({**facts, "current_liabilities": 10})["net_debt"] == 71


def test_segment_debt_requires_matching_members_and_both_liability_totals():
    contexts = "".join(
        f"""<x:context id="{member}"><x:entity>
    <x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
    <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi"
    dimension="g:StatementBusinessSegmentsAxis">g:{member}Member</d:explicitMember></x:segment>
    </x:entity><x:period><x:instant>2023-12-31</x:instant></x:period></x:context>"""
        for member in ("Retail", "Wholesale", "Other")
    )

    def split(tag, first, last):
        return row("Retail", tag, first).replace("closing", "Retail") + row(
            "Wholesale", tag, last
        ).replace("closing", "Wholesale")

    rows = (
        row("Assets", "Assets", 92000)
        + row("Other current", "OtherLiabilitiesCurrent", 15)
        + split("DebtCurrent", 10, 5)
        + row("Current liabilities", "LiabilitiesCurrent", 30)
        + split("LongTermDebtAndCapitalLeaseObligations", 21, 14)
        + row("Other liabilities", "OtherLiabilitiesNoncurrent", 5)
        + row("Total liabilities", "Liabilities", 70)
    )
    doc = FILING.replace(b"</html>", f"{contexts}<table>{rows}</table></html>".encode())
    result = calculate_metrics(read_facts(doc, **PERIOD))
    assert (result["current_debt"], result["long_term_debt"], result["total_debt"]) == (
        15,
        35,
        50,
    )
    split_due = (
        doc.replace(
            b"g:DebtCurrent", b"g:LongTermDebtAndCapitalLeaseObligationsCurrent"
        )
        .replace(b"g:StatementBusinessSegmentsAxis", b"s:ProductOrServiceAxis")
        .replace(b"<x:segment>", b'<x:segment xmlns:s="http://fasb.org/srt/2023">')
    )
    short = split("ShortTermBorrowings", 2, 3).encode()
    split_due = (
        split_due.replace(b"<table>", b"<table>" + short)
        .replace(b">30<", b">35<")
        .replace(b">70<", b">75<")
    )
    assert calculate_metrics(read_facts(split_due, **PERIOD))["total_debt"] == 55
    assert "total_debt" not in calculate_metrics(
        read_facts(split_due.replace(b">35<", b">30<"), **PERIOD)
    )
    one_borrower = (
        row("Retail", "ShortTermBorrowings", 5).replace("closing", "Retail").encode()
    )
    note = row("Long term", "LongTermDebtNoncurrent", 35).encode()
    with_note = split_due.replace(short, one_borrower).replace(
        b"</html>", note + b"</html>"
    )
    assert calculate_metrics(read_facts(with_note, **PERIOD))["total_debt"] == 55
    with pytest.raises(ValueError, match="segment debt"):
        read_facts(with_note.replace(note, note.replace(b">35<", b">36<")), **PERIOD)
    qualifier = b'<s:explicitMember xmlns:s="http://xbrl.org/2006/xbrldi" xmlns:r="http://fasb.org/srt/2023" dimension="r:ConsolidationItemsAxis">g:OperatingSegmentsMember</s:explicitMember>'
    consolidated = doc.replace(b"</x:segment>", qualifier + b"</x:segment>")
    assert calculate_metrics(read_facts(consolidated, **PERIOD))["total_debt"] == 50
    crossed = consolidated.replace(b"OperatingSegmentsMember", b"EliminationsMember")
    assert "total_debt" not in calculate_metrics(read_facts(crossed, **PERIOD))
    for old, new in [
        (b">70<", b">71<"),
        (b">30<", b">29<"),
        (b'"Wholesale" unitRef="money">14', b'"Other" unitRef="money">14'),
        (b"WholesaleMember", b"RetailMember"),
    ]:
        changed = calculate_metrics(read_facts(doc.replace(old, new), **PERIOD))
        assert (
            "total_debt" not in changed
            and changed["gross_margin"] == result["gross_margin"]
        )


def test_broker_financing_excludes_deposits_and_trading_liabilities():
    rows = (
        row("Deposits", "Deposits", 80)
        + row("Trading liabilities", "TradingLiabilities", 2)
        + row("Collateralized financings", "CollateralizedFinancings", 10)
        + row("Senior notes", "SeniorNotes", 5)
        + row("Other borrowings", "OtherBorrowings", 3)
        + row("Total liabilities", "Liabilities", 100)
    )
    doc = FILING.replace(b"</html>", f"<table>{rows}</table></html>".encode())
    assert calculate_metrics(read_facts(doc, **PERIOD))["total_debt"] == 18
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b"OtherBorrowings", b"Unknown"), **PERIOD)
    )


def test_financial_funding_uses_the_reconciled_liability_section():
    rows = (
        row("Deposits", "Deposits", 70)
        + row(
            "Securities sold under repurchase agreements",
            "SecuritiesSoldUnderAgreementsToRepurchase",
            14,
        )
        + row("Short term borrowings", "ShortTermBorrowings", 2)
        + row(
            "Long term debt",
            "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
            9,
        )
        + row("Other liabilities", "OtherLiabilities", 5)
        + row("Total liabilities", "Liabilities", 100)
    )
    note = row("Finance lease liability", "FinanceLeaseLiability", 1)
    doc = FILING.replace(
        b"</html>", f"<table>{rows}</table><table>{note}</table></html>".encode()
    )
    for sample in (doc, doc.replace(note.encode(), b"")):
        m = calculate_metrics(read_facts(sample, **PERIOD))
        assert m["total_debt"] == 25 and "long_term_debt" not in m
        assert "total_debt" not in calculate_metrics(
            read_facts(sample.replace(b">14<", b">15<"), **PERIOD)
        )


def test_broader_cash_tags_require_a_clear_balance_or_restricted_amount():
    combined = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"

    def metrics(label, extra="", tag=combined):
        table = (
            row(label, tag, 60)
            + row("Total assets", "Assets", 92000)
            + row("Current liabilities", "LiabilitiesCurrent", 50)
            + row("Debt", "DebtCurrent", 10)
            + row("Borrowings", "LongTermDebtNoncurrent", 70)
        )
        doc = FILING.replace(
            b"</html>", f"<table>{table}</table>{extra}</html>".encode()
        )
        return calculate_metrics(read_facts(doc, **PERIOD))

    for tag in (combined, "CashCashEquivalentsAndShortTermInvestments"):
        plain = metrics("Cash and equivalents", tag=tag)
        assert plain["net_debt"] == 20 and plain["cash_ratio"] == Decimal("1.2")
        assert "net_debt" not in metrics(
            "Cash and equivalents and investments", tag=tag
        )
    label = "Cash, cash equivalents and restricted cash"
    restricted = row("Restricted", "RestrictedCash", 5)
    result = metrics(label, restricted)
    assert result["net_debt"] == 25 and result["cash_ratio"] == Decimal("1.1")
    assert set(result.estimates) == {"cash_ratio", "net_debt"}
    for other in (
        "",
        restricted.replace(">5<", ">65<"),
        restricted.replace("closing", "year"),
    ):
        result = metrics(label, other)
        assert (
            result["total_debt"] == 80
            and "net_debt" not in result
            and "cash_ratio" not in result
        )
    direct = metrics(
        label, restricted + row("Cash", "CashAndCashEquivalentsAtCarryingValue", 55)
    )
    assert direct["net_debt"] == 25 and not direct.estimates


def test_separate_noncurrent_row_needs_a_matching_debt_schedule():
    extra = row(
        "Secured long-term debt", "LongTermDebtExcludingCurrentMaturitiesSecured", 8
    ).replace("g:Long", "a:Long")
    face = (
        row("Assets", "Assets", 92000)
        + row("Long-term debt", "LongTermDebtNoncurrent", 62)
        + extra
    )
    note = row("Total long-term debt", "LongTermDebt", 70)
    doc = FILING.replace(
        b"</html>",
        f'<table xmlns:a="https://example.org/issuer">{face}</table>{note}</html>'.encode(),
    )
    assert calculate_metrics(read_facts(doc, **PERIOD))["total_debt"] == 70
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b">70<", b">71<"), **PERIOD)
    )
    assert (
        calculate_metrics(balance(LongTermDebtNoncurrent=62, LongTermDebt=70))[
            "total_debt"
        ]
        == 62
    )


def test_debt_multiple_requires_positive_full_year_earnings():
    facts = {
        "debt_noncurrent": 80,
        "debt_current": 10,
        "operating_income": 25,
        "cash_flow_da": 5,
    }
    year = Filing("123", "2024-01-01", "2024-12-31", facts)
    for period in year, trailing_year(year):
        values = calculate_metrics(period)
        assert values["debt_to_ebitda"] == 3
        assert values.estimates["debt_to_ebitda"] == "operating income basis"
    assert "debt_to_ebitda" not in calculate_metrics(facts)
    assert "debt_to_ebitda" not in calculate_metrics(year._replace(start="2024-10-01"))
    facts["operating_income"] = -5
    assert "debt_to_ebitda" not in calculate_metrics(year)


def test_maturities_follow_the_classified_balance_sheet():
    def amounts(due, later, note=""):
        face = (
            row("Assets", "Assets", 92000)
            + due
            + row("Total current liabilities", "LiabilitiesCurrent", 40)
            + later
            + row("Total liabilities", "Liabilities", 110)
        )
        doc = FILING.replace(b"</html>", f"<table>{face}</table>{note}</html>".encode())
        return calculate_metrics(read_facts(doc, **PERIOD))

    current = row("Debt", "DebtCurrent", 12)
    long = row("Debt", "LongTermDebt", 65)
    assert amounts(current, long)["total_debt"] == 77
    assert "total_debt" not in amounts(current + long, "")
    assert "total_debt" not in amounts(current, "", long)
    assert "total_debt" not in amounts(
        current, long.replace("Debt<", "Debt including current maturities<")
    )
    assert "total_debt" not in amounts(
        current, long.replace('contextRef="closing"', 'contextRef="year"')
    )
    notes = row("Notes payable and other borrowings, current", "NotesPayableCurrent", 9)
    loans = row(
        "Notes payable and other borrowings, non-current", "LongTermNotesAndLoans", 60
    )
    assert amounts(notes, loans)["total_debt"] == 69
    convertible = row("Long-term debt, net", "ConvertibleLongTermNotesPayable", 45)
    estimate = amounts("", convertible)
    assert estimate["total_debt"] == 45 and "total_debt" in estimate.estimates
    paired = row("Secured long-term debt", "SecuredLongTermDebt", 51) + row(
        "Other long-term debt", "OtherLongTermDebtNoncurrent", 14
    )
    assert amounts("", paired, long)["long_term_debt"] == 65
    assert "total_debt" not in amounts("", paired, long.replace(">65<", ">66<"))


def test_debt_rollup_identifies_separate_leases_even_with_a_broad_face_tag():
    face = row("Long-term debt", "LongTermDebtAndCapitalLeaseObligations", 75)
    note = (
        row("Total face value of long-term debt", "LongTermDebt", 90)
        + row(
            "Unamortized discount",
            "DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet",
            5,
        )
        + row("Current portion", "LongTermDebtCurrent", 10)
        + row("Total long-term debt", "LongTermDebtNoncurrent", 75)
    )
    leases = (
        row("Accrued expenses and other liabilities", "FinanceLeaseLiabilityCurrent", 3)
        + row("Other long-term liabilities", "FinanceLeaseLiabilityNoncurrent", 4)
        + row("Total finance lease liabilities", "FinanceLeaseLiability", 7)
    )
    doc = FILING.replace(
        b"</html>",
        f"<table>{face}</table><table>{note}</table><table>{leases}</table></html>".encode(),
    )
    assert calculate_metrics(read_facts(doc, **PERIOD))["total_debt"] == 92
    signed = doc.replace(b'unitRef="money">5<', b'unitRef="money" sign="-">5<')
    assert calculate_metrics(read_facts(signed, **PERIOD))["total_debt"] == 92
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b">90<", b">89<"), **PERIOD)
    )


def test_combined_debt_rollup_includes_both_current_portions_once():
    rows = (
        row("Finance leases", "FinanceLeaseLiability", 18)
        + row(
            "Total debt",
            "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
            94,
        )
        + row(
            "Unamortized discount",
            "DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet",
            5,
        )
        + row("Current portion of notes", "LongTermDebtCurrent", 10)
        + row("Current portion of finance leases", "FinanceLeaseLiabilityCurrent", 4)
        + row("Total long-term debt", "LongTermDebtAndCapitalLeaseObligations", 75)
    )
    doc = FILING.replace(b"</html>", f"<table>{rows}</table></html>".encode())
    result = calculate_metrics(read_facts(doc, **PERIOD))
    assert (result["current_debt"], result["long_term_debt"], result["total_debt"]) == (
        14,
        75,
        89,
    )
    assert "total_debt" not in calculate_metrics(
        read_facts(doc.replace(b">94<", b">93<"), **PERIOD)
    )


def test_conflicting_lease_location_disclosures_withhold_debt():
    face = (
        row("Current maturities", "LongTermDebtCurrent", 10)
        + row("Long-term debt", "LongTermDebtNoncurrent", 75)
        + row("Long-term debt", "LongTermDebtAndCapitalLeaseObligations", 75)
    )
    outside = row("Other current liabilities", "FinanceLeaseLiabilityCurrent", 3) + row(
        "Other noncurrent liabilities", "FinanceLeaseLiabilityNoncurrent", 4
    )
    inside = row(
        "Finance leases: current portion of long-term debt",
        "FinanceLeaseLiabilityCurrent",
        3,
    ) + row("Finance leases: long-term debt", "FinanceLeaseLiabilityNoncurrent", 4)
    doc = FILING.replace(
        b"</html>",
        f"<table>{face}</table><table>{outside}</table><table>{inside}</table></html>".encode(),
    )
    metrics = calculate_metrics(read_facts(doc, **PERIOD))
    assert "total_debt" not in metrics
    assert "gross_margin" in metrics


def test_debt_note_rounding_needs_matching_balance_sheet_and_precision():
    def total(inclusive, *, decimals="-6", current=12):
        amounts = {
            "DebtCurrent": current,
            "LongTermDebtNoncurrent": 80,
            "LongTermDebtAndCapitalLeaseObligationsCurrent": 12,
            "LongTermDebtAndCapitalLeaseObligations": 80,
            "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": inclusive,
        }
        rows = "".join(
            f'<ix:nonFraction name="g:{tag}" contextRef="closing" unitRef="money" decimals="{decimals if tag.endswith("IncludingCurrentMaturities") else "-6"}" scale="6">{value}</ix:nonFraction>'
            for tag, value in amounts.items()
        )
        facts = read_facts(
            FILING.replace(b"</html>", rows.encode() + b"</html>"), **PERIOD
        )
        return calculate_metrics(facts).get("total_debt")

    for inclusive in (91, 92, 93):
        assert total(inclusive) == 92_000_000
    assert total(90) is None
    assert total(91, current=13) == 93_000_000
    assert total(91, current=11) is None
    assert total(91, decimals="INF") is None
    assert total(91, decimals="-3") is None
