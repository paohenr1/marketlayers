from decimal import Decimal

import pytest
from test_sales import COVER

from marketlayers import calculate_metrics, read_filing


def test_consolidated_profit_bridge_and_interest_income():
    facts = {
        "consolidated_net_income": 80,
        "parent_net_income": 60,
        "income_tax": 20,
        "interest_expense": 4,
        "interest_income": 9,
        "depreciation": 10,
        "intangible_amortization": 5,
        "revenue": 200,
    }
    values = calculate_metrics(facts)
    assert values["ebit"] == 95
    assert values["depreciation_and_amortization"] == 15
    assert values["ebitda"] == 110
    assert values["ebitda_margin"] == Decimal("0.55")
    assert not values.estimates
    del facts["consolidated_net_income"]
    assert "ebit" not in calculate_metrics(facts)


def test_estimates_and_unavailable_inputs():
    facts = {
        "pretax_income": 20,
        "operating_income": 18,
        "interest_expense": 4,
        "depreciation": 5,
        "revenue": 0,
    }
    result = calculate_metrics(facts)
    assert result["ebitda"] == 29
    assert set(result.estimates) == {"ebit", "depreciation_and_amortization", "ebitda"}
    assert "ebitda_margin" not in result
    facts["investment_income"] = 10
    result = calculate_metrics(facts)
    assert "ebit" not in result
    assert result["ebitda"] == 23
    assert "operating" in result.estimates["ebitda"]
    del facts["depreciation"]
    assert "ebitda" not in calculate_metrics(facts)


def test_cash_flow_da_wins_over_income_and_notes():
    def table(anchor, amount, label="Depreciation and amortization"):
        return f"""<table><tr><td>{label}</td><td>
        <ix:nonFraction name="g:DepreciationDepletionAndAmortization" contextRef="year" unitRef="money">{amount}</ix:nonFraction>
        </td></tr><tr><td><ix:nonFraction name="g:{anchor}" contextRef="year" unitRef="money">80</ix:nonFraction></td></tr></table>""".encode()

    document = COVER.replace(
        b"</html>",
        table("NetCashProvidedByUsedInOperatingActivities", 30)
        + table("OperatingIncomeLoss", 25)
        + table("Other", 33)
        + b"</html>",
    )
    values = calculate_metrics(read_filing(document).facts)
    assert values["depreciation_and_amortization"] == 30
    assert values["ebitda"] == 105
    assert "ebitda_margin" in values.estimates
    changed = document.replace(b"and amortization", b"amortization and impairment", 1)
    assert (
        calculate_metrics(read_filing(changed).facts)["depreciation_and_amortization"]
        == 25
    )
    with pytest.raises(ValueError, match="Unsupported numeric"):
        read_filing(document.replace(b">30</ix", b' format="ixt:fixed-zero">30</ix'))


def test_zero_and_conflicting_interest():
    facts = {
        "pretax_income": 10,
        "interest_income_expense_net": 0,
        "depreciation": 0,
        "intangible_amortization": 0,
    }
    assert calculate_metrics(facts)["ebitda"] == 10
    result = calculate_metrics({**facts, "interest_expense": 5, "interest_income": 1})
    assert "ebit" not in result
    assert result["depreciation_and_amortization"] == 0


def test_nonoperating_net_interest_and_broad_cash_flow_tag():
    document = COVER.replace(
        b"</html>",
        b"""
    <table><tr><td>Interest expense, net</td><td>
    <ix:nonFraction name="g:InterestIncomeExpenseNonoperatingNet" contextRef="year" unitRef="money" sign="-">7</ix:nonFraction></td></tr>
    <tr><td>Depreciation and amortization</td><td>
    <ix:nonFraction name="g:DepreciationAmortizationAndAccretionNet" contextRef="year" unitRef="money">4</ix:nonFraction></td></tr>
    <tr><td><ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities" contextRef="year" unitRef="money">60</ix:nonFraction></td></tr></table>
    </html>""",
    )
    facts = read_filing(document).facts
    assert calculate_metrics(dict(facts, pretax_income=35))["ebitda"] == 46
    income = read_filing(
        document.replace(b"Interest expense, net", b"Interest income")
    ).facts
    assert "interest_income_expense_net" not in income
    assert income["cash_flow_da"] == 4
    mixed = document.replace(b"and amortization", b"amortization and accretion")
    assert "cash_flow_da" not in read_filing(mixed).facts


