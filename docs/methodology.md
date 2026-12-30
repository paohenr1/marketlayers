# Financial methodology

## Calculation choices

Return one value per metric and fiscal period. Distinguish reported amounts
from calculated results. Document assumptions here without publishing a
second value or a separate estimate label.

1. **Use the reported value.** Match the issuer, period, ownership, units and
   financial definition. Accept equivalent wording, tags and layouts. A matching
   primary statement takes precedence over a summary. Stop once the amount
   is established. Do not reconstruct it to check the arithmetic.
2. **Calculate only what is missing.** Use compatible facts already available.
   A note can separate a mixed amount when its components explain the total
   at the filing's precision. Use a reliable breakdown before an approximation.
3. **Apply the metric's fallback.** Use only the assumptions specified for that
   measure. A missing amount is distinct from a reported zero.
4. **Keep the other results.** If the evidence is insufficient or
   conflicting and no fallback applies, leave only the affected results unavailable.

For example, with sales of 100, reported gross profit of 40 and cost of 59,
gross margin is 40%. Without the reported gross profit, it is 41%.

## Available fields

Use the fiscal start and end dates for income and cash flows, and the closing
date for balances. Apply the filing's sign and scale. Monetary fields use USD,
per-share amounts use USD per share and share counts use shares. Ratios and
growth rates are decimal fractions.

`read_filing` returns the fields it recognizes in `filing.facts`. You can also
supply a dictionary to `calculate_metrics`. Some inputs, such as a closing
price or a share conversion, must come from the caller.

| Group | Input fields |
| --- | --- |
| Income | `revenue`, `net_interest_income`, `noninterest_income`, `cost_of_revenue`, `product_cost`, `service_cost`, `gross_profit`, `operating_income`, `operating_expenses`, `costs_and_expenses`, `parent_net_income` |
| Operating expense breakdown | `selling_general_administrative`, `research_and_development`, `acquired_research`, `restructuring_and_impairment`, `operating_amortization` |
| Per share | `basic_eps`, `diluted_eps`, `basic_shares`, `diluted_shares` |
| Dividends | `common_income`, `common_dividends_paid`, `common_dividends_with_equivalents`, `dividends_paid`, `ordinary_dividends_paid`, `preferred_dividends_paid`, `preferred_income_claim`, `preferred_dividends`, `common_dividends_declared`, `common_cash_dividends_declared`, `dividend_per_share`, `declared_dividend_per_share` |
| Equity | `common_shares`, `issued_shares`, `treasury_shares`, `preferred_equity`, `noncontrolling_equity`, `goodwill`, `other_intangibles`, `finite_intangibles`, `indefinite_intangibles`, `crypto_assets`, `licenses`, `trademarks`, `residual_intangibles` |
| Balance sheet | `total_assets`, `current_assets`, `cash_and_equivalents`, `cash_including_restricted`, `restricted_cash`, `total_liabilities`, `current_liabilities`, `parent_equity`, `consolidated_equity` |
| Earnings | `pretax_income`, `pretax_before_affiliates`, `equity_method_income`, `statutory_tax_rate`, `national_tax_rate`, `continuing_income`, `consolidated_net_income`, `noncontrolling_income`, `income_tax`, `interest_income_expense_net`, `interest_expense`, `operating_interest_expense`, `interest_income`, `investment_income` |
| D&A | `cash_flow_da`, `income_da`, `note_da`, `da_excluding_intangible_amortization`, `depreciation`, `finance_lease_depreciation`, `intangible_amortization`, `software_amortization`, `other_amortization` |
| Borrowings | `debt_current`, `additional_current_debt`, `short_term_borrowings`, `short_term_bank_loans`, `other_short_term_borrowings`, `commercial_paper`, `current_maturities`, `debt_noncurrent`, `additional_noncurrent_debt`, `long_term_borrowings`, `total_borrowings` |
| Borrowing components | `secured_debt`, `unsecured_notes`, `drawn_credit` |
| Debt including leases | `total_debt`, `unclassified_borrowings`, `debt_and_leases`, `current_maturities_with_leases`, `noncurrent_debt_with_leases`, `combined_current`, `combined_noncurrent` |
| Finance leases | `finance_leases`, `current_finance_leases`, `noncurrent_finance_leases`, `other_current_leases`, `other_noncurrent_leases` |
| Cash flow | `operating_cash_flow`, `continuing_operating_cash_flow`, `discontinued_operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow`, `exchange_rate_effect`, `ppe_purchases`, `productive_asset_purchases` |
| Capital spending components | `utility_plant`, `nonutility_plant`, `property_purchases`, `capital_improvements`, `property_deposits`, `construction_in_progress` |
| Other disclosures | `stock_split_ratio`, `closing_price` |

