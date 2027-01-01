"""Statistics for the analysis and forecast screens, written out so they can be checked by hand (no numeric library
is installed). Control limits, run rules and capability are in statistics.py.

    Mann-Kendall trend test with the correction for ties, and the Theil-Sen slope (Sen, 1968)
    Welch's t test for two periods, and the 95% interval of the difference
    Spearman rank correlation, tested through Student's t
    Anderson-Darling test for a normal distribution with estimated mean and SD (D'Agostino and Stephens, 1986)
    Tukey's fences for outliers (1.5 and 3 interquartile ranges)
    least squares line with the 95% interval of its slope
    exact (Garwood) interval of a Poisson rate
    forecasts by naive value, mean, simple exponential smoothing and Theil-Sen line, compared by rolling-origin error
"""

from __future__ import annotations

import math
from typing import Any, Callable, Sequence

from .statistics import mean, stdev

MIN_TREND, MIN_PAIRS, MIN_GROUP, MIN_SHAPE = 8, 10, 5, 8
MIN_FORECAST = 10


# ---- distributions ----------------------------------------------------------------------------------------
def normal_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2))


def _beta_fraction(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-13:
            break
    return h


def _beta_cdf(a: float, b: float, x: float) -> float:
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return front * _beta_fraction(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - front * _beta_fraction(b, a, 1 - x) / b


def t_two_sided(t: float, df: float) -> float:
    """P(|T| ≥ |t|) for Student's t."""
    return _beta_cdf(df / 2, 0.5, df / (df + t * t))


def _solve(f: Callable[[float], float], lo: float, hi: float) -> float:
    """The x where a falling f crosses zero."""
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def t_quantile(df: float, confidence: float = 0.95) -> float:
    return _solve(lambda t: t_two_sided(t, df) - (1 - confidence), 0.0, 1000.0)


def poisson_cdf(k: int, mu: float) -> float:
    if k < 0:
        return 0.0
    term = total = math.exp(-mu)
    for i in range(1, k + 1):
        term *= mu / i
        total += term
    return min(total, 1.0)


# ---- description --------------------------------------------------------------------------------------------
def quantile(xs: Sequence[float], q: float) -> float:
    """Linear interpolation between ordered values (the method spreadsheets call inclusive)."""
    s = sorted(xs)
    at = q * (len(s) - 1)
    i = int(at)
    return s[i] + (at - i) * (s[min(i + 1, len(s) - 1)] - s[i])


def describe(xs: Sequence[float]) -> dict:
    return {"n": len(xs), "mean": mean(xs), "sd": stdev(xs) if len(xs) > 1 else None, "median": quantile(xs, .5), "min": min(xs), "max": max(xs),
            "q1": quantile(xs, .25), "q3": quantile(xs, .75)}


def outliers(xs: Sequence[float]) -> dict | None:
    if len(xs) < MIN_SHAPE:
        return None
    q1, q3 = quantile(xs, .25), quantile(xs, .75)
    iqr = q3 - q1
    low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return {"low": low, "high": high, "points": [{"index": i, "far": x < q1 - 3 * iqr or x > q3 + 3 * iqr}
                                                 for i, x in enumerate(xs) if x < low or x > high]}


def histogram(xs: Sequence[float]) -> list[dict]:
    """Bins by Sturges' rule on a rounded width; each value falls in exactly one bin. The last bin holds its upper edge, so 100% opens no bin above 100."""
    lo, hi = min(xs), max(xs)
    if hi == lo:
        return [{"from": lo, "to": hi, "n": len(xs)}]
    raw = (hi - lo) / (math.ceil(math.log2(len(xs))) + 1)
    power = 10 ** math.floor(math.log10(raw))
    width = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw * (1 - 1e-9))
    first = math.floor(lo / width + 1e-9)
    counts: dict[int, int] = {}
    top = max(first, math.ceil(hi / width - 1e-9) - 1)
    for x in xs:
        k = min(math.floor(x / width + 1e-9), top)
        counts[k] = counts.get(k, 0) + 1
    return [{"from": round(k * width, 10), "to": round((k + 1) * width, 10), "n": counts.get(k, 0)} for k in range(first, max(counts) + 1)]


def anderson_darling(xs: Sequence[float]) -> dict | None:
    n, s = len(xs), stdev(xs)
    if n < MIN_SHAPE or s == 0:
        return None
    m = mean(xs)
    p = [min(max(normal_cdf((x - m) / s), 1e-15), 1 - 1e-15) for x in sorted(xs)]
    a = -n - sum((2 * i + 1) * (math.log(p[i]) + math.log(1 - p[n - 1 - i])) for i in range(n)) / n
    a *= 1 + .75 / n + 2.25 / n ** 2
    if a >= .6:
        pv = math.exp(1.2937 - 5.709 * a + .0186 * a * a)
    elif a >= .34:
        pv = math.exp(.9177 - 4.279 * a - 1.38 * a * a)
    elif a >= .2:
        pv = 1 - math.exp(-8.318 + 42.796 * a - 59.938 * a * a)
    else:
        pv = 1 - math.exp(-13.436 + 101.14 * a - 223.73 * a * a)
    return {"a2": a, "p": min(max(pv, 0.0), 1.0)}


# ---- relations -----------------------------------------------------------------------------------------------
def theil_sen(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float]:
    slope = quantile([(ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs)) if xs[j] != xs[i]], .5)
    return slope, quantile([y - slope * x for x, y in zip(xs, ys)], .5)


