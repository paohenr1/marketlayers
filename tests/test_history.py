from decimal import Decimal as D

import pytest

from marketlayers.history import (
    History,
    compound_growth,
    growth,
    returns,
    standalone_quarter,
    trailing_year,
)
from marketlayers.metrics import calculate_metrics
from marketlayers.models import Filing, Report


def filing(start, end, **facts):
    return Filing("1", start, end, {k: D(v) for k, v in facts.items()})


def test_quarter_preserves_reported_amounts_and_recomputes_ratios():
    q1 = filing(
        "2024-01-01",
        "2024-03-31",
        revenue=100,
        cost_of_revenue=60,
        operating_income=15,
        basic_shares=50,
        interest_income_expense_net=-4,
    )
    half = filing(
        "2024-01-01",
        "2024-06-30",
        revenue=215,
        product_cost=100,
        service_cost=20,
        operating_income=45,
        basic_shares=55,
        interest_income=2,
        interest_expense=12,
        total_assets=1000,
    )
    q2 = filing("2024-04-01", "2024-06-30", revenue=120, pretax_income=16)
    result = standalone_quarter(half, q1, q2)
    assert result.facts["revenue"] == 120
    values = calculate_metrics(result)
    assert values["ebit"] == 22
    assert values["gross_profit"] == 60
    assert values["operating_margin"] == D("0.25")
    assert result.facts["total_assets"] == 1000
    assert "operating_income" in result.calculated
    assert "revenue" not in result.calculated
    assert "basic_shares" not in result.facts
    with pytest.raises(ValueError):
        standalone_quarter(half, q1._replace(cik="2"))


def test_trailing_recast_requires_compatible_annual_per_metric():
    prior = filing("2023-01-01", "2023-06-30", revenue=30000, operating_cash_flow=100)
    annual = filing("2023-01-01", "2023-12-31", revenue=67954, operating_cash_flow=240)
    current = filing("2024-01-01", "2024-06-30", revenue=18048, operating_cash_flow=130)
    recast = filing(prior.start, prior.end, revenue=16591, operating_cash_flow=100)
    reports = (Report(prior), Report(annual), Report(current, comparatives=(recast,)))
    interim = History(reports).trailing[-1]
    assert "revenue" not in interim.facts
    assert interim.facts["operating_cash_flow"] == 270
    updated = Report(
        filing("2024-01-01", "2024-12-31"),
        comparatives=(filing(annual.start, annual.end, revenue=35348),),
    )
    history = History((*reports, updated))
    assert history.trailing[-2].facts["revenue"] == 36805
    assert history.annual[0].facts["revenue"] == 35348
    stale = Report(current, comparatives=(prior,))
    interim = History((Report(prior), Report(annual), stale, updated)).trailing[-2]
    assert interim.facts == {"operating_cash_flow": 270}
    with pytest.raises(ValueError):
        trailing_year(prior, annual, current._replace(start="2024-01-02"))


def test_quarters_keep_direct_values_until_comparable_revisions_exist():
    first = filing("2024-01-01", "2024-03-31", revenue=100, gross_profit="51.2")
    half = filing(first.start, "2024-06-30", revenue=210)
    old = Report(
        half, filing("2024-04-01", half.end, revenue=110, gross_profit="61.59")
    )
    current = filing("2025-01-01", "2025-03-31", revenue=98)
    later = Report(
        filing(current.start, "2025-06-30", revenue=194),
        filing("2025-04-01", "2025-06-30", revenue=102),
        comparatives=(filing(half.start, half.end, revenue=180),),
    )
    reports = (Report(first), old, Report(current, comparatives=(first,)))
    assert History(reports).quarterly[-1].facts["revenue"] == 98
    quarters = History((*reports, later)).quarterly
    assert [q.facts["revenue"] for q in quarters] == [100, 110, 98, 102]
    assert not quarters[1].calculated
    revised = Report(
        filing(current.start, "2025-12-31"),
        comparatives=(
            filing(first.start, first.end, revenue=90, gross_profit=52),
            filing("2024-04-01", half.end, revenue=91, gross_profit=61),
        ),
    )
    quarters = History((*reports, later, revised)).quarterly
    assert quarters[0].facts == {"revenue": 90, "gross_profit": D("51.2")}
    assert quarters[1].facts == {"revenue": 91, "gross_profit": D("61.59")}
    assert not quarters[1].calculated


def test_growth_and_capital_use_signed_base_and_historical_tax():
    previous = filing(
        "2023-01-01",
        "2023-12-31",
        operating_income=-50,
        pretax_income=100,
        income_tax=20,
        parent_equity=40,
        debt_noncurrent=20,
    )
    current = filing(
        "2024-01-01",
        "2024-12-31",
        operating_income=20,
        parent_equity=60,
        debt_noncurrent=40,
        cash_and_equivalents=5,
        parent_net_income=10,
    )
    assert growth(current, previous)["operating_income_growth"] == D("1.4")
    assert compound_growth(121, 100, 2) == D("0.1")
    assert compound_growth(121, 0, 2) is None
    assert returns(current, history=(previous,)) == {
        "return_on_equity": D("0.2"),
        "return_on_invested_capital": D("0.2"),
    }


def test_long_fourth_quarter_and_same_split_basis():
    nine = filing(
        "2023-01-01", "2023-09-09", revenue=300, basic_eps=2, stock_split_ratio=2
    )
    annual = filing(
        "2023-01-01", "2023-12-30", revenue=440, basic_eps=3, stock_split_ratio=2
    )
    fourth = standalone_quarter(annual, nine)
    unadjusted = filing(nine.start, nine.end, revenue=300, basic_eps=4)
    assert standalone_quarter(annual, unadjusted) == fourth
    assert fourth.start == "2023-09-10"
    assert fourth.facts == {"revenue": 140, "basic_eps": 1}

    revised = Report(
        filing("2023-12-31", "2024-12-28"),
        comparatives=(filing(annual.start, annual.end, revenue=410),),
    )
    history = History((Report(nine), Report(annual), revised))
    assert history.annual[0].facts["revenue"] == 410
    assert history.quarterly[0].facts["revenue"] == 140
    assert "revenue" in history.quarterly[0].calculated


def test_four_reported_quarters_carry_closing_balances_and_exclude_eps():
    quarters = [
        Report(filing(start, end, revenue=20, total_assets=100, diluted_eps=1))
        for start, end in [
            ("2023-10-01", "2023-12-31"),
            ("2024-01-01", "2024-03-31"),
            ("2024-04-01", "2024-06-30"),
            ("2024-07-01", "2024-09-30"),
        ]
    ]
    assert History(tuple(quarters)).trailing[0].facts == {
        "revenue": 80,
        "total_assets": 100,
    }
