"""Reliability figures against hand-worked values (see app/domain/reliability.py)."""

import datetime as dt
import math

import pytest

from app.domain.reliability import summary, weibull_mrr

S = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def h(x):
    return S + dt.timedelta(hours=x)


def test_means_by_hand():
    # 1,000 h; breakdowns 100-104 h and 500-506 h: D = 10, MTBF = 990 / 2 = 495, MTTR = 5, A = 0.99
    s = summary([(h(100), h(104)), (h(500), h(506))], S, h(1000))
    assert (s["failures"], s["downtime_hours"], s["mtbf_hours"], s["mttr_hours"], s["availability"]) == (2, 10, 495, 5, 0.99)
    assert s["method"] == "means_only" and s["weibull_shape"] is None


def test_breakdowns_are_clipped_to_the_period():
    # a failure from -10 h to +5 h counts 5 h; one from 995 h to 1,010 h counts 5 h
    s = summary([(h(-10), h(5)), (h(995), h(1010))], S, h(1000))
    assert s["downtime_hours"] == 10 and s["failures"] == 2


def test_no_breakdowns():
    s = summary([], S, h(720))
    assert s["failures"] == 0 and s["availability"] == 1 and s["mtbf_hours"] is None


def test_weibull_median_rank_regression_by_hand():
    # t = 100..500 h. F = (i - 0.3) / 5.4 = .1296 .3148 .5 .6852 .8704
    # y = ln(-ln(1 - F)) = -1.9744 -0.9727 -0.3665 0.1448 0.7146 ; x = ln t = 4.6052 5.2983 5.7038 5.9915 6.2146
    # slope β = Sxy / Sxx = 1.6242 ; c = ȳ - β x̄ = -9.5254 ; η = exp(-c / β) = 352.45 h
    beta, eta = weibull_mrr([100, 200, 300, 400, 500])
    assert beta == pytest.approx(1.6242, abs=1e-4) and eta == pytest.approx(352.45, abs=0.01)
    assert weibull_mrr([100, 200, 300, 400]) is None, "fewer than five failures: means only"


def test_weibull_against_numpy():
    np = pytest.importorskip("numpy")
    ts = [35.0, 80.0, 120.0, 230.0, 260.0, 410.0, 640.0]
    n = len(ts)
    x = np.log(sorted(ts))
    y = np.log(-np.log(1 - (np.arange(1, n + 1) - 0.3) / (n + 0.4)))
    slope, c = np.polyfit(x, y, 1)
    beta, eta = weibull_mrr(ts)
    assert beta == pytest.approx(slope) and eta == pytest.approx(math.exp(-c / slope))