def test_parent_income_from_signed_noncontrolling_share():
    facts = {"revenue": 100, "consolidated_net_income": 10, "noncontrolling_income": -2}
    assert calculate_metrics(facts) == {
        "parent_net_income": 12,
        "net_margin": Decimal("0.12"),
    }
    del facts["noncontrolling_income"]
    assert "net_margin" not in calculate_metrics(facts)


def test_operating_income_requires_reconciled_statement():
    def cell(tag, amount):
        return f'<tr><td><ix:nonFraction name="g:{tag}" contextRef="year" unitRef="money">{amount}</ix:nonFraction></td></tr>'

    rows = (
        cell("GrossProfit", 70)
        + cell("SellingGeneralAndAdministrativeExpense", 20)
        + cell("InterestExpense", 7)
        + cell("RestructuringCharges", 4)
        + cell("OtherNonoperatingIncomeExpense", 2)
        + cell(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            41,
        )
    )

    def metrics(body):
        doc = COVER.replace(b"</html>", f"<table>{body}</table></html>".encode())
        return calculate_metrics(read_filing(doc).facts)

    values = metrics(rows)
    assert values["operating_income"] == 46
    assert values["operating_margin"] == Decimal(46) / 1200500000
    for changed in (
        rows.replace(">4<", ">3<"),
        rows.replace("RestructuringCharges", "OtherExpense"),
        rows.replace(">7<", ">8<"),
    ):
        result = metrics(changed)
        assert "operating_margin" not in result
        assert result["gross_margin"] == values["gross_margin"]
    assert "operating_income" not in metrics(rows + cell("OperatingIncomeLoss", 47))


def test_reconcile_operating_credits_and_expenses():
    def row(label, tag, value):
        return f'<tr><td>{label}</td><td><ix:nonFraction name="{tag}" contextRef="year" unitRef="money" decimals="-3" scale="3">{value}</ix:nonFraction></td></tr>'

    def metrics(body, note=""):
        table = f'<table xmlns:example="https://example.org/2023">{body}</table>{note}'
        return calculate_metrics(
            read_filing(COVER.replace(b"</html>", table.encode() + b"</html>"))
        )

    base = (
        row("Gross profit", "g:GrossProfit", 90)
        + row("Selling costs", "g:SellingGeneralAndAdministrativeExpense", 30)
        + row("Research", "g:ResearchAndDevelopmentExpense", 7)
    )
    credit = row(
        "Intellectual property and custom development income",
        "example:IntellectualPropertyAndCustomDevelopmentIncome",
        6,
    )
    other = row("Other (income) and expense", "example:OtherExpenseAndIncome", 3)
    interest = row("Interest expense", "g:InterestExpense", 5)
    total = row("Total expense and other (income)", "example:ExpenseAndIncomeOther", 39)
    pretax = row(
        "Before tax",
        "g:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        50,
    )
    body = base + credit + other + interest + total + pretax
    direct = row("Operating profit", "example:OperatingProfit", 58)
    reported = metrics(base + direct + other + interest + pretax)
    assert reported["operating_margin"] == Decimal(58000) / 1200500000
    assert "operating_income" not in reported.estimates
    assert metrics(body + direct)["operating_income"] == 59000
    values = metrics(body)
    assert values["operating_income"] == 59000
    assert values["operating_margin"] == Decimal(59000) / 1200500000
    assert "operating_income" in values.estimates
    for bad in (
        body.replace("Intellectual property", "Investment"),
        body.replace(">6<", ">10<"),
        body.replace(">50<", ">48<"),
        body.replace(">39<", ">35<"),
        body.replace(credit, ""),
    ):
        assert "operating_income" not in metrics(bad)
    fallback = metrics(base + other + pretax)
    assert fallback["operating_income"] == 53000
    assert "operating_income" not in metrics(base + other + interest + pretax)
    costs = row("", "example:CostsExpensesAndOther", "1200450")
    with_note = metrics(base + other + costs + pretax, f"<table>{interest}</table>")
    assert with_note["operating_income"] == 53000
    assert "operating_income" not in metrics(
        base + other + costs.replace("1200450", "1200449") + pretax
    )