For multiple share classes, supply `converted_common_shares` on a common
conversion basis or `pooled_common_shares` for book value alone. A pooled
count cannot establish a common share price.

## Calculated metrics

The formulas below apply when a matching value is unavailable. Use the same
period and scope for each ratio. A zero denominator makes the ratio undefined.

### Sales and margins

Use total revenue or net sales. A component such as product sales represents
the total only if it covers the entire business. When total cost of revenue
is missing, add product and service costs only if the corresponding sales
account for total revenue at the precision shown.

For banks, use reported net revenue on the requested accounting basis, even
when the components appear in a different table. If the only total is on a
different basis, use a disclosed adjustment or add operating net interest
income and noninterest income. Do not add operating interest back to earnings.

| Metric | Calculation |
| --- | --- |
| `gross_profit` | Revenue less cost of revenue |
| `operating_income` | Gross profit less operating expenses, including each expense or credit once |
| `parent_net_income` | Consolidated net income less signed income attributable to noncontrolling interests |
| `gross_margin` | Gross profit divided by revenue |
| `operating_margin` | Operating income divided by revenue |
| `net_margin` | Parent net income divided by revenue |
| `ebitda_margin` | EBITDA divided by revenue |
| `free_cash_flow_margin` | Free cash flow divided by revenue |

When no operating subtotal or total expense is available, use the operating
expenses listed on the income statement. The reader includes the breakdown
only if gross profit less those expenses agrees with pretax income after
removing the statement's nonoperating items at the precision shown. Count
interest separately only when the statement lists it separately. If you
supply a dictionary, provide a complete breakdown or the expense total.

### EBIT and EBITDA

- **`ebit`** adds net financing interest expense to pretax income. If pretax
  income is missing, add income tax expense to continuing income, using
  consolidated net income when no separate continuing amount is available.
  If neither route is available, a subtotal before tax and equity-method
  earnings needs the signed affiliate income or loss on the same basis.
  For a company with a financing business, use the interest on company
  debt that excludes the financing operation's costs.
- Use net interest expense directly or subtract interest income from gross
  expense. When filings switch between these presentations, put both periods
  on a net basis before subtracting. This requires both parts of the split.
  For a single period, use gross expense alone if interest income cannot be
  isolated. This can overstate EBIT. Mixed investment income does not qualify.
- **`depreciation_and_amortization`** uses combined D&A or the sum of
  non-overlapping components. Use the notes to separate amortization from
  unrelated charges when the breakdown reconciles. If amortization remains
  unavailable, use depreciation alone. This can understate EBITDA.
- **`ebitda`** adds D&A to EBIT. If EBIT is unavailable, add operating D&A
  to operating income. This excludes nonoperating earnings. An issuer's
  adjusted EBITDA qualifies only if its definition matches the requested measure.

### Cash flow and liquidity

| Metric | Calculation |
| --- | --- |
| `free_cash_flow` | Operating cash flow less the magnitude of cash capital expenditures |
| `working_capital` | Current assets less current liabilities |
| `current_ratio` | Current assets divided by current liabilities |
| `cash_ratio` | Unrestricted cash and equivalents divided by current liabilities |

When the statement splits operating cash flow between continuing and
discontinued operations, add the two signed amounts. Both must be present.
For this calculation, supply total CapEx for the same period and scope to
get free cash flow. Capital spending for continuing operations alone may
exclude spending by the discontinued business.

Use a supplied CapEx amount for the same period when requested. Otherwise use
cash purchases of productive assets, then purchases of property, plant and
equipment. Use a complete breakdown if the total is missing. Count overlapping
totals once. Exclude acquisitions of businesses and noncash additions.
Negative free cash flow is valid.

If a company starts reporting exchange-rate effects separately, use the
revised cash-flow categories together. A later interim comparison can
complete the year when the changes in the three categories offset the
new exchange-rate line. Keep unaffected categories available.

### Debt and leverage

Use a matching total before combining components. Count each borrowing,
current maturity and finance lease once. Exclude operating leases, undrawn
credit and customer deposits. A borrowing already in a subtotal stays there.
Use carrying amounts after discounts and issuance costs. Include separately
presented securitized debt in the corresponding maturity. A guarantee or
principal repayment schedule alone does not establish total debt.
Combine secured debt, unsecured notes and drawn credit
only when the balance sheet presents them separately. Debt cannot exceed
liabilities for the same issuer, date and scope.

