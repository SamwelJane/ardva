"""The analysis statistics against published or hand-worked values."""

import math

import pytest

from app.domain import inference as s


def near(a, b, tol=1e-3):
    return a == pytest.approx(b, abs=tol)


def test_student_t_matches_the_printed_table():
    for df, t in ((1, 12.706), (4, 2.776), (10, 2.228), (30, 2.042), (120, 1.980)):
        assert near(s.t_quantile(df), t)
    assert near(s.t_two_sided(2.228, 10), .05, 1e-4) and near(s.t_two_sided(0, 7), 1)


def test_garwood_interval_matches_the_published_table():
    for k, low, high in ((0, 0, 3.689), (1, .0253, 5.572), (5, 1.623, 11.668), (10, 4.795, 18.390)):
        r = s.poisson_rate(k, 1, 1)
        assert near(1 - math.exp(-low), r["chance_low"]) and near(1 - math.exp(-high), r["chance_high"])
    r = s.poisson_rate(6, 365, 30)  # six failures in a year: 1 - exp(-6*30/365)
    assert near(r["chance"], 1 - math.exp(-6 * 30 / 365), 1e-12)


def test_quantiles_histogram_and_outliers():
    xs = [1, 2, 3, 4]
    assert s.quantile(xs, .25) == 1.75 and s.quantile(xs, .5) == 2.5
    h = s.histogram([1.0, 1.1, 2.0, 2.9, 3.0, 3.2, 5.0, 4.4])
    assert sum(b["n"] for b in h) == 8 and all(b["to"] > b["from"] for b in h)
    assert sum(b["n"] for b in s.histogram([99.1, 99.2, 99.3, 100.7])) == 4
    assert s.histogram([0, 0, 50, 100, 100, 100])[-1]["to"] == 100 and sum(b["n"] for b in s.histogram([0, 0, 50, 100, 100, 100])) == 6
    o = s.outliers([10, 11, 12, 11, 10, 12, 11, 40])
    assert [p["index"] for p in o["points"]] == [7] and o["points"][0]["far"]
    assert s.outliers([1, 2, 3]) is None


def test_mann_kendall_by_hand():
    # 1..10 rising: S = 45, var = 10*9*25/18 = 125, z = 44/sqrt(125)
    r = s.mann_kendall(range(10), range(10))
    assert r["s"] == 45 and near(r["z"], 44 / math.sqrt(125), 1e-12) and r["direction"] == "rising" and r["slope"] == 1
    flat = s.mann_kendall(range(8), [5] * 8)
    assert flat["s"] == 0 and flat["p"] == 1 and flat["direction"] == "none"
    assert s.mann_kendall(range(7), range(7)) is None
    # a missing month keeps its gap: the slope is per month, not per point
    assert s.theil_sen([0, 1, 3, 4], [0, 2, 6, 8])[0] == 2


def test_least_squares_on_anscombe_first_set():
    x = [10, 8, 13, 9, 11, 14, 6, 4, 12, 7, 5]
    y = [8.04, 6.95, 7.58, 8.81, 8.33, 9.96, 7.24, 4.26, 10.84, 4.82, 5.68]
    r = s.line(x, y)
    assert near(r["slope"], .5001, 1e-4) and near(r["intercept"], 3.0001, 1e-4) and near(r["r2"], .6665, 1e-4)
    assert near((r["high"] - r["low"]) / 2, 2.262 * .1179, 1e-3)  # published standard error of the slope


def test_spearman_with_and_without_ties():
    iq = [106, 100, 86, 101, 99, 103, 97, 113, 112, 110]
    tv = [7, 27, 2, 50, 28, 29, 20, 12, 6, 17]
    r = s.spearman(iq, tv)  # the textbook example: -29/165
    assert near(r["rho"], -29 / 165, 1e-12) and near(r["p"], .627, 2e-3)
    assert s.spearman([1] * 12, range(12)) is None
    assert s.spearman(range(12), range(12))["rho"] == 1


def test_welch_by_hand():
    a, b = [1, 2, 3, 4, 5], [3, 5, 7, 9, 11]
    r = s.welch(a, b)  # difference 4, variances 2.5 and 10, se = sqrt(.5 + 2), df = 6.25/(.0625 + 1) = 5.88
    assert r["difference"] == 4 and near(r["high"] - r["difference"], s.t_quantile(6.25 / 1.0625) * math.sqrt(2.5), 1e-9)
    assert near(r["p"], .0450, 2e-3)
    assert s.welch([1, 2], b) is None


def test_anderson_darling_tells_normal_from_skewed():
    from statistics import NormalDist
    normal = [NormalDist(100, 2).inv_cdf((i + .5) / 40) for i in range(40)]
    skewed = [math.exp(v / 2) for v in [NormalDist(0, 3).inv_cdf((i + .5) / 40) for i in range(40)]]
    assert s.anderson_darling(normal)["p"] > .9 and s.anderson_darling(skewed)["p"] < .001


def test_pareto_adds_up():
    p = s.pareto([("a", 5), ("b", 15), ("c", 30)])
    assert [x["label"] for x in p] == ["c", "b", "a"] and p[0]["cumulative"] == 60 and p[-1]["cumulative"] == 100


def test_forecast_is_withheld_or_honest():
    assert not s.forecast([1] * 9)["ok"] and "9" in s.forecast([1] * 9)["why"]
    assert not s.forecast([4] * 14)["ok"]
    up = s.forecast([2 * i + (.3 if i % 2 else 0) for i in range(14)])
    assert up["method"] == "trend" and near(up["points"][0]["value"], 28.15, .5)
    assert up["points"][0]["low"] < up["points"][0]["value"] < up["points"][0]["high"]
    top = s.forecast([90 + i for i in range(10)], ceiling=100)
    assert max(p["high"] for p in top["points"]) <= 100
    # no method is much better than repeating the last value on a random walk, so the simple one is kept
    walk = [0, 1, 0, 1, 2, 1, 2, 3, 4, 3, 4, 5, 4, 5]
    f = s.forecast(walk)
    assert f["beats_naive"] == (f["mae"] <= .95 * f["mae_naive"])