def test_rounded_expenses_use_reconciled_subtotal_without_note_interest():
    facts = {
        "revenue": Decimal("200E3"),
        "cost_of_revenue": Decimal("80E3"),
        "selling_general_administrative": Decimal("50E3"),
        "other_nonoperating_income": Decimal("-9E3"),
        "total_expenses": Decimal("140E3"),
        "pretax_income": Decimal("60E3"),
        "interest_expense": 4000,
    }
    assert calculate_metrics(facts)["operating_income"] == 69000
    facts["total_expenses"] = Decimal("141E3")
    assert "operating_income" not in calculate_metrics(facts)
    facts["total_expenses"] = Decimal("140E3")
    facts["selling_general_administrative"] = Decimal("47E3")
    assert "operating_income" not in calculate_metrics(facts)


def test_separate_finance_lease_depreciation_requires_a_reconciled_note():
    lines = [
        ("Depreciation", "Depreciation", 250),
        ("Depletion", "Depletion", 40),
        ("Accretion", "AssetRetirementObligationAccretionExpense", 15),
        (
            "Depreciation of finance leases",
            "FinanceLeaseRightOfUseAssetAmortization",
            12,
        ),
        ("Amortization of intangibles", "AmortizationOfIntangibleAssets", 20),
        (
            "Total depreciation, depletion, accretion and amortization",
            "DepreciationDepletionAndAmortization",
            337,
        ),
    ]
    rows = "".join(
        f'<tr><td>{label}</td><td><ix:nonFraction name="g:{tag}" contextRef="year" unitRef="money" decimals="-3" scale="3">{amount}</ix:nonFraction></td></tr>'
        for label, tag, amount in lines
    ).encode()
    doc = COVER.replace(
        b"</html>",
        b'<ix:nonFraction name="g:OperatingIncomeLoss" contextRef="year" unitRef="money">500000</ix:nonFraction><table>'
        + rows
        + b"</table></html>",
    )
    for valid in (
        doc,
        doc.replace(b">337<", b">338<"),
        doc.replace(b"Depreciation of finance leases", b"Finance lease depreciation"),
        doc.replace(
            b"Total depreciation, depletion, accretion and amortization", b"Total"
        ),
    ):
        result = calculate_metrics(read_filing(valid))
        assert result["depreciation_and_amortization"] == 282000
        assert result["ebitda"] == 782000
    for changed in (
        doc.replace(b">337<", b">325<"),
        doc.replace(b"Depreciation of finance leases", b"Operating lease expense"),
        doc.replace(b">337<", b">339<"),
        doc.replace(b">337<", b">338<").replace(b'decimals="-3"', b'decimals="INF"'),
        doc.replace(b"<tr><td>Depletion", b"</table><table><tr><td>Depletion"),
    ):
        result = calculate_metrics(read_filing(changed))
        assert result["depreciation_and_amortization"] == 270000
        assert result["ebitda"] == 770000


def test_statement_interest_requires_complete_labels_and_matching_earnings():
    doc = COVER.replace(
        b"</html>",
        b"""
    <table>
    <tr><td>Interest income</td><td><ix:nonFraction name="g:InterestAndFeeIncomeLoansAndLeases" contextRef="year" unitRef="money">8</ix:nonFraction></td></tr>
    <tr><td>Interest expense</td><td><ix:nonFraction name="g:InterestExpenseBorrowings" contextRef="year" unitRef="money">17</ix:nonFraction></td></tr>
    <tr><td>Tax</td><td><ix:nonFraction name="g:IncomeTaxExpenseBenefit" contextRef="year" unitRef="money" sign="-">3</ix:nonFraction></td></tr>
    <tr><td>Net income</td><td><ix:nonFraction name="g:ProfitLoss" contextRef="year" unitRef="money">50</ix:nonFraction></td></tr>
    </table></html>""",
    )
    assert calculate_metrics(read_filing(doc))["ebit"] == 56
    for changed in (
        doc.replace(b"Interest income", b"Interest income and fees"),
        doc.replace(b'unitRef="money">8<', b'unitRef="other">8<'),
        doc.replace(b"<tr><td>Tax", b"</table><table><tr><td>Tax"),
    ):
        filing = read_filing(changed)
        assert "ebit" not in calculate_metrics(filing)
        assert filing.facts["consolidated_net_income"] == 50
    debt = (
        doc.replace(b"InterestExpenseBorrowings", b"InterestExpenseDebt")
        .replace(b"InterestAndFeeIncomeLoansAndLeases", b"OperatingIncomeLoss")
        .replace(b"Interest income", b"Operating income")
    )
    assert calculate_metrics(read_filing(debt))["ebit"] == 64
    assert "ebit" not in calculate_metrics(
        read_filing(debt.replace(b"Interest expense", b"Interest expense on mortgages"))
    )