def mann_kendall(xs: Sequence[float], ys: Sequence[float]) -> dict | None:
    """Whether ys rise or fall with xs (the month's position, so a missing month leaves its gap)."""
    n = len(ys)
    if n < MIN_TREND:
        return None
    s = sum((ys[j] > ys[i]) - (ys[j] < ys[i]) for i in range(n) for j in range(i + 1, n))
    ties = [list(ys).count(v) for v in set(ys)]
    var = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties)) / 18
    z = 0.0 if s == 0 or var == 0 else (s - (1 if s > 0 else -1)) / math.sqrt(var)
    slope, intercept = theil_sen(xs, ys)
    p = math.erfc(abs(z) / math.sqrt(2))
    return {"s": s, "z": z, "p": p, "slope": slope, "intercept": intercept,
            "direction": "none" if p >= .05 else "rising" if s > 0 else "falling"}


def line(xs: Sequence[float], ys: Sequence[float]) -> dict | None:
    n = len(xs)
    if n < MIN_TREND or len(set(xs)) < 2:
        return None
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    icpt = my - slope * mx
    sse = sum((y - icpt - slope * x) ** 2 for x, y in zip(xs, ys))
    sst = sum((y - my) ** 2 for y in ys)
    half = t_quantile(n - 2) * math.sqrt(sse / (n - 2) / sxx)
    return {"slope": slope, "intercept": icpt, "r2": 1 - sse / sst if sst > 0 else None, "low": slope - half, "high": slope + half}


def _ranks(xs: Sequence[float]) -> list[float]:
    order = sorted(xs)
    first: dict[float, int] = {}
    count: dict[float, int] = {}
    for i, x in enumerate(order):
        first.setdefault(x, i)
        count[x] = count.get(x, 0) + 1
    return [first[x] + (count[x] + 1) / 2 for x in xs]


def spearman(xs: Sequence[float], ys: Sequence[float]) -> dict | None:
    n = len(xs)
    if n < MIN_PAIRS or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    a, b = _ranks(xs), _ranks(ys)
    ma, mb = mean(a), mean(b)
    r = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    r = max(-1.0, min(1.0, r))
    return {"n": n, "rho": r, "p": 0.0 if abs(r) == 1 else t_two_sided(r * math.sqrt((n - 2) / (1 - r * r)), n - 2)}


def welch(a: Sequence[float], b: Sequence[float]) -> dict | None:
    """The change from a to b."""
    if len(a) < MIN_GROUP or len(b) < MIN_GROUP:
        return None
    va, vb = stdev(a) ** 2 / len(a), stdev(b) ** 2 / len(b)
    diff = mean(b) - mean(a)
    if va + vb == 0:
        return {"difference": diff, "p": None, "low": None, "high": None}
    df = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    se = math.sqrt(va + vb)
    half = t_quantile(df) * se
    return {"difference": diff, "p": t_two_sided(diff / se, df), "low": diff - half, "high": diff + half}


