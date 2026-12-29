# MarketLayers

MarketLayers is a Python library for calculating financial metrics from SEC filings.
Look up a ticker or supply local Inline XBRL filings.
No API key is required.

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
print(apple.free_cash_flow())
print(apple.gross_margin())
print(apple.revenue_cagr(years=3))
print(apple.roic(), apple.roe(), apple.roa())
```

Creating a company makes no requests. The first two calls share the latest
10-K and any linked annual report. Free cash flow is in dollars. Gross margin
and growth are fractions. Revenue growth uses reported revenue at the two
endpoints, even if the company changed its business mix. It fetches the older
annual filing on demand. Missing inputs return `None`.

Annual returns are fractions. `roe()` and `roa()` use average equity and
average assets. `roic()` estimates after-tax operating income divided by
average invested capital, subtracting cash when available at both dates.
The methods use the opening balance sheet in the latest 10-K first.
If needed, they look for the preceding 10-K. When average capital is
unavailable, `roic()` can use closing debt plus equity.

Use `Company("AAPL", years=3)` for up to three fiscal years of history.
`annual()` loads annual reports. `quarterly()` and `trailing()` also load
10-Q filings, including newer quarters. The default is one fiscal year.
The reader supports Inline XBRL filings and skips amendment forms.
Lookup errors surface when you first request data.

Repeat lookups reuse compressed files in `%LOCALAPPDATA%\marketlayers\sec`
on Windows or `~/.cache/marketlayers/sec` elsewhere. Pass `cache_dir` to
choose a different parent folder. Lookups refresh the filing list after an
hour and the ticker list after a day. The next lookup removes cache files
older than seven days. You can delete the cache at any time.

## Read a local filing

Save the original Inline XBRL file for [Grainger's 2023 Form 10-K](https://www.sec.gov/Archives/edgar/data/277135/000027713524000011/gww-20231231.htm)
as `gww-20231231.htm` in the current directory. `read_filing` uses the company
identifier (CIK) and reporting dates from the filing's cover.

```python
from pathlib import Path

from marketlayers import gross_margin, read_filing

filing = read_filing(Path("gww-20231231.htm").read_bytes())
print(f"{filing.cik}: {filing.start} to {filing.end}")
facts = filing.facts
print(f"Revenue: {facts['revenue']:,.0f} USD")
print(f"Total assets: {facts['total_assets']:,.0f} USD")
print(f"Operating cash flow: {facts['operating_cash_flow']:,.0f} USD")
print(f"Gross margin: {gross_margin(facts['revenue'], facts['cost_of_revenue']):.2%}")
```

```text
0000277135: 2023-01-01 to 2023-12-31
Revenue: 16,478,000,000 USD
Total assets: 8,147,000,000 USD
Operating cash flow: 2,031,000,000 USD
Gross margin: 39.42%
```

Check the dates before comparing quarters. A second-quarter 10-Q can cover
six months. Missing fields are omitted.

## Read one company's history

Put the company's 10-K and 10-Q primary documents in one directory. Supply
a filing together with its annual report if its financial statements are in
a separate exhibit. The local reader makes no network requests.

```python
from pathlib import Path

from marketlayers import Company, calculate_metrics

company = Company(path.read_bytes() for path in Path("filings").glob("*.htm"))
for quarter in company.quarterly():
    print(quarter.end, quarter.facts.get("revenue"))

latest = company.annual()[-1]
print(calculate_metrics(latest).get("free_cash_flow"))
```

The example assumes at least one annual filing. Use `company.trailing()`
for twelve-month periods. Each series runs from oldest to newest.

See the [field reference](docs/methodology.md#available-fields) for supported
tags and date selection, and [financial methodology](docs/methodology.md)
for formulas and planned calculations.

## Development

Install the development tools with pip 25.1 or later. The tests run offline
using figures from [Apple's 2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) and [NVIDIA's 2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128.htm).

```sh
python -m pip install --group dev -e .
ruff check .
ruff format --check .
python -m pytest
```

## License

[Apache License 2.0](LICENSE)