def test_interest_income_reconciles_to_earnings_or_financing_note():
    def line(tag, amount, label=""):
        return f'<tr><td>{label}</td><td><ix:nonFraction name="g:{tag}" contextRef="year" unitRef="money">{amount}</ix:nonFraction></td></tr>'.encode()

    pretax = line(
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        90,
    )
    expense = line("InterestExpense", 15, "Interest expense")
    income = line("InterestAndOtherIncome", 5, "Interest income")

    def filing(rows):
        return read_filing(
            COVER.replace(b"</html>", b"<table>" + rows + b"</table></html>")
        )

    face = line("OperatingIncomeLoss", 100) + income + expense + pretax
    note = (
        pretax
        + b"</table><table>"
        + income.replace(
            b"InterestAndOtherIncome",
            b"InterestIncomeDepositsWithFinancialInstitutions",
        )
        + expense
        + line("OtherFinancialIncomeExpenseNet", 3, "Other financial income (expense)")
        .replace(b"g:OtherFinancial", b"e:OtherFinancial")
        .replace(b"<tr>", b'<tr xmlns:e="https://example.org/">')
        + line("OtherNonoperatingIncomeExpense", 7).replace(
            b'unitRef="money"', b'unitRef="money" sign="-"'
        )
    )
    assert (
        "interest_income"
        not in filing(note.replace(b"Other financial", b"Operating")).facts
    )
    net = filing(pretax + expense.replace(b"Interest expense", b"Net interest expense"))
    assert net.facts["interest_income_expense_net"] == -15
    assert "interest_expense" not in net.facts
    assert "ebit" not in calculate_metrics(net).estimates
    reversed_sign = line("InterestIncomeExpenseNet", 15, "Interest expense-net")
    assert "ebit" not in calculate_metrics(filing(pretax + reversed_sign))
    assert (
        calculate_metrics(
            filing(
                pretax
                + reversed_sign
                + expense.replace(b"Interest expense", b"Interest expense, net")
            )
        )["ebit"]
        == 105
    )
    for rows in (face, note):
        result = calculate_metrics(filing(rows))
        assert result["ebit"] == 100 and "ebit" not in result.estimates
        for changed in (
            rows.replace(b">5<", b">6<"),
            rows.replace(b"Interest income", b"Interest income and fees"),
            rows.replace(b"Interest expense", b"Interest expense, net"),
        ):
            assert "interest_income" not in filing(changed).facts


def test_interest_note_matches_the_income_statement_and_reconciles():
    def row(tag, amount, label=""):
        return f'<tr><td>{label}</td><td><ix:nonFraction name="g:{tag}" contextRef="year" unitRef="money">{amount}</ix:nonFraction></td></tr>'.encode()

    total = row("OtherNonoperatingIncomeExpense", 12, "Other income, net")
    face = (
        row("InterestExpense", 20, "Interest expense")
        + total
        + row("IncomeTaxExpenseBenefit", 3)
        + row("ProfitLoss", 77)
    )
    note = (
        row("InterestIncomeExpenseNonoperatingNet", 8, "Interest income")
        + row("OtherIncome", 4)
        + total
    )

    def review(rows):
        return calculate_metrics(
            read_filing(
                COVER.replace(
                    b"</html>",
                    b"<table>" + face + b"</table><table>" + rows + b"</table></html>",
                )
            )
        )

    assert review(note)["ebit"] == 92
    for changed in (
        note.replace(b">8<", b">9<"),
        note.replace(b">8<", b">9<").replace(b">12<", b">13<"),
        note.replace(b"Interest income", b"Interest income and fees"),
        note.replace(b'contextRef="year"', b'contextRef="closing"', 1),
    ):
        result = review(changed)
        assert result["ebit"] == 100 and "ebit" in result.estimates


