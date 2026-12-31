"""Reliability per asset from verified breakdowns, written out so it can be checked by hand.

For a period [start, end] of length T hours and n breakdowns, each from the
failure to the verified return to service (clipped to the period):
    downtime D      = Σ (restored - failed)
    MTBF            = (T - D) / n          hours of running per failure
    MTTR            = D / n                hours to restore, on average
    availability A  = (T - D) / T

Method by failure history: with fewer than five breakdowns only the means are
given. From five on, a two-parameter Weibull is fitted to the times between
failures by median-rank regression (Bernard's approximation, rank i of n):
    F(i) = (i - 0.3) / (n + 0.4);   x = ln t(i);   y = ln(-ln(1 - F(i)))
    least squares y = β x + c  ->  shape β, scale η = exp(-c / β)
β < 1 suggests early-life failures, β ≈ 1 random failures, β > 1 wear-out
(where preventive replacement before η pays).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence

WEIBULL_MIN = 5


def weibull_mrr(times: Sequence[float]) -> tuple[float, float] | None:
    ts = sorted(t for t in times if t > 0)
    n = len(ts)
    if n < WEIBULL_MIN:
        return None
    xs = [math.log(t) for t in ts]
    ys = [math.log(-math.log(1 - (i - 0.3) / (n + 0.4))) for i in range(1, n + 1)]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    c = my - beta * mx
    return beta, math.exp(-c / beta)


def summary(events: Sequence[tuple[dt.datetime, dt.datetime]], start: dt.datetime, end: dt.datetime) -> dict:
    period = (end - start).total_seconds() / 3600
    spans = sorted((max(f, start), min(r, end)) for f, r in events if r > start and f < end)
    down = sum(max(0.0, (r - f).total_seconds() / 3600) for f, r in spans)
    n = len(spans)
    tbf = [(spans[i][0] - spans[i - 1][1]).total_seconds() / 3600 for i in range(1, n)]
    if n:
        tbf.insert(0, (spans[0][0] - start).total_seconds() / 3600)
    fit = weibull_mrr(tbf)
    return {
        "failures": n,
        "period_hours": round(period, 2),
        "downtime_hours": round(down, 2),
        "mtbf_hours": round((period - down) / n, 1) if n else None,
        "mttr_hours": round(down / n, 2) if n else None,
        "availability": round((period - down) / period, 4) if period > 0 else None,
        "method": "weibull_mrr" if fit else "means_only",
        "weibull_shape": round(fit[0], 3) if fit else None,
        "weibull_scale_hours": round(fit[1], 1) if fit else None,
    }
