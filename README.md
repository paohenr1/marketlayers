# MarketLayers

MarketLayers is a Python library for calculating financial metrics from SEC filings.
Look up a ticker or supply local Inline XBRL filings.
No API key is required.

The library is in development. The reader recognizes US GAAP tags and a
subset of standard IFRS tags. Company-specific tags and reclassifications can leave gaps or
make periods incomparable. Check the filing before relying on a result.

## Installation

From the repository root, use Python 3.11 or later in a virtual environment.

```sh
python -m pip install -e .
```

## Look up a ticker

Set `SEC_CONTACT_EMAIL` to your email address. MarketLayers sends it to the
SEC in the [request header](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).
In PowerShell, run `$env:SEC_CONTACT_EMAIL = "you@example.com"`. In Bash, run
`export SEC_CONTACT_EMAIL="you@example.com"`. Replace the example address with yours.

```python
from marketlayers import Company

apple = Company("AAPL")
annual = apple.annual()
quarters = apple.quarterly()
trailing = apple.trailing()

for quarter in quarters:
    print(quarter.end, quarter.facts.get("revenue"))
```

Each method returns a tuple of periods, oldest first. An empty tuple means
no periods were available. Reuse the same company to share loaded reports.
If you only need an annual metric, call it directly.

```python
print(apple.free_cash_flow())
print(apple.gross_margin())
print(apple.revenue_cagr(years=3))
print(apple.roic(), apple.roe(), apple.roa())
```

Creating a company makes no requests. Free cash flow and gross margin share the latest
annual filing and any linked statements. Free cash flow is in USD by default. Gross margin
and growth are fractions. Revenue growth uses reported revenue at the two
endpoints, even if the company changed its business mix. It uses a matching comparative
from the latest annual filing first and fetches an earlier filing only when needed.
Missing inputs return `None`.

Returns are fractions. ROA, ROE and ROIC use average balances when available,
otherwise closing balances. They do not fetch another filing solely for opening
balances. ROIC uses after-tax operating income and deducts cash from average
capital only when available at both dates. Its final tax estimate is 21% for
US companies and companies with unknown domicile.

MarketLayers prefers conventional reported amounts, then company-reported
adjusted equivalents, before calculating or estimating missing values.
Results can combine adjusted and conventional inputs. EBIT and operating
income can substitute for one another. When neither is available and
financing costs cannot be isolated, both can use pretax income. This can
include nonoperating gains or losses. Partial costs or capital spending can
overstate gross profit or free cash flow. Total debt can include finance
leases with no maturity split. When no borrowing or finance lease qualifies,
standalone IFRS lease liabilities can serve as a debt estimate. Total debt
can be zero when the only qualifying balance is a zero draw on one facility.
Partial debt, D&A and estimated share counts can affect ratios. Review the
methodology before comparing issuers.

Use `Company("AAPL", years=3)` for up to three fiscal years of history.
`annual()` loads 10-K, 20-F and 40-F annual reports. If none exist,
ticker lookup checks the latest 424B4 final prospectus, then the latest
S-1 or F-1 registrations and amendments for historical consolidated
statements. These filings can supply several years of reported results.
The reader skips pro forma figures and tables attributed to other companies.
For S-1 registrations and matching final prospectuses, a bare dollar sign
can establish USD. Explicit currency labels take priority.

`quarterly()` and `trailing()` also load 10-Q filings, including newer
quarters. For gaps,
MarketLayers searches the issuer's 6-K filings for interim statements
and results tables. It can also read complete rows from text embedded
in statement images when the filing identifies the columns and units.
It checks up to two candidates per missing date. When no annual report is
available, ticker lookup checks up to two candidates per calendar quarter
of filing. Untagged tables must establish the currency, units, month-end
date and duration. A six-month total alone cannot supply quarterly revenue.
Some tagged exhibits also need the filing cover for dates and units.
If a summary lacks a balance sheet, a second exhibit in the same filing
can supply fuller statements. Standalone quarters in the summary still
count when the statements omit them.
A half-year report can support a trailing year even when quarterly flows
are unavailable. A quarter or trailing year can contain only closing
balances when the filing confirms a regular quarter-end. A series can be empty.
The default is one fiscal year. Ticker lookups skip amendments to periodic reports.
Lookup errors surface when you request data.

