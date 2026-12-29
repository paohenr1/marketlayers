# Financial methodology

## Which inputs does each metric use?

See [reported fields](#available-fields) and [calculated metrics](#calculated-metrics) for current support.
The sections below explain when to use an alternative or an estimate.

| Result | Inputs |
| --- | --- |
| Gross margin | Revenue and cost of revenue |
| Net income and equity | Earnings and equity for the same ownership group |
| EBIT | Pretax income and net interest expense |
| EBITDA | EBIT and depreciation and amortization (D&A) |
| Free cash flow | Operating cash flow and capital expenditures (CapEx) |
| Total debt | Reported debt or non-overlapping borrowings and finance leases |
| Net debt | Total debt less cash and cash equivalents |
| Working capital and current ratio | Current assets and current liabilities |
| Operating, net, EBITDA and free cash flow margins | The corresponding income or cash flow amount and revenue for the same period |
| Debt ratios | Total debt and the relevant equity, assets or EBITDA |
| Return on assets or equity | Period earnings and the corresponding average balance |
| Return on invested capital | Operating income, tax rate, debt, equity and cash |
| Tangible book value per share | Common equity, goodwill, other intangibles and period-end common shares |
| Dividend payout ratio | Common dividends and income available to common shareholders |
| Standalone quarters and trailing totals | Directly reported amounts or consecutive fiscal periods on the same basis |
| Growth | Comparable current and prior amounts |
| Market capitalization and enterprise value | Share price and shares outstanding on the valuation date, plus debt, cash and other ownership claims for enterprise value |

For example, a change in capital expenditures affects free cash flow and its
margin. It leaves operating cash flow unchanged. A missing share price prevents
market valuation but does not affect any of those three figures.

## Available fields

`filing.facts` and the result of `read_facts` are dictionaries of decimal values. Monetary amounts use USD. EPS uses USD per share and weighted-average counts use shares. Income and cash flow
must cover the exact date range. Balance sheet amounts use the closing date only.

| Statement | Keys |
| --- | --- |
| Income | `revenue`, `cost_of_revenue`, `gross_profit`, `operating_income`, `parent_net_income` |
| Per share | `basic_eps`, `diluted_eps`, `basic_shares`, `diluted_shares` |
| Dividends | `common_income`, `common_dividends_paid`, `common_dividends_with_equivalents`, `dividends_paid`, `ordinary_dividends_paid`, `preferred_dividends_paid`, `preferred_income_claim`, `preferred_dividends`, `common_dividends_declared`, `common_cash_dividends_declared`, `dividend_per_share`, `declared_dividend_per_share` |
| Equity | `common_shares`, `issued_shares`, `treasury_shares`, `preferred_equity`, `noncontrolling_equity`, `goodwill`, `other_intangibles`, `finite_intangibles`, `indefinite_intangibles`, `crypto_assets`, `licenses`, `trademarks`, `residual_intangibles` |
| Balance sheet | `total_assets`, `current_assets`, `cash_and_equivalents`, `cash_including_restricted`, `restricted_cash`, `total_liabilities`, `current_liabilities`, `parent_equity`, `consolidated_equity` |
| Earnings | `pretax_income`, `pretax_before_affiliates`, `statutory_tax_rate`, `continuing_income`, `consolidated_net_income`, `noncontrolling_income`, `income_tax`, `interest_income_expense_net`, `interest_expense`, `operating_interest_expense`, `interest_income`, `investment_income` |
| D&A | `cash_flow_da`, `income_da`, `note_da`, `depreciation`, `finance_lease_depreciation`, `intangible_amortization` |
| Borrowings | `debt_current`, `short_term_borrowings`, `short_term_bank_loans`, `commercial_paper`, `current_maturities`, `debt_noncurrent`, `additional_noncurrent_debt`, `long_term_borrowings` |
| Debt including leases | `debt_and_leases`, `current_maturities_with_leases`, `noncurrent_debt_with_leases`, `combined_current`, `combined_noncurrent` |
| Finance leases | `finance_leases`, `current_finance_leases`, `noncurrent_finance_leases`, `other_current_leases`, `other_noncurrent_leases` |
| Cash flow | `operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow`, `ppe_purchases`, `productive_asset_purchases` |
| Capital spending components | `utility_plant`, `nonutility_plant`, `property_purchases`, `capital_improvements`, `property_deposits`, `construction_in_progress` |

For EPS and weighted-average shares, the reader prefers facts without a
share class. A class-specific amount can fill a gap when the cover identifies
a single matching class of listed common stock. Never sum per-share amounts
across classes.

`read_filing(document, quarter=True)` selects a single reported period of
12 to 16 weeks ending on the cover date. The reader requires a quarterly
earnings, sales or operating cash flow figure. It keeps the closing balances
and omits amounts reported only for a longer period. The default call reads
the full cover period.

Missing facts are omitted. Use `filing.facts.get("total_liabilities")` if the filing
might lack that total. Cash flows retain their XBRL signs. `ppe_purchases` is
the tagged payment for property, plant and equipment. A company may use a
broader definition of capital expenditures.

For sales alone, `read_sales` takes the same arguments as `read_facts` and requires both
`revenue` and `cost_of_revenue`. The readers raise `ValueError` for conflicting
amounts in the requested fields.

The readers accept plain numbers and dot-decimal formats from the 2015,
2020 and 2022 Inline XBRL registries. A legacy `zerodash` must display a dash. An explicit fixed-zero tag must also
display a zero, a dash or a supported word for zero. For the SEC
[`numwordsen` transformation](https://www.sec.gov/files/info/edgar/specifications/edgarfm-vol2-v58.pdf#page=194),
the reader accepts only "no" and "none" as zero. For repeated amounts from one concept,
use the most precise figure when all reported rounding intervals overlap.
A midpoint can round in either direction. Facts with equal precision must agree.

In joint filings, the cover identifies the primary registrant. The reader
excludes other legal entities. It uses segment debt only when the same
segments reconcile both current and total liabilities. A separate short-term
facility can belong to a subset of those segments when the totals still agree. A row labeled total
revenue takes precedence over a narrower customer contract amount. Use the
combined utility and nonutility revenue when reported. Use customer revenue
tagged as including assessed tax only when no preferred revenue is available.
The debt calculation uses two custom totals only when standard components confirm both.

To select a different period reported in the same filing, pass
the CIK and exact dates to `read_facts(document, cik=..., start=..., end=...)`.
Use ten digits for the CIK and `YYYY-MM-DD` for dates.

If an annual report shares its primary filing's contexts and units, pass its
original bytes as `annual_report` to `read_filing`, `read_facts` or `read_sales`.
Supply both documents from
the same filing. The reader checks that the primary links to the report title
with a `.htm` extension and that numeric facts reference the primary's resources.

`read_filing` raises `ValueError` if the cover lacks a matching CIK and report
date, contains conflicting periods, or uses an unsupported date format.
You can still use `read_facts` when you know the issuer and dates.

## Calculated metrics

Pass one filing's facts to `calculate_metrics(filing.facts)`. The returned
dictionary contains calculated values only. Amounts use the input currency
and scale. Ratios are decimal fractions. Missing inputs and zero denominators
omit only the affected results.

| Key | Calculation |
| --- | --- |
| `gross_margin` | Reported gross profit divided by revenue, otherwise use revenue less cost of revenue as gross profit |
| `operating_margin` | Operating income divided by revenue |
| `net_margin` | Net income attributable to the parent divided by revenue |
| `working_capital` | Current assets less current liabilities |
| `current_ratio` | Current assets divided by current liabilities |
| `cash_ratio` | Cash and cash equivalents divided by current liabilities |
| `free_cash_flow` | Operating cash flow less the absolute amount of capital expenditures |
| `free_cash_flow_margin` | Free cash flow divided by revenue |
| `ebit` | Pretax income plus interest expense less interest income |
| `depreciation_and_amortization` | Combined D&A or the sum of its components |
| `ebitda` | EBIT plus D&A, with an operating income fallback |
| `ebitda_margin` | EBITDA divided by revenue |
| `dividend_payout_ratio` | Common dividends divided by positive earnings available to common shareholders |
| `tangible_book_value` | Common equity less goodwill and other intangible assets |
| `tangible_book_value_per_share` | Tangible book value divided by closing common shares |
| `market_cap` | Closing price times closing common shares |
| `enterprise_value` | Market capitalization plus net debt, preferred equity and noncontrolling equity |

Use `calculate_metrics(filing.facts, capex=amount)` to supply a same-period
CapEx amount in the same units. Otherwise the calculation prefers cash
purchases of productive assets, then purchases of property, plant and equipment.
It never adds those overlapping totals. Without either total, the investing
statement can supply utility plus nonutility plant expenditures or commercial
property purchases plus improvements and acquisition deposits.
For separately presented non-acquisition spending, add cash paid for construction
in progress and capital improvements. Exclude separately reported acquisition
payments net of cash acquired and capitalized interest from this subtotal.
All components must appear together. Exclude business acquisitions, securities
and noncash additions.

For financial institutions, prefer the income statement's net revenue.
When the statement reports both gross and net revenue, their difference must
match operating interest expense. Without a reported total, add operating net
interest income and noninterest income. Avoid adding interest back to earnings
when it is part of operating revenue.

When the cash flow statement separates continuing and discontinued operations,
the calculation sums both amounts for each activity. A reported zero counts.
An absent component leaves that total unavailable. For EPS, a continuing
operations tag can supply basic or diluted net EPS only when the net income
statement presents it as the total, without a separate discontinued result.
If an EPS tag multiplies a displayed amount by a positive power of ten,
check it against parent earnings divided by the corresponding weighted shares.
Keep the printed or scaled value that reconciles at the displayed precision.
If common earnings differ from parent earnings, preferred claims are present, or neither amount reconciles, omit that EPS figure.

For calculation assumptions, check `metrics.estimates` on the dictionary returned
by `metrics = calculate_metrics(filing.facts)`. It maps estimated metric names
to their reasons. For example, `metrics.estimates.get("ebitda")` returns
`"operating income basis"` when operating income replaces EBIT and D&A is
available. An ordinary dictionary copy drops these labels.

### Debt and leverage

| Key | Calculation |
| --- | --- |
| `current_debt` | Current debt subtotal or short-term borrowings plus current maturities, including applicable finance leases |
| `long_term_debt` | Noncurrent borrowings including applicable finance leases |
| `total_debt` | Current plus long-term debt, or reconciled borrowings plus separately reported finance leases |
| `net_debt` | Total debt less cash and cash equivalents |
| `debt_to_equity` | Total debt divided by equity attributable to the parent |
| `debt_to_assets` | Total debt divided by total assets |
| `debt_to_ebitda` | Closing total debt divided by positive full-year EBITDA |

Pass the dated filing to `calculate_metrics(annual)` or use
`calculate_metrics(trailing_year(prior, annual, current))`. A bare facts
dictionary supplies no dates, so the reader cannot confirm the 364 to 371 days
required for this multiple. An estimated debt or EBITDA input makes the
multiple an estimate.

Prefer a direct cash and equivalents amount. A broader cash tag can supply
it when the balance sheet labels the row as cash and equivalents alone and
there is no conflicting restricted amount. When the filing combines cash with
restricted cash or bank deposits, subtract separately identified restrictions
once. The resulting cash ratio and net debt are estimates.

Use short-term bank loans and outstanding commercial paper only when the
short-term subtotal is absent. Exclude borrowing limits. When long-term debt
includes current maturities, split out the amount due within a year only if
the maturity schedule reconciles to the same carrying total. A rounded repeat disclosure can confirm a more precise
debt amount. Conflicting amounts raise `ValueError`.

Use the reported current debt subtotal when the borrowing note explicitly
includes current maturities. Include a separate noncurrent borrowing line when it is on the same balance
sheet and the combined amount plus current maturities reconciles to the
debt schedule. A reconciled debt schedule that already includes
leases takes precedence over a separately rounded lease breakdown. Check
debt against total liabilities and each maturity class against its matching
liabilities when available. A conflict excludes debt and related ratios.

On a classified balance sheet, a general debt tag can supply noncurrent debt
when its label identifies debt and its row follows the current-liability
subtotal and precedes the closing liability total. A split between secured
and other debt must also reconcile to the borrowing schedule. A note alone
does not establish where the amount belongs on the balance sheet.

An unclassified balance sheet can support total debt without a maturity split.
`unclassified_borrowings` is the borrowing total after all liability rows
reconcile. It includes finance leases once, either within a combined debt
amount or as a separate component verified against the lease note.
Count secured repurchase funding, securities lending, bank advances and
beneficial interests issued by consolidated entities as borrowings.
Exclude customer deposits, client payables, derivatives and trading liabilities.
When the statement shows `deposits` without a current liability subtotal,
require this reconciliation before using a debt total. Omit the maturity split.

Count finance leases once. Use paired current and noncurrent rows in one
table to determine whether the lease obligations sit in debt or in other
liabilities. Check the components against the lease total when reported.
A debt schedule can also reconcile principal, discounts, leases and both
maturities. When principal less discounts and current notes already explains
the noncurrent balance, use the lease table to locate separate obligations.
A combined schedule can include both a current note and a current lease
portion. Deduct the disclosed debt discount before checking that split.
For custom current and noncurrent totals, check each against the corresponding
debt and lease amounts. Exclude operating leases. If the split is ambiguous,
debt calculations can be unavailable.

When only noncurrent debt is available, `metrics.estimates` flags total debt
and related measures that assume zero current debt. Missing both amounts does not imply
zero debt. A negative net debt value indicates net cash.

Debt to equity uses the same parent equity as tangible book before
deductions. If the parent subtotal is absent, subtract noncontrolling
equity from consolidated equity. An unavailable noncontrolling amount
is assumed zero and the ratio is marked as an estimate. Zero parent
equity makes the ratio undefined. Negative equity
produces a negative ratio, which does not imply low leverage.

### Gross margin from sales and cost

Prefer reported gross profit. Otherwise subtract cost of revenue from sales.
When a filing splits both sales and costs between products and services,
the reader adds the two costs if the sales reconcile to total revenue in
the same period. It skips incomplete splits and costs explicitly excluding
depreciation. Divide gross profit by revenue. Enter cost as a positive expense.
Use the same period, currency and units for both amounts. The result is a decimal
fraction. Zero revenue raises `ValueError`.

For example, [Apple's 2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm)
reports net sales of $391,035 million and cost of sales of $210,352 million.
The calculation `(391035 - 210352) / 391035` gives **46.2%** to one decimal place.

### Income attributable to the parent

When the filing omits parent income but reports both consolidated income and
the noncontrolling share, `calculate_metrics` returns their difference as
`parent_net_income`. A loss attributable to noncontrolling interests increases
the parent amount. Net margin uses this result when direct parent income is absent.

### Operating income

Prefer reported operating income. When it is absent, `calculate_metrics`
can return calculated `operating_income`. Start with gross profit or sales
less cost of revenue. Deduct selling, general and administrative costs,
research, restructuring, amortization and asset losses identified in the
pretax income table. An extension expense needs a matching row caption.

Reconcile the result to pretax income using the signed nonoperating rows.
When a reported total expense includes the nonoperating amount, require
sales less that total to equal pretax income. Use the subtotal if rounded
components differ by at most one displayed unit and the subtotal, pretax
amount and nonoperating row use the same rounded precision. Do not add
interest from a note again. Operating margin, growth and return on invested
capital use this result when available.

### EBIT and EBITDA

Start with reported pretax income. If absent, add income tax expense to
consolidated income from continuing operations. This keeps discontinued
gains or losses out of EBIT and the effective tax rate. Use consolidated
net income when the filing supplies no separate continuing amount.
Add net interest expense (interest expense less interest income) and depreciation
and amortization (D&A). Net interest can be negative. For the nonoperating net
interest tag, require a row labeled as net interest. Some filings use this tag
for interest income alone.

A borrowing-specific tag can represent the whole expense when the income
statement labels it simply "Interest expense" and shows both tax and
consolidated earnings. Use a loan and fee income tag as the offset only
when the same statement labels it "Interest income" and gives a matching
borrowing expense. Keep mixed fee income and instrument-specific amounts
out of this calculation.

Treat an explicit net interest expense row as a deduction. Ignore a positive
net income tag on that row if it contradicts the expense label. A broader
or narrower income tag qualifies as interest income when the table labels
both interest rows unambiguously and they reconcile operating income to
pretax income or explain the financing subtotal with other financial items.

A note can supply interest income separately when its other-income or
expense total matches the statement's concept, period and amount. Require
an interest income row and reconcile the signed components to the total.
Allow a difference of one displayed unit when all amounts have the same
rounded precision and interest income exceeds that unit. Use this offset
against the statement expense only. Do not add segment financing costs or
lease receivable income a second time.

Convert separately reported interest income and expense to net interest
before comparing periods with different presentations.

Keep operating interest expense separate. This includes a general interest
expense row between revenue and total costs and expenses on a statement
without an operating profit subtotal. Adding it back alone can leave
financing income in revenue and overstate EBIT.

If only gross interest expense is available, use it when there is no evidence
of material omitted interest income. If interest is unavailable, use operating
income plus operating D&A as an operating EBITDA estimate. This excludes
nonoperating earnings. Keep company-reported adjusted EBITDA distinct.

### Depreciation and amortization

Prefer a combined cash flow statement amount, then a combined income statement
amount, then the sum of separate, non-overlapping components, then a consolidated
total in the notes. If only depreciation is available, use it as an estimate.
This can understate D&A and EBITDA. Exclude unrelated charges such as impairment
when separable. A combined charge with inseparable impairment cannot serve as D&A.

The reader uses the table's operating cash flow or operating income row to
identify the statement. A tag that can include depletion or accretion needs a D&A caption
that excludes both.

When the cash flow statement shows depreciation and a combined amortization
row for intangible assets and product certification costs, add those two
rows once. The narrower income statement charge omits the product costs.
A segment table can supply consolidated D&A when its heading identifies
the measure and its total has a company-wide context.

Add finance lease depreciation to the component sum only when the note lists
it separately from depreciation and intangible amortization. All five rows,
including depletion and accretion, must reconcile to the same total. Allow
one displayed unit of rounding when the rows share a reporting precision
and the lease amount exceeds that unit. The calculation excludes depletion
and accretion even if the issuer includes them in its own EBITDA.

If a table combines D&A with impairment, accept the amortization of software
and other identified intangible assets when those two amounts and
depreciation fully explain the total. Otherwise keep the depreciation-only
estimate when available.

A mixed investment income and other items row rules out the gross interest
expense fallback. It can include interest income without isolating it.
Use operating EBITDA when available.

## Calculation choices

Each metric returns one value per fiscal period. Use the latest comparable figures
available for that period, including revisions. Historical results can therefore
change when a company files a later report.

The methods below list choices in order of preference among available inputs.
A reported value comes from the filing. A calculated value combines compatible
inputs. An estimate uses a proxy or assumption. If no method applies, the result
is unavailable. A change in method can affect comparisons across periods.

### 1. Broader capital expenditure extraction

Prefer the company's explicit capital expenditure (CapEx) measure, including
management adjustments. Otherwise use cash purchases of productive assets,
including software, intangibles and associated deposits. Exclude business
acquisitions, securities and noncash additions from this fallback.

Free cash flow equals operating cash flow minus the absolute amount of CapEx.
Management adjustments can make this result differ from cash spent on equipment
alone. Negative free cash flow is valid.

### 2. Net income and equity

Prefer amounts attributable to the parent, then consolidated amounts, then
amounts attributable to common shareholders. Match ownership when combining
income and equity. For per-share calculations, prefer earnings or equity
attributable to common shareholders.

### Company history

Pass one issuer's primary documents to `Company` as an iterable of bytes.
When an annual report uses the primary's contexts, pass
`(primary_bytes, annual_report_bytes)` as one item. Supply a single version
of each filing. Identical results for the same date collapse to one.
Conflicting versions raise an error. A cover-only amendment cannot supply
a replacement statement.

`annual()`, `quarterly()` and `trailing()` return tuples of `Period` values
in date order. A reported quarter can contribute sales or EPS even without a
preceding cash flow statement. The reader uses fourth-quarter figures from
the annual filing when available. Calculating other fourth-quarter flows
requires the corresponding nine-month statement.

A later report may revise the allocation between quarters. For each amount,
the reader checks that the two presentations of the fiscal year agree within
rounding. It then uses the later reported quarter or a matching pair of
cumulative comparisons. This keeps a change in classification out of the
fourth-quarter difference. If the later report rounds more coarsely, the
original keeps its precision when the difference is within one unit of the
later presentation. Closing balances stay with their original filing.

Trailing totals use a prior annual filing or an annual comparative column
and the matching year-to-date periods.
The interim filing's opening assets and discontinued operations help match the
annual presentation. If a comparative amount changed beyond rounding, the
calculation needs a compatible annual comparison for that amount. The reader
omits a trailing window when neither annual presentation matches. If both
match and the earlier interim filing is missing, only annual amounts that
agree across both presentations are used.

A later annual filing can therefore fill a gap in an earlier trailing series.
For a point-in-time calculation, supply only filings available on that date.

### 3. Standalone quarters

Call `standalone_quarter(current, previous, reported=reported)` with cumulative
`Filing` values for the same issuer and fiscal year. Supply comparable inputs.
The optional `reported` argument takes the result of `read_filing(document,
quarter=True)`. The function checks dates and issuer. It cannot detect an
undisclosed change in classification.

Use `quarter.facts` with `calculate_metrics`. The keys in `quarter.calculated`
identify derived amounts. Check `quarter.estimates` for cumulative EPS
differences. The calculation never subtracts average shares or balances.
Quarterly deposits can decline as earlier deposits settle.

Use a directly reported quarter first. For additive figures such as sales or
cash flow, subtract the preceding cumulative total in the same fiscal year.

| Quarter | Calculation |
| --- | --- |
| Q1 | First quarter as filed |
| Q2 | First half less Q1 |
| Q3 | First nine months less first half |
| Q4 | Full year less first nine months |

Use the company's fiscal dates, including 52- and 53-week years. Compare amounts
on the same accounting basis. Use period-end balances directly and recalculate
ratios from quarterly inputs.

Reported quarterly EPS takes precedence. When only cumulative EPS is
available, the reader estimates each quarter by subtracting the earlier EPS
of the same type. Changes in dilution can affect the result.

A split can put those amounts on different share bases. The reader considers
a single unitless `stock_split_ratio` reported for the issuer within the
period. It compares the available basic and diluted weighted-average share
counts before using that ratio. If only the adjusted counts fit, it divides
the earlier EPS by the ratio before subtraction and rounds the estimate to
the later filing's precision. If both bases fit, or neither does, the estimate
is unavailable. An increase in shares alone cannot establish a split.

For example, annual diluted EPS of $2.53 after a ten-for-one split and
nine-month EPS of $19.67 before the split give an estimated $0.56 for Q4.
The adjustment applies to the calculation. Earlier filings retain their
reported share basis.

### Returns

Use `current, opening = read_with_opening(document)`, then
`returns(current, opening)`. The opening balance sheet must belong to the
same issuer and end one day before the period starts. If that balance sheet
is missing, supply a matching earlier filing. Results cover the stated
period without annualizing interim income.

For consolidated returns, use reported group income when available.
Otherwise add the signed noncontrolling share of earnings to parent income.
A loss attributed to noncontrolling interests reduces the group total.

- `return_on_assets` divides consolidated income by average total assets.
  Parent income is an estimate when group income is unavailable.
- `return_on_equity` divides parent income by average parent equity. If the
  pair is unavailable, use group income and average consolidated equity.
  A zero or negative average balance makes the return unavailable. A loss
  divided by negative equity would otherwise appear profitable.
- `return_on_invested_capital` estimates the return on capital used in operations.

#### Return on invested capital

Divide net operating profit after tax by invested capital. Estimate after-tax
operating profit as operating income multiplied by one minus the tax rate.
Use tax expense divided by positive pretax income, before equity-method
earnings when the filing presents them after tax. Accept rates from zero to
100%. For a loss, tax benefit or rate above 100%, prefer the reported
statutory rate. Otherwise pass `history=[prior]` to use the median of
valid earlier rates for the same issuer. No default tax rate is assumed.

Use consolidated equity where available and otherwise parent equity.
The estimate label identifies the tax rate source and capital method.

Use the first available capital measure in this order.

1. Average opening and closing debt plus equity less cash, calculated at each date.
2. Average opening and closing debt plus equity, without deducting cash.
3. Closing debt plus equity, without deducting cash.

A loss can produce a negative return. Zero or negative invested capital makes
the return unavailable.

### Market valuation

Pass the USD closing price for the same company, class and period end to
`calculate_metrics(filing, closing_price=Decimal("25.50"))`. This overrides
any closing price in the filing. The library makes no market data requests.

For a single listed class, the reader can use a tagged `closing_price` that
names that class. If a conversion table reconciles all classes to the
reported total, `converted_common_shares` sums the common classes on the
listed basis. This produces an estimated market cap. Preferred shares stay
outside that count. Without a conversion table, use matching period-end
common shares. Never substitute weighted-average shares.

Enterprise value requires net debt. It is an estimate because it uses
carrying amounts for preferred and noncontrolling equity and assumes zero
for missing claims. Missing cash prevents this calculation but leaves
market capitalization available.

### Tangible book value

Prefer reported tangible common book value. Otherwise deduct preferred equity,
goodwill and other net intangibles from parent equity. If only consolidated
equity is available, first deduct noncontrolling equity. Skip deductions already
reflected in the starting amount. Treat undisclosed deductions as zero for this
estimate, which can overstate tangible book value. Divide by period-end common
shares outstanding for the per-share figure. If the filing omits the total,
subtract treasury shares from issued shares at the same date. When the filing
reconciles common classes to the listed class, use those converted common
shares and mark the per-share figure as estimated.

Without a conversion table, estimate equal participation only when the
listed class and the other common classes have matching closing and earnings
records. The class averages must reconcile to one basic share denominator,
or the classes must report equal basic EPS and equal positive dividends per
share for a matching period. Conflicting distributions prevent pooling.
Use the sum of the closing counts (`pooled_common_shares`) only for book
value per share. A common dividend does not establish a common market price.
Weighted-average
shares used for EPS do not represent closing shares.

Use net intangibles before adding individual components. For example, deduct
crypto assets at fair value only when reconstructing intangible assets without
a reported net or indefinite-lived total. Negative book values are valid.

### Dividend payout ratio

The `dividend_payout_ratio` is common dividends paid divided by positive
earnings available to common shareholders. It can exceed 100%. A loss or
zero earnings leaves the ratio undefined.

Prefer cash paid to common shareholders, including dividend equivalents.
Keep the narrower common payment separate when both are reported.
Quarterly differences use the same payment basis at both dates.
Subtract preferred payments only from combined payments. For earnings, prefer
reported common income, then parent income less preferred claims, then a
consolidated estimate. Preferred claims and cash payments can differ.
Using claims to approximate cash paid or retaining an unsplit amount when
preferred equity is present makes the payout an estimate.

If payments are unavailable, estimate the ratio from common dividends declared
or divide dividends per share by positive diluted EPS. The reader can sum
consecutive quarterly declarations covering the exact period in
`summed_dividend_per_share`. It sets `estimated_common_dividends_paid` to zero
only when both the cash flow and equity statements cover the period and
indicate no common distribution. A cumulative statement pair ending on the
quarter date can support the same zero estimate for the quarter. Evidence
of a common payment anywhere in that cumulative period rules out this
shortcut. Both fallbacks appear in the ratio's
`.estimates` entry.

## Growth and trailing twelve months

`current, prior = read_comparatives(document)` reads matching periods
from one filing. Pass `quarter=True` for directly reported quarters.
The dates at both ends must be 364 to 371 days apart. Both periods use the
same listed class from the current cover for class-specific EPS.

Call `growth(current, prior)` for year-over-year changes in revenue, gross
profit, operating income, parent income, basic and diluted EPS, EBIT, EBITDA,
operating cash flow and free cash flow. Keys end in `_growth`. The result
flags changes based on estimates in `.estimates`.

For earnings and cash flow growth, divide the change by the absolute prior
amount. A loss narrowing from $100 million to $50 million gives **+50%** growth.
A zero base makes growth unavailable. Compound annual growth requires positive
starting and ending values.

Use `compound_growth(current, previous, years)` with a positive whole year count.

Use `trailing_year(annual)` at fiscal year-end. For interim periods, pass
four consecutive quarters in chronological order or use
`trailing_year(prior, annual, current)` with matching year-to-date periods.
The latter adds current results to the intervening full year and subtracts
the prior comparison. Supply periods on the same accounting basis.

Both `standalone_quarter` and `trailing_year` return a `Period`. Pass
`period.facts` to `calculate_metrics` to calculate margins from totals.
Trailing calculations keep the latest closing balances and sum only additive
facts available across all inputs. They never sum EPS or average shares.
