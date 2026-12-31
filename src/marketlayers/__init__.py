from .company import Company
from .history import compound_growth, growth, returns, standalone_quarter, trailing_year
from .metrics import calculate_metrics, gross_margin
from .models import Filing, Metrics, Period
from .reader import read_comparatives, read_facts, read_filing, read_report, read_sales

Quarter = Period


def read_with_opening(document, *, annual_report=None, currency="USD"):
    report = read_report(document, annual_report, currency=currency)
    return report.filing, report.opening


__all__ = [
    "Company",
    "Filing",
    "Metrics",
    "Period",
    "Quarter",
    "calculate_metrics",
    "compound_growth",
    "gross_margin",
    "growth",
    "read_comparatives",
    "read_facts",
    "read_filing",
    "read_sales",
    "read_with_opening",
    "returns",
    "standalone_quarter",
    "trailing_year",
]
