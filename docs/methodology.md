# Financial methodology

## Calculation choices

Return one value per metric and fiscal period. Distinguish reported amounts
from calculated results. Document assumptions here without publishing a
second value or a separate estimate label.

Unless a metric specifies otherwise, use the first qualifying value in this order.

1. **Conventional reported value.** Prefer the amount the company reports
   under its applicable accounting framework.
2. **Alternative reported value.** Accept an adjusted, non-GAAP or equivalent
   measure the company reports for the same financial concept. Differences in
   adjustments alone do not disqualify it.
3. **Calculated value.** Use the simplest calculation with compatible facts.
   Use a reliable breakdown before an approximation.
4. **Approximation.** Use the assumptions and fallbacks permitted for the metric.
5. **Unavailable.** If no meaningful value remains, leave only that result
   missing. A missing amount is distinct from a reported zero.

Prefer explicit numbers. On a debt or cash flow row, treat a dash in a
dated amount column as zero only when the same row gives a number for
another date. This includes capital spending and discontinued operations.
Leave empty cells missing. A percentage or change column cannot supply
the comparison.

Match the issuer, period, financial scope, units and applicable ownership basis.
Identify each disclosure from its place in the statement, standard tags and
dimensions. Use a small shared vocabulary of financial concepts when those
signals are insufficient. Accept equivalent wording and layouts across
issuers. Within each reporting tier, prefer primary financial statements
over summaries. For equally ranked values within
a filing, use the first qualifying occurrence. Across filings, apply the
[company history rules](#company-history). Do not reconstruct components, reproduce the
company's adjustments or seek a more precise alternative.

Select each input independently and reuse it across calculations. Conventional
and adjusted inputs may be combined when their period, units and scope match.
This applies to gross profit, operating income, EBIT, EBITDA and free cash flow
even when companies adjust for different expenses. Comparability can suffer.
Use facts already available for fallbacks. Do not fetch filings or rescan
disclosures solely to prove an input is missing.

When components need reconciliation, allow an absolute difference up to the
greater of 2% of the absolute reported total or the rounding allowance from
the disclosed precision. Do not use this test to recheck a qualifying total
or to combine amounts known to cover different activities. A difference in
the components alone does not disqualify a reported amount.

For example, with sales of 100, reported gross profit of 40 and cost of 59,
gross margin is 40%. If the company reports only adjusted gross profit of 42,
use 42%. If it reports neither measure, calculate 41%.

## Available fields

Use the fiscal start and end dates for income and cash flows, and the closing
date for balances. Apply the filing's sign and scale. Share counts use shares.
Ratios and growth rates are decimal fractions.

For Inline XBRL, use the cover's reporting date and its consolidated duration context.
When the reporting date tag is absent, use the unique consolidated duration
attached to the fiscal period focus. A conflicting date or ambiguous period
still prevents selection.

In an annual filing, a table headed only by fiscal years can contain a
quarterly tag on an annual amount. Use the annual period when the other
rows in the same column establish a single fiscal year with the same end
date. Otherwise omit the conflicting amount. This correction does not apply
to tables that present both annual and interim results.

Equivalent US GAAP and IFRS tags feed the same
calculations. A combined goodwill and intangible asset balance takes
priority over its components when calculating tangible book value.

Use one reporting currency for each request. The default is USD. A caller can
select another three-letter currency code with `currency`. Match the currency
in the filing's XBRL measures for both money and money per share. Leave a
missing amount unavailable. Never convert amounts or combine periods,
opening balances or labelled facts in different currencies.

In a filing with multiple currencies, use an untagged quarterly table only
when the consolidated annual revenue identifies the selected currency
unambiguously. A borrowing in another currency does not change the currency
of reported revenue.

`read_filing` returns the fields it recognizes in `filing.facts`. These facts
and the dictionary returned by `calculate_metrics` carry a `.currency` label.
For manual inputs, a plain dictionary defaults to USD. Use
`Metrics(values, currency="CAD")` to label Canadian-dollar inputs. Callers can
supply a share conversion or other missing inputs. Supply a closing price,
capital spending and any other monetary inputs in the same currency.
Bare numbers carry no currency information.
The reader recognizes standard tags and selected extensions. It cannot
identify every company-defined measure or extract untagged amounts reliably.

| Group | Input fields |
| --- | --- |
| Income | `revenue`, `net_interest_income`, `noninterest_income`, `gross_profit`, `operating_income`, `operating_expenses`, `costs_and_expenses`, `parent_net_income` |
| Cost of revenue | `cost_of_revenue`, `product_cost`, `service_cost`, `other_cost_of_revenue`, `direct_cost:<activity>` |
| Per share | `basic_eps`, `diluted_eps`, `basic_shares`, `diluted_shares` |
| Dividends | `common_income`, `common_dividends_paid`, `common_dividends_with_equivalents`, `dividends_paid`, `ordinary_dividends_paid`, `preferred_dividends_paid`, `preferred_income_claim`, `preferred_dividends`, `common_dividends_declared`, `common_cash_dividends_declared`, `dividend_per_share`, `declared_dividend_per_share` |
| Equity | `common_shares`, `issued_shares`, `treasury_shares`, `preferred_equity`, `noncontrolling_equity`, `goodwill_and_intangibles`, `goodwill`, `other_intangibles`, `finite_intangibles`, `indefinite_intangibles`, `crypto_assets`, `licenses`, `trademarks`, `residual_intangibles` |
| Partnership claims | `general_partner_equity`, `preferred_partner_equity` |
| Balance sheet | `total_assets`, `current_assets`, `cash_and_equivalents`, `cash`, `cash_equivalents`, `cash_including_restricted`, `restricted_cash`, `period_end_cash`, `total_liabilities`, `current_liabilities`, `working_capital`, `parent_equity`, `consolidated_equity` |
| Earnings | `pretax_income`, `pretax_before_affiliates`, `equity_method_income`, `statutory_tax_rate`, `national_tax_rate`, `continuing_income`, `consolidated_net_income`, `noncontrolling_income`, `income_tax`, `interest_income_expense_net`, `interest_expense`, `operating_interest_expense`, `interest_income`, `investment_income` |
| Additional reported amounts | `ebit`, `ebitda`, `free_cash_flow`, `combined_interest_expense`, `net_finance_costs`, `finance_costs` |
| D&A | `cash_flow_da`, `income_da`, `note_da`, `da_excluding_intangible_amortization`, `depreciation_and_depletion`, `depletion_and_amortization`, `depreciation`, `finance_lease_depreciation`, `intangible_amortization`, `software_amortization`, `other_amortization` |
| Borrowings | `debt_current`, `additional_current_debt`, `short_term_borrowings`, `short_term_bank_loans`, `other_short_term_borrowings`, `commercial_paper`, `current_maturities`, `debt_noncurrent`, `additional_noncurrent_debt`, `long_term_borrowings`, `total_borrowings` |
| Borrowing components | `secured_debt`, `unsecured_notes`, `notes_payable`, `loans_payable`, `drawn_credit`, `other_borrowings`, `other_secured_financings`, `additional_borrowings` |
| Debt including leases | `total_debt`, `unclassified_borrowings`, `debt_and_leases`, `current_maturities_with_leases`, `noncurrent_debt_with_leases`, `combined_current`, `combined_noncurrent` |
| Finance leases | `finance_leases`, `current_finance_leases`, `noncurrent_finance_leases`, `other_current_leases`, `other_noncurrent_leases` |
| IFRS lease liabilities of unspecified type | `ifrs_leases`, `ifrs_current_leases`, `ifrs_noncurrent_leases` |
| Cash flow | `operating_cash_flow`, `continuing_operating_cash_flow`, `discontinued_operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow`, `exchange_rate_effect`, `ppe_purchases`, `productive_asset_purchases` |
| Capital spending components | `utility_plant`, `nonutility_plant`, `property_purchases`, `capital_improvements`, `construction_in_progress`, `capex:<concept>`, `net_capex`, `combined_capex` |
| Real estate spending | `real_estate_development`, `tenant_improvements_and_commissions`, `property_improvements` |
| Other disclosures | `property_deposits`, `stock_split_ratio`, `closing_price` |

For multiple share classes, supply `converted_common_shares` on a common
conversion basis or `pooled_common_shares` for book value alone. A pooled
count cannot establish a common share price.

## Calculated metrics

The formulas below apply when a matching value is unavailable. Use the same
period and scope for each ratio. A zero denominator makes the ratio undefined.

Use reported parent income and equity when available. For partnerships,
partners' capital excluding noncontrolling interests is parent equity.
The total including those interests is consolidated equity. A single class
of partners' capital does not establish the total.

To derive a missing parent amount, subtract the corresponding signed
noncontrolling amount from the consolidated amount. If the noncontrolling
amount is missing, assume zero. This can misstate the parent's share.

### Sales and margins

Use consolidated revenue or net sales. A component such as product sales
represents the total only if it covers the entire business.
If there is no explicit revenue total, use a reported subtotal that
combines sales and other operating income before costs. Exclude a subtotal
that contains only other income. Keep operating profit after costs separate.

When investing is the entire business, use reported total investment
income before expenses as revenue. Exclude incidental investment returns,
gains on disposals and net investment income after expenses.

For banks, use reported net revenue on the requested accounting basis, even
when the components appear in a different table. If the only total is on a
different basis, use a disclosed adjustment or add operating net interest
income and noninterest income. A bank's total other income can supply the
noninterest component when the statement groups fees and other noninterest
activities there. A note that includes gross interest is not net revenue.
Do not add operating interest back to earnings.

| Metric | Calculation |
| --- | --- |
| `gross_profit` | Revenue less cost of revenue, subject to the [gross profit rules](#gross-profit) below |
| `operating_income` | Revenue less total operating costs or, if unavailable, gross profit less total operating expenses |
| `parent_net_income` | Consolidated net income less signed income attributable to noncontrolling interests |
| `gross_margin` | Gross profit divided by revenue |
| `operating_margin` | Operating income divided by revenue |
| `net_margin` | Parent net income divided by revenue |
| `ebitda_margin` | EBITDA divided by revenue |
| `free_cash_flow_margin` | Free cash flow divided by revenue |

For operating income, use expense totals. When starting from gross profit,
deduct only expenses outside the costs already counted. Do not reconstruct
operating expense totals from individual lines or reconcile a reconstructed
subtotal to pretax income.

#### Gross profit

Use reported gross profit, conventional first and adjusted second. If neither
is available, use the calculation that matches the financial presentation.

- **Banking.** For banks and comparable financial institutions, add net
  interest income and noninterest income. Both amounts must be available.
  Do not deduct provisions for credit losses. When the sum equals nonzero
  net revenue, gross margin is 100% by construction.
- **Other activities.** Subtract the reported total cost of revenue from
  consolidated revenue. If the total is missing, subtract the sum of
  available, non-overlapping costs of sales and principal inputs. Count
  each cost once. Prefer a qualifying direct cost subtotal over its underlying
  items, including when the caption starts with "Total". Exclude subtotals
  that combine unrelated operating expenses.

One qualifying cost is sufficient, including a reported zero. Keep consolidated
revenue even when costs cover only some activities, such as equipment sales
within a business that also provides financing. Do not require the corresponding
sales to reconcile to revenue or estimate missing costs. Partial costs can
overstate gross profit and gross margin.

Include the principal costs of producing, acquiring, processing, servicing
or delivering what the company sells. Identify them from the statement,
its tags, dimensions and captions. This includes supplies, extraction,
gathering, transportation, claims and loss adjustment, transaction losses
and the cost of operating a service network. For example, property or
network operations and maintenance can be a direct input. A general
operating expense total alone does not establish a direct cost.
Use the whole reported line
when it bundles a direct input with related overhead. Do not reconstruct
the bundle. Exclude unrelated operating expenses and separately reported
overhead, exploration, taxes and D&A.

If no reported value or applicable calculation qualifies, leave gross profit
unavailable. The reader names each `direct_cost:<activity>` input using the
statement caption or activity dimension. For each activity, prefer its
subtotal over separate regulated and unregulated amounts. Treat a revised
breakdown as a replacement for the earlier one.

The one-cost rule applies within a period. When deriving a
quarter or trailing year, combine comparable amounts only. For example,
do not subtract a quarter's fuel expense from a half-year total covering
all costs of sales. If a later filing combines the same named costs and
the comparison reconciles, group those costs in earlier periods that
report all of them. Keep the reported combined amount where available.

### EBIT and EBITDA

- **`ebit`** adds net financing interest expense to pretax income. If pretax
  income is missing, add income tax expense to continuing income, using
  consolidated net income when no separate continuing amount is available.
  Treat an untagged income tax charge as an expense regardless of how
  deductions are printed. A tax benefit increases after-tax income and
  enters the calculation as a negative expense. Exclude tax on other
  comprehensive income and a current charge split from deferred tax.
  If neither route is available, a subtotal before tax and equity-method
  earnings needs the signed affiliate income or loss on the same basis.
  Exclude interest incurred in running a financing business when separable.
- Use net interest expense directly or subtract interest income from gross
  expense. If the quarter reports either net interest or both components,
  keep that presentation instead of deriving another from cumulative figures.
  When filings switch between these presentations, put both periods
  on a net basis before subtracting. This requires both parts of the split.
  For a single period, use gross expense alone if interest income cannot be
  isolated. This can overstate EBIT. Mixed investment income does not qualify.
- If a company combines financing and other operations and their interest
  costs cannot be separated, prefer independently established operating income
  for missing EBIT. Only if that is unavailable, add combined interest expense
  to pretax income. This can overstate EBIT.
- Establish EBIT and operating income independently first. If only one is
  available, use it as an approximation of the other, even without gross profit.
  Never feed a substitute back into its source. The measures can differ by
  substantial nonoperating gains or losses.
- When neither measure is available and financing interest is missing,
  add reported net finance costs to pretax income, or use gross finance
  costs if the net amount is missing. Use the income statement total once.
  Exclude operating interest and lines explicitly mixed with unrelated
  items. Finance costs can include fees or accretion and overstate EBIT.
- If neither measure is available and no usable interest or finance cost
  remains, use pretax income for both EBIT and operating income. Apply this
  fallback to the completed period, after compatible trailing calculations.
  It can leave financing costs deducted and include nonoperating
  gains or losses. Do not record the missing financing cost as a reported zero.
- **`ebitda`** adds the selected D&A to EBIT. When operating income stands
  in for EBIT, this excludes nonoperating earnings.

#### Depreciation and amortization

For `depreciation_and_amortization`, choose the definition first. Within each
reported definition, prefer the consolidated cash flow statement, then the
income statement, then the notes. Stop at the first qualifying amount.

1. Depreciation and amortization alone.
2. Depreciation, depletion and amortization.
3. Depreciation, amortization and accretion.
4. Depreciation, amortization and other charges, such as decommissioning.
5. Sum non-overlapping components. Count equipment and right-of-use
   depreciation once each when a table separates the charges. For charges
   in separate notes, require distinct asset classes on the same balance
   sheet and matching depreciation tags for each class. Otherwise the
   equipment charge may already include lease depreciation. In a schedule
   of accumulated charges, use only the expense for the period. Exclude
   opening and closing balances and impairment.
   When depletion is reported together
   with depreciation or amortization, use that pair even if the third
   component is missing. A pair that includes accretion can also qualify.
   Add only a separately reported third component
   that does not overlap. Never add two pairs that both include depletion.
   Use a note to separate a mixed charge when the breakdown reconciles.
6. Use depreciation or amortization alone if only one is available.
   When neither broad component is reported, a separate technology or
   software amortization charge or finance lease depreciation on the
   primary cash flow statement can supply a partial amount.

Read the scope in the heading as well as the row. Depreciation explicitly
including amortization is a combined amount. When a statement separates
intangible amortization from depreciation and other amortization, include
both rows once. Prefer clearly identified statement amounts to an
unlabeled figure in a note. When deriving a quarter or trailing year, use
comparable reported totals before partial components.

Exclude mixed totals that explicitly include impairment or other exceptional
charges. Mixed charges can overstate D&A and EBITDA. A single component can
understate both. If none qualifies, leave D&A missing.

### Cash flow and liquidity

| Metric | Calculation |
| --- | --- |
| `free_cash_flow` | Operating cash flow less the magnitude of cash capital expenditures |
| `working_capital` | Reported working capital, otherwise current assets less current liabilities |
| `current_ratio` | Current assets divided by current liabilities |
| `cash_ratio` | Unrestricted cash and equivalents divided by current liabilities |

Use the final operating cash flow total. A subtotal before tax or interest
payments cannot replace a later net amount or complete split.

If the primary cash flow statement explicitly labels a continuing-operations
tag as total operating cash flow, use that amount when no conventional total
or split is reported. Identify the statement by its investing and financing
cash flows. No separate cash-change reconciliation is required.

When there is no reported total, add the signed operating cash flows from
continuing and discontinued operations. Both must be present for the same
issuer and period, even when they appear in separate tables. When comparing
a total with a compatible split, add the parts before differencing. Keep
comparable splits together when available in both periods. Subtract the
available cash capital spending for that period even if it covers only
continuing operations. For example, 1,000 plus 50 less 200 gives free cash
flow of 850.

Use a supplied CapEx amount when requested. Otherwise, for calculated free
cash flow, prefer an explicit cash CapEx total in investing activities
regardless of tag, then purchases of productive assets, then purchases of
property, plant and equipment. If gross spending is unavailable, use reported
purchases net of disposals, then spending bundled with related operating
investments.

Without a qualifying total, add the magnitudes of available, non-overlapping
cash spending on productive assets, construction, development and improvements.
One component is enough, including a reported zero. Zero purchases in one
category do not cancel spending reported in another. When the investing
section splits spending by asset type or consolidated entity, use distinct
components only in the absence of a qualifying total. Keep separate
purchases distinct with `capex:<concept>`. Use the lowercase tag for
tagged spending categories. For spending identified by its caption, use
the normalized caption so the same item can match an untagged interim row.
When a comparison renames a spending total or combines purchases, use the
new grouping for periods with all the original inputs if the comparison
reconciles. Zero alone cannot establish a match. Keep a total over a
narrower individual component. Never count the old lines alongside their
replacement.

Include leasing commissions
bundled with tenant improvements. Exclude business acquisitions, purchases of
existing real estate or securities, deposits and noncash additions. Include
capitalized exploration and evaluation spending and purchases of project
assets or rights in investing activities, even before production. Exclude
operating expenses, write-offs and recoveries. Do not
assume zero spending when no amount qualifies. Net or partial spending can
overstate free cash flow. Bundled investments can understate it. Negative free
cash flow is valid.

If the total assets row is unavailable, use the reported consolidated
total of liabilities and equity for that date. Do not sum individual items.

Prefer the reported current liabilities subtotal. If the consolidated
balance sheet shows only a current liabilities section and every liability
component in it is tagged current, use its printed total liabilities.
Leave unclassified balance sheets and mixed maturities out of this fallback.

Prefer a reported total for unrestricted cash and equivalents. If the
consolidated balance sheet splits the amount by business division, add
the non-overlapping balances once. When the balance sheet lists cash
and cash equivalents separately, add them once.
If it lists cash alone, use the explicit closing total for cash and
equivalents from the cash flow statement if available. Otherwise use cash
alone, which can understate available funds. Exclude short-term investments.
From a combined balance including restricted cash, deduct the restricted
amount once if known. Otherwise use the combined balance, which can
overstate available cash. If the balance sheet supplies none of these
figures, use closing cash from the cash flow statement for the same date.

If a company starts reporting exchange-rate effects separately, use the
revised cash-flow categories together. A later interim comparison can
complete the year when the changes in the three categories offset the
new exchange-rate line. Keep unaffected categories available.

### Debt and leverage

Prefer a reported total, even without a maturity breakdown. Use the table
headings and rows to check what a line labeled “Total” covers. Net debt, a
subsidiary subtotal and a balance before discounts or issuance costs do not
represent consolidated debt at carrying value.

If that total is missing, add available carrying amounts. Count notes, loans,
mortgages, drawn credit, commercial paper, securitized debt and finance
leases once. Exclude operating leases, undrawn credit, customer deposits and
a combined repurchase and securities lending balance. A guarantee or a
schedule of future payments alone does not establish total debt. Use a
separately identified carrying amount when available. Debt cannot exceed
liabilities for the same issuer, date and scope.

When a balance-sheet row combines borrowings with leases of unspecified
type, use the reported amount once. Do not add separate lease amounts
already covered by that row. This can materially increase reported debt
for companies with substantial leases. Exclude rows that explicitly
include operating leases.

If no borrowing or finance lease balance qualifies for the period, use
standalone IFRS lease liabilities of unspecified type as a debt estimate.
Respect the reported current and noncurrent split. Never add these amounts
to another debt figure or use explicitly identified operating leases.

Use the company's short-term and long-term classifications when the balance
sheet presents them separately, even without current liability subtotals.
Within each maturity, use its reported total or add distinct balances
such as bank loans and bonds. Include issued debt measured at fair value
and amortized cost once each when they are separate balances. Keep current
maturities in the bucket the company reports. Do not add them again or
invent a split for an undivided total.

On a balance sheet without current liability subtotals, include distinct
borrowings shown alongside long-term debt. Assign an amount to a maturity
only when the statement identifies it. Other separate balances contribute
to total debt as `additional_borrowings`.

Include finance leases only where they are outside the reported borrowing
amounts. If the same nonzero lease category is shown both inside debt and
in other liabilities for the same date, withhold debt calculations that
depend on its placement. Keep an independently reported debt total.
If an additional lease balance has no maturity breakdown, keep the
available borrowing amounts by maturity and add the lease only to total debt.
For example, 100 current and 900 long term plus 50 of unallocated leases
gives 100 current, 900 long term and 1,050 total.

When the consolidated balance sheet divides a debt category among divisions
or consolidated entities, add the non-overlapping amounts for that category.
The presentation can establish coverage without reconciliation to a second
total. Include a borrowing shown for just one division when it is the only
amount presented for that category. Skip overlapping subtotals and unresolved
intercompany eliminations. Never add these balances to a reported consolidated
borrowing total.

| Metric | Calculation |
| --- | --- |
| `current_debt` | Reported short-term borrowings and separate amounts due within a year |
| `long_term_debt` | Reported long-term borrowings including applicable finance leases |
| `total_debt` | Available borrowing and finance lease balances including unallocated amounts |
| `net_debt` | Total debt less unrestricted cash and equivalents |
| `debt_to_equity` | Total debt divided by parent equity |
| `debt_to_assets` | Total debt divided by total assets |
| `debt_to_ebitda` | Closing debt divided by positive full-year or trailing twelve-month EBITDA |

Count an explicitly reported borrowing or finance lease even when it is the
only component disclosed. This includes a zero balance on one facility or
lease category. Accept “no” or “none” tagged as zero for that balance.
If it is the only qualifying amount, total debt is zero. This partial
estimate can understate leverage and does not establish that the company
is debt-free. Leave total debt missing when no amount qualifies.

Use current or noncurrent debt alone when only one is available. A separate
notes balance is unnecessary. A note that repeats the current maturity as
its short-term total adds nothing to that maturity. Negative net debt
means net cash.

### Returns

Choose the ownership basis first. For ROA, ROE and ROIC, average opening
and closing balances when both are available on that basis. Use the opening
balance in the requested filing or other already parsed results. Otherwise
use the closing balance. Do not retrieve another filing solely for an opening
balance. Closing balances can distort returns after large balance changes.

- **`return_on_assets`** divides consolidated income by assets.
  If necessary, add signed noncontrolling income to parent income. Use
  parent income alone when group income cannot be determined.
- **`return_on_equity`** divides parent income by parent equity. Prefer closing
  parent equity over averaging it with an opening consolidated proxy. Use
  consolidated income and equity together if the parent pair is unavailable.
  A nonpositive selected equity denominator makes ROE undefined.
- **`return_on_invested_capital`** divides operating income multiplied by
  one minus the tax rate by positive invested capital.

#### Return on invested capital

Use the first available tax rate in this order.

1. Effective rate from income tax expense divided by positive pretax income.
2. Reported statutory rate.
3. Median valid historical effective rate for the issuer from available filings.
4. The applicable national rate for the reporting year when already known
   or supplied as `national_tax_rate` in `current.facts` to `returns()`.
5. A 21% estimate for US companies or when domicile is unknown. Do not
   look up domicile or rates. Leave ROIC missing for a known non-US domicile
   if no rate qualifies.

Pass a two-letter country code as `tax_domicile` to `returns()` when known.
Ticker lookups treat tax domicile as unknown.

Use rates from 0% through 100%. Use consolidated equity when available,
otherwise parent equity. Average debt plus equity less cash at the two dates.
If cash is missing at either date, average debt plus equity without deducting
cash at either date.

If opening capital is unavailable, use closing debt plus equity.

### Tangible book value

Use closing common shares for book value and market capitalization. If the
closing count is missing, subtract treasury shares from issued shares.
Use counts stated net of repurchases as they stand. If treasury shares are
unavailable and nothing indicates separate treasury holdings, use issued
shares as an estimate. This can overstate shares outstanding.
Use a disclosed conversion for share classes with different rights. Classes
with equal economic participation can share a book value calculation even
when their prices differ. For book value per share only, use basic
weighted-average shares as a last resort if a compatible closing count is
unavailable. Treat a negative count derived from issued and treasury shares
as unavailable. For trailing periods without a full-year count, use the standalone
quarter ending on the same date (`quarterly_basic_shares`). For Q4 book value
per share, if the quarterly basic count is also missing, use the fiscal year's
basic average ending on that date (`annual_basic_shares`). Issuance and buybacks
can make either average differ from the closing count. Never use diluted shares
for this fallback or weighted-average shares for market capitalization.

For partnerships, use outstanding common limited partner units as
`pooled_common_shares` for book value per unit. Start with total tangible
book value and subtract the signed general partner balance and any preferred
unit capital included in that total. A general partner deficit increases the
common partners' share. Skip preferred units already deducted as
`preferred_equity` or reported outside partners' capital. This allocation
leaves total tangible book value unchanged. Exclude subsidiary units when
the parent reports shareholders' equity.

Use share units stated on the count's row or heading, even when the
XBRL scale disagrees. Apply that scale once. A money scale alone does not
override a tagged share count.

For untagged interim basic shares, use explicit share units first.
A share count in a separate earnings-per-share table does not require
a monetary currency match. The issuer, share class and period must match.
When only money units are clear, compare possible scales for the reported
count with the same fiscal year's closing or basic share count. Use the
scale only if exactly one puts the result within a factor of ten of that
reference. Leave the count missing otherwise. The annual count determines
units only.

| Metric | Calculation |
| --- | --- |
| `tangible_book_value` | Parent equity less preferred equity, goodwill and other net intangibles |
| `tangible_book_value_per_share` | Tangible book value attributable to common holders divided by the corresponding share or unit count |
| `market_cap` | Closing price times corresponding closing common shares |
| `enterprise_value` | Market capitalization plus net debt, preferred equity and noncontrolling equity |

Deduct each claim or intangible once. Use a disclosed net
intangible total before its parts. Treat undisclosed deductions as zero,
which can overstate tangible book value. Negative book values are valid.

### Market valuation

Use the closing price for the same date and share class. A supplied price
overrides the filing price. Use carrying amounts for preferred and
noncontrolling equity in enterprise value, assuming zero for missing claims.
A missing price leaves book value available.

### Dividend payout ratio

For `dividend_payout_ratio`, divide common dividends by positive earnings
available to common shareholders.
Use common income directly or deduct preferred claims from parent income,
falling back to consolidated income. Zero or negative earnings make the ratio
undefined. A payout above 100% is possible.

1. Use common dividends paid, including equivalents when disclosed together.
   For a combined payment, subtract preferred payments once.
2. Use declared common cash dividends, then total common declarations.
3. Use dividends per share divided by positive diluted EPS. Use payments
   before declarations and match the period.
4. If no dividend amount is available and earnings are positive, assume
   zero dividends. No additional proof of absence is required.

## Company history

Use the latest comparable figures available for each metric, including
revisions. A closing balance belongs to its date. If a later comparison
updates it for one period, use the updated amount for that same balance
in every period ending on that date. Apply share splits only once.
If a later note revises assets without accompanying liabilities
or equity, keep the earlier balance sheet's paired assets and liabilities.
For an as-of result, use only reports available by that date.
A change in presentation matters when it changes what the amount includes.
Keep the more precise figure when a later filing uses coarser units and
the difference is less than one of those units. For example, keep $32.6
million when the next filing shows $33 million rounded to whole millions.
This can mask a small revision. For historical compatibility, apply the
[reconciliation tolerance](#calculation-choices) using the revised amount
as the reference. A revision within tolerance does not block a calculation unless
the financial scope explicitly changed. If a later filing reclassifies the
same interest amount for the same scope, apply the latest classification
consistently to the corresponding periods.

If the annual report separates continuing and discontinued operations,
use the first revised interim for that year that introduces the same
separation. Treat its continuing results as comparable with the annual
figures unless the available facts show a conflicting scope.

Use comparisons in the filing first. Retrieve another filing only when the
calculation needs historical inputs, never solely to improve precision.
Reuse parsed inputs across requests. Local filings require no network access.

### Prospectuses and registrations

When no 10-K, 20-F or 40-F is available, use the most recent 424B4 final
prospectus first. If it lacks usable annual statements, check the latest
S-1, F-1 and their amendments in order of filing date, newest first.
Use one qualifying document. Prefer a periodic report for any overlapping
date. A reference to financial statements filed elsewhere supplies no figures.

Use the issuer's historical consolidated statements. Exclude pro forma
figures, separate financial statements of acquired companies and tables
with unclear ownership. Use explicit fiscal year headings and reported
interim durations to distinguish annual, cumulative and quarterly amounts.
Match closing balances to the corresponding dates.

For an S-1 or S-1/A, treat an unqualified dollar sign in the first data row
of a historical statement as USD when the filing supplies no conflicting
currency. Apply the same rule to a 424B4 only when its SEC registration
number matches an S-1 or S-1/A for that issuer. Explicit currency labels
take priority. A dollar sign alone does not establish USD for an F-1,
an F-1/A or an unmatched final prospectus.

### Interim filings

Use a 10-Q when available. For gaps, ticker lookup searches the issuer's
6-K filings for results. Many 6-Ks describe unrelated events. Use the filing
date to find candidates and the financial statements to establish the period.
A tagged statement can share its contexts and units with the cover in the
same filing.

Use month-end quarters or 13-week quarters in a 52-week year to predict
interim dates. Accept a statement's explicit quarter or cumulative end date
up to seven calendar days before or after the expected close. Keep the
reported date. This tolerance applies only to finding the period. Match
balances on the actual date and combine only compatible periods.

Discovery considers filings submitted within 86 days of the expected
close. It favors financial statements and interim reports over summaries
and presentations. Check at most two candidates. Stop at the first usable
result unless it lacks total assets and the second exhibit belongs to the
same filing. Prefer fuller statements with total assets for the same
reported end date. Keep standalone quarters and comparative periods that
only the summary supplies. Late reports, irregular calendars and image-only
statements can leave gaps.

For an untagged table, match the issuer through the SEC filing record.
Use the annual report's fiscal calendar when available and confirm the quarter
or cumulative period from the column headings. Without an annual report,
check up to two candidates per calendar quarter of filing. Require a
reported close no more than 86 days before filing. Accept an untagged
interim only when the statement establishes the currency, units, an
unambiguous month-end date and a duration of three, six or nine months.
Use the reported period even if only a half-year is available. Never assign
six or nine months of flows to a standalone quarter. Match closing balances
on the confirmed date. Skip ambiguous headings and fiscal labels alone.

On a regular month-end calendar,
identify a fiscal year by the year it ends. For example, Q1 FY25 for a March
year-end closes in June 2024. In fiscal Q1, the quarter and
year to date cover the same period. If a quarter gives only an end date,
use the day after the preceding fiscal close when that start falls within
seven days of the inferred start. Apply this to both current and comparative
columns. Keep explicitly reported start dates. Accept “period ended” with a matching
end date and no conflicting duration. For later quarters, the heading must
distinguish a quarter from a cumulative period. For example, “three quarters
ended” means nine months. When a statement separates quarter and “up to”
columns, the latter gives the cumulative amount through the stated close.
Match balances by date. For month-and-year headings, require an unambiguous
sequence of dates and a regular month-end confirmed by a reporting period
in the same exhibit. Skip irregular or conflicting dates.

If a balance sheet continues in the next table without repeating the dates,
use the preceding headings for the same columns. A consolidated income or
cash flow statement can also carry its periods and units into the next
table when the first data row repeats a reported total with the same
label, amounts and column positions. Require at least two matching cells
after the label and at least one nonzero amount. Skip the carryover if a
heading intervenes or the period, units or business scope conflict. Stop
at the first new heading or change in layout.

Prefer consolidated statements to results summaries. Exclude divisional figures,
parent-only statements, percentages and change columns from consolidated
amounts. Distinguish profit attributable to owners from comprehensive
income and per-share amounts even when row labels repeat.
In one exhibit, a later statement with materially different revenue, pretax
income or consolidated net income for the same period can cover a
subsidiary or a translated set of accounts. Keep the first qualifying
consolidated statement and avoid filling its gaps from the conflicting
table. A group heading in a page banner does not establish the scope of
an individual business table.

When an exhibit presents a statement as a page image, use the text
embedded in the filing if it identifies the consolidated statement,
units and dated columns in a consistent order. Require one cell per
column on each accepted row. Skip incomplete rows and conflicting
headings. Do not infer figures from the image.

Read the scale from the table or its heading. Use the currency on the
column or table first. A single statement of currency for all amounts
in the exhibit also qualifies. If the currency is still unclear, require
annual revenue in the requested currency. When the table presents
multiple currencies, also require an explicit match in the column.
Use a current portion of long-term liabilities as debt only when its note
references identify borrowings. Never split a half-year amount evenly
between two quarters.

### Standalone quarters

Use a reported quarter first. A comparison in a later filing can supply
a missing quarter or cumulative period within the fiscal years in the
requested history. Use the same date tolerance as for interim discovery.
Keep the reported dates and skip ambiguous matches.

A difference between cumulative amounts and reported quarters does not
override an individual reported value.
When a quarter reports product and service costs, use that direct breakdown
before deriving a cost of revenue from cumulative periods. A reported total
still takes precedence.
Keep qualifying tagged amounts when a supplemental table disagrees.
For missing values, use separately identified quarter columns on the
regular fiscal calendar. When a row also shows a full-year total, match
it to the annual statement to establish the row's scope. Keep continuing
income separate from consolidated income.

Otherwise subtract compatible cumulative
amounts from the same fiscal year, using the company's actual fiscal dates,
including 52- and 53-week years.

| Quarter | Calculation for additive amounts |
| --- | --- |
| Q1 | First quarter as filed |
| Q2 | First half less Q1 |
| Q3 | First nine months less first half |
| Q4 | Full year less first nine months |

When the earlier cumulative amount is unavailable, subtract the complete
set of consecutive standalone quarters from the start of the fiscal year.
For example, Q4 revenue can use annual revenue less Q1, Q2 and Q3 revenue.
Apply this fallback only to additive amounts on a compatible basis. Never
use it for ratios, per-share figures or weighted-average shares.

If a revision makes the cumulative pair incompatible, keep the last
standalone quarter based on a comparable pair. If a revised quarter
omits an earlier profit measure, keep the last complete amount with
its corresponding sales for the margin. Never deduct old costs from
revised sales. The four quarters can differ from the revised annual total.

Use closing balances directly. When only balances are available, return
them for a confirmed quarter-end on the regular fiscal calendar. Use the
first day of the last three months or the start of the last 13 weeks in
a confirmed 52-week year. Skip ambiguous or irregular dates. Do not
assign cumulative flows or average shares to that quarter.
Calculate missing ratios from quarterly amounts.
Never subtract weighted-average share counts. If only cumulative basic or
diluted EPS is available, subtract the same EPS type on a common split basis.
Adjust a disclosed split once. Differences in dilution can affect this estimate.

## Growth and trailing twelve months

For year-over-year growth, subtract the prior value from the current value
and divide by the absolute prior value. A zero base makes growth undefined.
Apply this to revenue, gross profit, operating income, parent income, basic
and diluted EPS, EBIT, EBITDA, operating cash flow and free cash flow.

For compound annual growth, raise the ratio of ending to starting value to
the power of one divided by the number of years, then subtract one. Use
positive endpoints and a positive whole number of years. Revenue CAGR uses
the two endpoints even when the business mix has changed.

Use the full year at fiscal year-end. Otherwise add current year-to-date
results to the preceding fiscal year and subtract the comparable prior
year-to-date amount. For each missing additive measure, sum four consecutive
standalone quarters unless a material incompatibility is already known.
Comparative quarters in the supplied reports can complete the first
trailing year even if they precede the requested dates. No further
proof of compatibility is required. Keep closing balances,
calculate missing ratios from trailing amounts and exclude EPS and
weighted-average shares from sums.

If a revision blocks both routes for an additive measure, keep its last
complete calculation for the same dates on a comparable basis. Use only
the reports already available. Never combine a revised annual figure with
incompatible interim figures. Keep other measures on their latest available
basis. The recovered amount can differ from later restatements.
When calculating a margin from a recovered profit or cash flow, use the
revenue from that calculation if a revision materially changed sales.
This keeps the numerator and denominator on the same basis while the
revenue series retains the latest comparable value.

When neither flow calculation is available, keep the closing balances
at a confirmed regular quarter-end. Use the preceding twelve months or
52 weeks on the same calendar as the standalone quarter. Skip ambiguous
or irregular dates. Do not copy quarterly or cumulative flows into the
trailing year.