def pareto(rows: Sequence[tuple[str, float]]) -> list[dict]:
    total = sum(v for _, v in rows)
    out, run = [], 0.0
    for label, v in sorted(rows, key=lambda r: (-r[1], r[0])):
        run += v
        out.append({"label": label, "value": v, "share": 100 * v / total if total else 0.0, "cumulative": 100 * run / total if total else 0.0})
    return out


def poisson_rate(events: int, exposure: float, ahead: float) -> dict:
    """Events per unit of exposure with its exact 95% interval, and the chance of at least one event in `ahead` units."""
    low = 0.0 if events == 0 else _solve(lambda mu: .025 - (1 - poisson_cdf(events - 1, mu)), 0.0, events + 1.0)
    high = _solve(lambda mu: poisson_cdf(events, mu) - .025, 0.0, events * 4 + 20.0)
    chance = [1 - math.exp(-mu / exposure * ahead) for mu in (events, low, high)]
    return {"events": events, "rate": events / exposure, "chance": chance[0], "chance_low": chance[1], "chance_high": chance[2]}


# ---- forecasts -------------------------------------------------------------------------------------------------
def _ses(ys: Sequence[float], h: int) -> float:
    best: tuple[float, float] | None = None
    for step in range(1, 10):
        alpha, level, err = step / 10, ys[0], 0.0
        for y in ys[1:]:
            err += (y - level) ** 2
            level += alpha * (y - level)
        if best is None or err < best[0]:
            best = err, level
    assert best is not None
    return best[1]


def _sen(ys: Sequence[float], h: int) -> float:
    slope, icpt = theil_sen(range(len(ys)), ys)
    return icpt + slope * (len(ys) - 1 + h)


METHODS: dict[str, tuple[str, Callable[[Sequence[float], int], float]]] = {
    "naive": ("Last value repeated", lambda ys, h: ys[-1]),
    "mean": ("Average of all months", lambda ys, h: mean(ys)),
    "smoothing": ("Simple exponential smoothing", _ses),
    "trend": ("Theil-Sen trend line", _sen),
}


def forecast(ys: Sequence[float], horizon: int = 3, floor: float | None = 0.0, ceiling: float | None = None) -> dict[str, Any]:
    """The next months, by the method with the smallest error when each month is forecast from the ones before it only.
    A method replaces the last value repeated (naive) only when its error is at least 5% smaller. The interval is
    the root mean square error at that distance times Student's t for the number of trials, so few trials give a wide one."""
    n = len(ys)
    if n < MIN_FORECAST:
        return {"ok": False, "why": f"A forecast needs at least {MIN_FORECAST} months in a row with a figure; there are {n}."}
    if len(set(ys)) == 1:
        return {"ok": False, "why": "Every month has the same value, so there is no variation to learn an interval from."}
    start = max(5, n // 2)
    errors: dict[str, list[list[float]]] = {}
    for key, (_, f) in METHODS.items():
        errors[key] = [[ys[k + h - 1] - f(ys[:k], h) for k in range(start, n - h + 1)] for h in range(1, horizon + 1)]
    mae = {k: mean([abs(e) for per in v for e in per]) for k, v in errors.items()}
    best = min(METHODS, key=lambda k: (mae[k], list(METHODS).index(k)))
    if mae[best] > .95 * mae["naive"]:
        best = "naive"

    def clip(v: float) -> float:
        v = v if floor is None else max(v, floor)
        return v if ceiling is None else min(v, ceiling)
    points = []
    for h in range(1, horizon + 1):
        e = errors[best][h - 1]
        half = t_quantile(len(e)) * math.sqrt(mean([x * x for x in e]))
        mid = METHODS[best][1](ys, h)
        points.append({"ahead": h, "value": clip(mid), "low": clip(mid - half), "high": clip(mid + half), "trials": len(e)})
    return {"ok": True, "method": best, "method_name": METHODS[best][0], "points": points, "n": n, "mae": mae[best], "mae_naive": mae["naive"],
            "beats_naive": best != "naive", "methods": [{"name": METHODS[k][0], "mae": mae[k], "used": k == best} for k in METHODS]}