def test_interest_inside_operating_expenses_does_not_proxy_for_net_interest():
    def row(tag, amount):
        return f'<tr><td><ix:nonFraction name="g:{tag}" contextRef="year" unitRef="money">{amount}</ix:nonFraction></td></tr>'.encode()

    revenue = row("OtherIncome", 40) + row("Revenues", 200)
    expense = row("InterestExpense", 25)
    total = row("CostsAndExpenses", 100)
    tax = row("IncomeTaxExpenseBenefit", 20) + row("ProfitLoss", 80)

    def filing(rows):
        return read_filing(
            COVER.replace(
                b"</html>", b"<table>" + rows + tax + b"</table></html>"
            ).replace(
                b"g:RevenueFromContractWithCustomerExcludingAssessedTax", b"g:Unrelated"
            )
        )

    operating = filing(revenue + expense + total)
    assert operating.facts["operating_interest_expense"] == 25
    assert "ebit" not in calculate_metrics(operating)
    assert calculate_metrics(filing(revenue + total + expense))["ebit"] == 125


def test_continuing_income_excludes_discontinued_loss_from_ebit_and_tax_rate():
    from marketlayers import returns

    doc = COVER.replace(
        b"</html>",
        b"""
    <ix:nonFraction name="g:IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest" contextRef="year" unitRef="money">80</ix:nonFraction>
    <ix:nonFraction name="g:ProfitLoss" contextRef="year" unitRef="money">50</ix:nonFraction>
    <ix:nonFraction name="g:IncomeTaxExpenseBenefit" contextRef="year" unitRef="money">20</ix:nonFraction>
    <ix:nonFraction name="g:InterestExpenseNonoperating" contextRef="year" unitRef="money">5</ix:nonFraction>
    </html>""",
    )
    f = read_filing(doc)
    assert calculate_metrics(f)["ebit"] == 105
    assert f.facts["consolidated_net_income"] == 50
    capital = f._replace(
        facts={
            **f.facts,
            "operating_income": 110,
            "debt_noncurrent": 30,
            "parent_equity": 70,
        }
    )
    assert returns(capital)["return_on_invested_capital"] == Decimal("0.88")
    assert calculate_metrics({**f.facts, "pretax_income": 101})["ebit"] == 106


def test_cash_flow_amortization_includes_product_costs_once():
    doc = COVER.replace(
        b"</html>",
        b"""
    <ix:nonFraction name="g:AmortizationOfIntangibleAssets" contextRef="year" unitRef="money">20</ix:nonFraction>
    <table xmlns:a="https://example.com/accounts">
    <tr><td>Depreciation</td><td><ix:nonFraction name="g:Depreciation" contextRef="year" unitRef="money">30</ix:nonFraction></td></tr>
    <tr><td>Amortization of intangible assets and product certification costs</td><td><ix:nonFraction name="a:ProductCostAmortization" contextRef="year" unitRef="money">24</ix:nonFraction></td></tr>
    <tr><td>Operating cash flow</td><td><ix:nonFraction name="g:NetCashProvidedByUsedInOperatingActivities" contextRef="year" unitRef="money">64</ix:nonFraction></td></tr>
    </table></html>""",
    )
    assert calculate_metrics(read_filing(doc))["depreciation_and_amortization"] == 54
    for change in (
        doc.replace(b"product certification", b"debt issuance"),
        doc.replace(b"OperatingActivities", b"OtherActivities"),
        doc.replace(b'unitRef="money">24', b'unitRef="wrong">24'),
    ):
        assert (
            calculate_metrics(read_filing(change))["depreciation_and_amortization"]
            == 50
        )