| Metric | Calculation |
| --- | --- |
| `current_debt` | Short-term borrowings and amounts due within a year |
| `long_term_debt` | Noncurrent borrowings including applicable finance leases |
| `total_debt` | Current debt plus long-term debt |
| `net_debt` | Total debt less unrestricted cash and equivalents |
| `debt_to_equity` | Total debt divided by parent equity |
| `debt_to_assets` | Total debt divided by total assets |
| `debt_to_ebitda` | Closing debt divided by positive full-year or trailing twelve-month EBITDA |

An unsplit total remains useful without a maturity breakdown. If only
noncurrent debt is available, use it for total debt. Include known current
debt. Missing both amounts does not imply zero debt. Negative net debt means
net cash. For a cash total that includes restricted cash, deduct the
restricted amount once.

### Returns

Use average opening and closing balances for the period. Keep earnings and
equity on the same ownership basis.

- **`return_on_assets`** divides consolidated income by average assets.
  If necessary, add signed noncontrolling income to parent income. Use
  parent income alone when group income cannot be determined.
- **`return_on_equity`** divides parent income by average parent equity.
  If the pair is unavailable, use consolidated income and average consolidated
  equity. A nonpositive average equity balance makes this return undefined.
- **`return_on_invested_capital`** divides operating income multiplied by
  one minus the tax rate by positive invested capital.

#### Return on invested capital

Use the first available tax rate in this order.

1. Effective rate from income tax expense divided by positive pretax income.
2. Reported statutory rate.
3. Median valid historical effective rate for the issuer from available filings.
4. The general federal or national corporate rate for that tax domicile and
   reporting year. Supply `national_tax_rate` in `current.facts` to `returns()`.
   MarketLayers does not look up tax rates.

Use rates from 0% through 100%. Use consolidated equity when available,
otherwise parent equity. Average debt plus equity less cash at the two dates.
If cash is missing at either date, average debt plus equity without deducting
cash at either date.

Look for opening capital in the current filing first. If necessary, use at
most the preceding annual filing. If opening capital remains unavailable,
use closing debt plus equity.

### Tangible book value

Use closing common shares for book value and market capitalization. If the
closing count is missing, subtract treasury shares from issued shares.
Use counts stated net of repurchases as they stand. An equity column
for common stock alone can show gross shares when treasury stock is separate.
Use a disclosed conversion for share classes with different rights. Classes
with equal economic participation can share a book value calculation even
when their prices differ. Weighted-average shares belong to EPS calculations.

| Metric | Calculation |
| --- | --- |
| `tangible_book_value` | Parent equity less preferred equity, goodwill and other net intangibles |
| `tangible_book_value_per_share` | Tangible book value divided by closing common shares |
| `market_cap` | Closing price times corresponding closing common shares |
| `enterprise_value` | Market capitalization plus net debt, preferred equity and noncontrolling equity |

Derive parent equity from consolidated equity less noncontrolling equity
when needed. Deduct each claim or intangible once. Use a disclosed net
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
revisions. If a later note revises assets without accompanying liabilities
or equity, keep the earlier balance sheet's paired assets and liabilities.
For an as-of result, use only reports available by that date.
A change in presentation matters when it changes what the amount includes.
Keep the more precise figure when a later filing uses coarser units and
the difference is less than one of those units. For example, keep $32.6
million when the next filing shows $33 million rounded to whole millions.
This can mask a small revision. A change at the same precision counts as a revision.

Use comparisons in the filing first. Retrieve another filing only when the
calculation needs historical inputs, never solely to improve precision.
Reuse parsed inputs across requests. Local filings require no network access.

### Standalone quarters

Use a reported quarter first. Otherwise subtract compatible cumulative
amounts from the same fiscal year, using the company's actual fiscal dates,
including 52- and 53-week years.

| Quarter | Calculation for additive amounts |
| --- | --- |
| Q1 | First quarter as filed |
| Q2 | First half less Q1 |
| Q3 | First nine months less first half |
| Q4 | Full year less first nine months |

If the company revises only one of the two cumulative amounts, keep the
last standalone quarter based on a comparable pair. The four quarters can
then differ from the revised annual total. Never combine amounts from
different accounting bases in a quarter or a trailing year.

Use closing balances directly. Recalculate ratios from quarterly amounts.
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

Use the full year at fiscal year-end. Otherwise sum four consecutive quarters
or add current year-to-date results to the preceding fiscal year and subtract
the comparable prior year-to-date amount. Use compatible presentations for
each measure. Keep closing balances, recalculate ratios and exclude EPS and
weighted-average shares from additive totals.
