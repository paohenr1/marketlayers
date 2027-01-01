from decimal import Decimal as D

import pytest

from marketlayers.history import (
    History,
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
        operating_cash_flow=20,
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
        continuing_operating_cash_flow=75,
        discontinued_operating_cash_flow=-5,
        total_assets=1000,
        current_assets=600,
    )
    q2 = filing(
        "2024-04-01", "2024-06-30", revenue=120, pretax_income=16, current_assets=550
    )
    result = standalone_quarter(half, q1, q2)
    assert result.facts["revenue"] == 120
    values = calculate_metrics(result)
    assert values["ebit"] == 22
    assert values["gross_profit"] == 60
    assert values["operating_cash_flow"] == 50
    assert values["operating_margin"] == D("0.25")
    assert result.facts["total_assets"] == 1000
    assert "operating_income" in result.calculated
    assert "revenue" not in result.calculated
    assert "basic_shares" not in result.facts
    annual = filing(q1.start, "2024-12-31", revenue=450)
    prior = filing("2023-01-01", "2023-03-31", revenue=80)
    history = History((Report(annual, comparatives=(prior, q1, q2)),))
    assert [(p.end, p.facts["revenue"]) for p in history.quarterly] == [
        (q1.end, 100),
        (q2.end, 120),
    ]
    history = History((Report(q1), Report(q2), Report(annual, comparatives=(half,))))
    enriched = history.quarterly[1]
    assert enriched.facts["revenue"] == 120
    assert enriched.facts["current_assets"] == 600
    assert calculate_metrics(enriched)["operating_cash_flow"] == 50
    q3 = filing("2024-07-01", "2024-09-30", revenue=105)
    quarters = History((Report(annual, comparatives=(q1, q2, q3)),)).quarterly
    assert quarters[-1].start == "2024-10-01"
    assert quarters[-1].facts["revenue"] == 125
    assert "revenue" in quarters[-1].calculated
    partial = filing(q1.start, q1.end, revenue=100, product_cost=15)
    total = filing(q1.start, half.end, revenue=215, cost_of_revenue=110)
    assert "gross_profit" not in calculate_metrics(standalone_quarter(total, partial))
    assert calculate_metrics(standalone_quarter(half, partial))["gross_profit"] == 30
    with pytest.raises(ValueError):
        standalone_quarter(half, q1._replace(cik="2"))


def test_trailing_recast_requires_compatible_annual_per_metric():
    prior = filing(
        "2023-01-01",
        "2023-06-30",
        revenue=30000,
        operating_cash_flow=100,
        pretax_income=10,
    )
    annual = filing(
        "2023-01-01",
        "2023-12-31",
        revenue=67954,
        operating_cash_flow=240,
        pretax_income=32,
        **{"direct_cost:products": 9000},
    )
    current = filing(
        "2024-01-01",
        "2024-06-30",
        revenue=18048,
        operating_cash_flow=130,
        pretax_income=12,
    )
    rounded = filing(prior.start, prior.end, revenue=30500)
    close = History(
        (Report(prior), Report(annual), Report(current, comparatives=(rounded,)))
    )
    assert close.trailing[-1].facts["revenue"] == 55502
    recast = filing(prior.start, prior.end, revenue=16591, operating_cash_flow=100)
    reports = (Report(prior), Report(annual), Report(current, comparatives=(recast,)))
    interim = History(reports).trailing[-1]
    assert "revenue" not in interim.facts
    assert interim.facts["operating_cash_flow"] == 270
    updated = Report(
        filing("2024-01-01", "2024-12-31"),
        comparatives=(
            filing(
                annual.start,
                annual.end,
                revenue=35348,
                pretax_income=22,
                **{"direct_cost:goods": 9000},
            ),
        ),
    )
    history = History((*reports, updated))
    assert history.trailing[-2].facts["revenue"] == 36805
    assert calculate_metrics(history.annual[0])["gross_profit"] == 26348
    stale = Report(current, comparatives=(prior,))
    interim = History((Report(prior), Report(annual), stale, updated)).trailing[-2]
    assert interim.facts["revenue"] == 56002
    assert interim.facts["operating_cash_flow"] == 270
    assert "revenue" in interim.calculated
    paired = updated._replace(
        comparatives=(
            *updated.comparatives,
            recast,
            filing(current.start, current.end, revenue=18048),
        )
    )
    period = History((Report(prior), Report(annual), Report(current), paired)).trailing[
        -2
    ]
    metrics = calculate_metrics(period)
    assert metrics["revenue"] == 36805
    assert metrics["ebit"] == 34
    assert metrics["operating_margin"] == D(34) / 56002
    with pytest.raises(ValueError):
        trailing_year(prior, annual, current._replace(start="2024-01-02"))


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
    trailing = History(tuple(quarters)).trailing
    assert trailing[0].start == "2023-01-01"
    assert trailing[0].facts == {"total_assets": 100}
    assert trailing[-1].facts == {
        "revenue": 80,
        "total_assets": 100,
    }