def test_segment_da_total_needs_explicit_scope():
    doc = COVER.replace(
        b"</html>",
        b"""
    <p>Depreciation and amortization expense by segment for the year:</p>
    <ix:nonNumeric name="g:SegmentDisclosureTextBlock" contextRef="year">
    <table><tr><td>Total</td><td><ix:nonFraction name="g:DepreciationDepletionAndAmortization" contextRef="year" unitRef="money">45</ix:nonFraction></td></tr></table>
    </ix:nonNumeric></html>""",
    )
    assert calculate_metrics(read_filing(doc))["depreciation_and_amortization"] == 45
    for change in (
        doc.replace(b"expense by", b"and depletion by"),
        doc.replace(b"Total", b"Corporate"),
        doc.replace(b"expense by", b"expense and impairment by"),
    ):
        assert "depreciation_and_amortization" not in calculate_metrics(
            read_filing(change)
        )


def test_amortization_components_explain_mixed_total():
    rows = b""
    doc = COVER
    for ref, member, amount in [
        (b"sw", b"ComputerSoftwareIntangibleAssetMember", 4),
        (b"other", b"OtherIntangibleAssetsMember", 7),
    ]:
        context = b"""
        <x:context id="%s"><x:entity><x:identifier scheme="http://www.sec.gov/CIK">0000000123</x:identifier>
        <x:segment><d:explicitMember xmlns:d="http://xbrl.org/2006/xbrldi" dimension="g:FiniteLivedIntangibleAssetsByMajorClassAxis">g:%s</d:explicitMember></x:segment></x:entity>
        <x:period><x:startDate>2023-01-01</x:startDate><x:endDate>2023-12-31</x:endDate></x:period></x:context>""" % (
            ref,
            member,
        )
        doc = doc.replace(b"</html>", context + b"</html>")
        rows += (
            b'<tr><td>Amortization</td><td><ix:nonFraction name="g:AmortizationOfIntangibleAssets" contextRef="%s" unitRef="money">%d</ix:nonFraction></td></tr>'
            % (ref, amount)
        )
    doc = doc.replace(
        b"</html>",
        b"""<table><tr><td>Depreciation</td><td><ix:nonFraction name="g:Depreciation" contextRef="year" unitRef="money">12</ix:nonFraction></td></tr>"""
        + rows
        + b"""
    <tr><td>Total - Depreciation, amortization and impairment</td><td><ix:nonFraction name="g:DepreciationDepletionAndAmortization" contextRef="year" unitRef="money">23</ix:nonFraction></td></tr></table></html>""",
    )
    result = calculate_metrics(read_filing(doc))
    assert result["depreciation_and_amortization"] == 23
    assert "depreciation_and_amortization" not in result.estimates
    for changed in (
        doc.replace(b">23<", b">24<"),
        doc.replace(
            b"OtherIntangibleAssetsMember", b"ComputerSoftwareIntangibleAssetMember"
        ),
        doc.replace(b'contextRef="sw"', b'contextRef="closing"'),
    ):
        estimate = calculate_metrics(read_filing(changed))
        assert estimate["depreciation_and_amortization"] == 12
        assert (
            estimate.estimates["depreciation_and_amortization"] == "depreciation only"
        )


def test_mixed_investment_row_prevents_gross_interest_addback():
    doc = COVER.replace(
        b"</html>",
        b"""
    <table>
    <tr><td>Operating income</td><td><ix:nonFraction name="g:OperatingIncomeLoss" contextRef="year" unitRef="money">80</ix:nonFraction></td></tr>
    <tr><td>Interest expense</td><td><ix:nonFraction name="g:InterestExpense" contextRef="year" unitRef="money">5</ix:nonFraction></td></tr>
    <tr><td>Investment income (expense) and other</td><td><ix:nonFraction name="g:OtherNonoperatingIncomeExpense" contextRef="year" unitRef="money">9</ix:nonFraction></td></tr>
    <tr><td>Income before tax</td><td><ix:nonFraction name="g:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest" contextRef="year" unitRef="money">84</ix:nonFraction></td></tr>
    <tr><td>Depreciation and amortization</td><td><ix:nonFraction name="g:DepreciationAndAmortization" contextRef="year" unitRef="money">10</ix:nonFraction></td></tr>
    </table></html>""",
    )
    result = calculate_metrics(read_filing(doc))
    assert "ebit" not in result and result["ebitda"] == 90
    assert result.estimates["ebitda"] == "operating income basis"
    other = doc.replace(
        b"Investment income (expense) and other", b"Gain on asset sales"
    )
    assert calculate_metrics(read_filing(other))["ebit"] == 89


