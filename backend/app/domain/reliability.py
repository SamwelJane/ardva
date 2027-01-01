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

The range around the MTBF (90 %, exponential times, time-ended test) is
2T/χ²(0.95; 2n+2) to 2T/χ²(0.05; 2n), with χ² by Wilson and Hilferty:
    χ²(p; k) ≈ k (1 - 2/(9k) + z_p √(2/(9k)))³
The chance of a failure within the next d hours, a hours after the last repair:
    1 - exp((a/η)^β - ((a+d)/η)^β)
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence

WEIBULL_MIN = 5
Z95 = 1.6448536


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


def _chi2(z: float, k: int) -> float:
    return k * (1 - 2 / (9 * k) + z * math.sqrt(2 / (9 * k))) ** 3


def mtbf_range(failures: int, running_hours: float) -> tuple[float, float | None]:
    """Lower and upper end of the 90 % range. Without a failure there is only a lower end."""
    return 2 * running_hours / _chi2(Z95, 2 * failures + 2), 2 * running_hours / _chi2(-Z95, 2 * failures) if failures else None


def chance_of_failure(events: Sequence[tuple[dt.datetime, dt.datetime]], start: dt.datetime, end: dt.datetime, days: float) -> float | None:
    """Within the coming days, or None with fewer than WEIBULL_MIN breakdowns."""
    s = summary(events, start, end)
    if s["weibull_shape"] is None or s["weibull_scale_hours"] <= 0:
        return None
    beta, eta = s["weibull_shape"], s["weibull_scale_hours"]
    age = max(0.0, (end - max(r for _, r in events)).total_seconds() / 3600)
    return 1 - math.exp((age / eta) ** beta - ((age + 24 * days) / eta) ** beta)


def pattern(shape: float) -> str:
    return "more often soon after repair" if shape < 0.8 else "wears out" if shape > 1.3 else "at random"