Repeat lookups reuse compressed files in `%LOCALAPPDATA%\marketlayers\sec`
on Windows or `~/.cache/marketlayers/sec` elsewhere. Pass `cache_dir` to
choose a different parent folder. Filing lists and search results expire
after an hour and ticker lists after a day. Create a new `Company` to
refresh expired metadata. Existing instances reuse the metadata and
reports they have loaded. When the ticker list refreshes, MarketLayers
removes cached files older than seven days. You can delete the cache at
any time.

## Select a reporting currency

MarketLayers defaults to USD. For a filing in Canadian dollars, use
`Company("CP", currency="CAD")` or `read_filing(document, currency="CAD")`.
Both use the same reader. Changing the currency reuses cached originals.

The reader selects amounts and per-share values reported in the requested
currency. It leaves missing amounts out and performs no exchange-rate
conversion. Check `.currency` on the company, filing, period or result of
`calculate_metrics`. Supply any additional prices or spending in that currency.

A US listing can report in another currency. This example requests quarterly
revenue in the currency used in each company's financial statements.

```python
from marketlayers import Company, calculate_metrics

for ticker, currency in [("TSM", "TWD"), ("BABA", "CNY")]:
    company = Company(ticker, currency=currency, years=3)
    for period in company.quarterly():
        print(ticker, period.end, currency, calculate_metrics(period).get("revenue"))
```

## Read a local filing

Save the original Inline XBRL file for [Grainger's 2023 Form 10-K](https://www.sec.gov/Archives/edgar/data/277135/000027713524000011/gww-20231231.htm)
as `gww-20231231.htm` in the current directory. `read_filing` uses the company
identifier (CIK) and reporting dates from the filing's cover.

```python
from pathlib import Path

from marketlayers import calculate_metrics, read_filing

filing = read_filing(Path("gww-20231231.htm").read_bytes())
print(f"{filing.cik}: {filing.start} to {filing.end}")
facts = filing.facts
print(f"Revenue: {facts['revenue']:,.0f} {filing.currency}")
print(f"Total assets: {facts['total_assets']:,.0f} {filing.currency}")
print(f"Operating cash flow: {facts['operating_cash_flow']:,.0f} {filing.currency}")
print(f"Gross margin: {calculate_metrics(filing)['gross_margin']:.2%}")
```

```text
0000277135: 2023-01-01 to 2023-12-31
Revenue: 16,478,000,000 USD
Total assets: 8,147,000,000 USD
Operating cash flow: 2,031,000,000 USD
Gross margin: 39.42%
```

If you also need opening balances, call `read_with_opening(document)` once
and unpack the result as `filing, opening`. Use `filing.facts` for sales and
other reported amounts.

Check the dates before comparing quarters. A second-quarter 10-Q can cover
six months. Missing fields are omitted.

## Read one company's history

Pass a `pathlib.Path`, filing bytes, or an iterable of either. Strings
are tickers. Supply one original Inline XBRL filing per reporting date. When an annual
report or 6-K has a separate tagged financial statement exhibit, pass the
pair together, for example `Company([(cover_path, exhibit_path)])`.
The local reader makes no network requests. Untagged 6-K tables require
ticker lookup to establish the issuer through the SEC filing record.

```python
from pathlib import Path

from marketlayers import Company, calculate_metrics

company = Company(Path("filings").glob("*.htm"))
for quarter in company.quarterly():
    print(quarter.end, quarter.facts.get("revenue"))

if annual := company.annual():
    print(calculate_metrics(annual[-1]).get("free_cash_flow"))
```

Local files are read one filing at a time. Use `company.trailing()` for
twelve-month periods. For the latest earnings, look back from the newest
period until `calculate_metrics(period)` contains `parent_net_income`.
A later filing's comparative figures can fill missing
interim dates within the fiscal years you requested.
When a nine-month figure is missing, the library can calculate an additive
Q4 amount from the full year and three compatible standalone quarters.
If a revision breaks a trailing calculation, the library keeps the last
compatible result for that measure when the supplied history supports it.
For example, after a divestiture, a trailing gross margin can use the
earlier gross profit and sales together. Dividing that profit by the
latest restated sales can give a different percentage.

See the [field reference](docs/methodology.md#available-fields) for input names
and date selection, and [financial methodology](docs/methodology.md)
for formulas and planned calculations.

## Development

Install the development tools with pip 25.1 or later. The tests run offline.

```sh
python -m pip install --group dev -e .
ruff check .
ruff format --check .
python -m pytest
```

## License

[Apache License 2.0](LICENSE)