def test_operating_interest_is_already_in_bank_revenue():
    body = b"""
    <table><tr><td>Net interest income</td>
    <td><ix:nonFraction name="g:InterestIncomeExpenseNet" contextRef="year" unitRef="money">46</ix:nonFraction></td></tr>
    <tr><td>Noninterest income</td><td><ix:nonFraction name="g:NoninterestIncome" contextRef="year" unitRef="money">25</ix:nonFraction></td></tr>
    <tr><td>Income tax</td><td><ix:nonFraction name="g:IncomeTaxExpenseBenefit" contextRef="year" unitRef="money">2</ix:nonFraction></td></tr>
    <tr><td>Net income</td><td><ix:nonFraction name="g:NetIncomeLoss" contextRef="year" unitRef="money">7</ix:nonFraction></td></tr>
    </table>"""
    doc = COVER.replace(
        b"RevenueFromContractWithCustomerExcludingAssessedTax", b"Other"
    ).replace(b"</html>", body + b"</html>")
    f = read_filing(doc)
    m = calculate_metrics(dict(f.facts, pretax_income=9))
    assert m["revenue"] == 71 and m["net_margin"] == Decimal(7) / 71
    assert "ebit" not in m
    total = b'<tr><td>Total net revenue</td><td><ix:nonFraction name="g:RevenuesNetOfInterestExpense" contextRef="year" unitRef="money">71</ix:nonFraction></td></tr>'
    reported = doc.replace(b"</table>", total + b"</table>")
    assert read_filing(reported).facts["revenue"] == 71
    with pytest.raises(ValueError, match="revenue"):
        read_filing(reported.replace(b">71<", b">72<"))
    partial = doc.replace(b'NoninterestIncome"', b'NoninterestIncomeOther"')
    assert "revenue" not in calculate_metrics(read_filing(partial))


def test_interest_income_in_other_income_offsets_expense_only_once():
    doc = COVER.replace(
        b"</html>",
        b"""
    <table><tr><td>Interest expense, net</td><td><ix:nonFraction name="g:InterestExpense" contextRef="year" unitRef="money">7</ix:nonFraction></td></tr></table>
    <p>Interest income is recognized in other non-operating income. We recorded <ix:nonFraction name="g:InterestIncomeExpenseNet" contextRef="year" unitRef="money">5</ix:nonFraction> of interest income.</p></html>""",
    )
    assert read_filing(doc).facts["interest_income_expense_net"] == -2
    with pytest.raises(ValueError, match="Conflicting"):
        read_filing(doc.replace(b"other non-operating", b"operating"))


def test_gross_broker_revenues_reconcile_to_net_before_calculation():
    doc = COVER.replace(
        b"RevenueFromContractWithCustomerExcludingAssessedTax", b"Other"
    ).replace(
        b"</html>",
        b"""
    <table>
    <tr><td>Total revenues</td><td><ix:nonFraction name="g:Revenues" contextRef="year" unitRef="money">127</ix:nonFraction></td></tr>
    <tr><td>Interest expense</td><td><ix:nonFraction name="g:InterestExpenseOperating" contextRef="year" unitRef="money">12</ix:nonFraction></td></tr>
    <tr><td>Net revenues</td><td><ix:nonFraction name="g:RevenuesNetOfInterestExpense" contextRef="year" unitRef="money">115</ix:nonFraction></td></tr>
    </table></html>""",
    )
    assert read_filing(doc).facts["revenue"] == 115
    assert (
        read_filing(doc.replace(b"InterestExpenseOperating", b"InterestExpense")).facts[
            "operating_interest_expense"
        ]
        == 12
    )
    with pytest.raises(ValueError, match="revenue"):
        read_filing(doc.replace(b">127<", b">128<"))
