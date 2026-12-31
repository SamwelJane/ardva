"""Process statistics against figures worked by hand (shown in each test)."""

import math

from app.domain.statistics import (Limits, cpk, individuals_limits, nelson, process_check, stability_out_of_trend, stdev,
                                   trend_summary)

BASE = [10, 12, 11, 13, 12, 11, 10, 12]


def close(a, b, tol=1e-6):
    return abs(a - b) < tol


def test_individuals_limits_by_hand():
    # mean = 91 / 8 = 11.375; moving ranges 2,1,2,1,1,1,2 -> MR̄ = 10/7 = 1.428571; σ = 1.428571 / 1.128 = 1.266464
    lim = individuals_limits(BASE)
    assert close(lim.centre, 11.375)
    assert close(lim.sigma, (10 / 7) / 1.128)
    lcl, ucl = lim.zone(3)
    assert close(ucl, 15.174392, 1e-6) and close(lcl, 7.575608, 1e-6)


def test_too_few_points_give_no_limits():
    assert individuals_limits(BASE[:7]) is None
    assert process_check(BASE[:7], 99) == (None, [])


def test_capability_by_hand():
    lim = individuals_limits(BASE)
    # Cpk = min(14 - 11.375, 11.375 - 8) / (3 × 1.266464) = 2.625 / 3.799392 = 0.690900
    assert close(cpk(BASE, 8, 14, lim.sigma), 2.625 / (3 * (10 / 7) / 1.128))
    # s = sqrt(Σ(x - x̄)² / 7) = sqrt(7.875 / 7) = 1.060660; Ppk = 2.625 / 3.181981 = 0.824958
    assert close(stdev(BASE), math.sqrt(7.875 / 7))
    assert close(cpk(BASE, 8, 14, stdev(BASE)), 2.625 / (3 * math.sqrt(7.875 / 7)))
    assert close(cpk(BASE, None, 14, 1.0), (14 - 11.375) / 3)
    assert cpk(BASE, None, None, 1.0) is None


def test_rule_1_beyond_three_sigma():
    lim, rules = process_check(BASE, 16.5)  # UCL 15.17
    assert rules == [1]
    assert process_check(BASE, 15.0)[1] == []


def test_rule_2_nine_on_one_side():
    lim = Limits(centre=0, sigma=1, n=20)
    xs = [-0.5] + [0.3] * 9
    assert 2 in nelson(xs, lim)[9] and 8 not in nelson(xs, lim)


def test_rule_3_six_rising():
    lim = Limits(centre=0, sigma=10, n=20)
    assert 3 in nelson([0, 1, 2, 3, 4, 5], lim)[5]
    assert 5 not in nelson([0, 1, 2, 3, 4, 4], lim)


def test_rule_4_fourteen_alternating():
    lim = Limits(centre=0, sigma=10, n=20)
    xs = [(-1) ** i for i in range(14)]
    assert 4 in nelson(xs, lim)[13]
    assert 13 not in nelson(xs[:13], lim)


def test_rules_5_and_6_zones():
    lim = Limits(centre=0, sigma=1, n=20)
    assert 5 in nelson([2.5, 0, 2.2], lim)[2]
    assert 5 not in nelson([2.5, 0, -2.2], lim).get(2, [])
    assert 6 in nelson([1.5, 1.2, 0, 1.1, 1.3], lim)[4]


def test_rules_7_and_8():
    lim = Limits(centre=0, sigma=1, n=30)
    assert 7 in nelson([0.1, -0.1] * 7 + [0.2], lim)[14]
    xs = [1.5, -1.5, 1.4, -1.6, 1.2, -1.2, 1.3, -1.7]
    assert 8 in nelson(xs, lim)[7]


def test_stability_change_from_initial():
    assert stability_out_of_trend(100.4, 97.6, 2) and not stability_out_of_trend(100.4, 98.6, 2)


def test_trend_summary():
    # the ninth value is judged against the eight before it (UCL 15.174), as when it was recorded; over all nine the
    # outlier would widen its own limits (MR̄ = 14.5 / 8, UCL 16.764) and hide itself
    s = trend_summary(BASE + [16.5], 6, 18)
    assert s["n"] == 9 and s["flags"] == {8: [1]} and s["baseline"] == 8 and close(s["ucl"], 15.174392)
    # Cpk over all nine with σ(within) = (14.5 / 8) / 1.128: min(18 - 11.944, 11.944 - 6) / 3σ
    assert close(s["cpk"], min(18 - 107.5 / 9, 107.5 / 9 - 6) / (3 * (14.5 / 8) / 1.128))
    s = trend_summary(BASE, 8, 14)
    assert s["flags"] == {} and s["min_points"] == 8 and s["ucl"] is None, "seven earlier values give no limits for the eighth"
    assert close(s["cpk"], 0.690900, 1e-6)
    assert trend_summary(BASE[:3], 8, 14)["ucl"] is None
