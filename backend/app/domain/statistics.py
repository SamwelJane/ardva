"""Process and quality statistics, written out so they can be checked by hand.

Individuals control chart (I-MR), as in ISO 7870-2 and Montgomery, Introduction
to Statistical Quality Control, section 6.4:
    centre      x̄ = mean of the baseline values
    MR̄         = mean of |x(i) - x(i-1)| over the baseline
    σ (within)  = MR̄ / d2, with d2 = 1.128 for moving ranges of two
    limits      x̄ ± 3σ (and ±1σ, ±2σ zones for the run rules)

Nelson rules (L. S. Nelson, Journal of Quality Technology 16(4), 1984). A rule
is reported at the point that completes it:
    1  one point more than 3σ from the centre
    2  nine points in a row on the same side of the centre
    3  six points in a row steadily increasing or decreasing
    4  fourteen points in a row alternating up and down
    5  two of three points in a row more than 2σ from the centre, same side
    6  four of five points in a row more than 1σ from the centre, same side
    7  fifteen points in a row within 1σ of the centre
    8  eight points in a row more than 1σ from the centre, either side

Capability:
    Cpk = min(USL - x̄, x̄ - LSL) / 3σ(within)   (one-sided when only one limit)
    Ppk = the same with the overall sample standard deviation s (n - 1)

Stability out-of-trend: a result is out of trend when it differs from the same
test's initial (month 0) result by more than the protocol's limit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

D2 = 1.128
MIN_BASELINE = 8  # fewer values give no meaningful limits

RULES = {
    1: "One point beyond 3σ",
    2: "Nine points in a row on one side of the centre",
    3: "Six points in a row steadily rising or falling",
    4: "Fourteen points in a row alternating up and down",
    5: "Two of three points beyond 2σ on one side",
    6: "Four of five points beyond 1σ on one side",
    7: "Fifteen points in a row within 1σ",
    8: "Eight points in a row beyond 1σ on either side",
}


@dataclass(frozen=True)
class Limits:
    centre: float
    sigma: float
    n: int

    def zone(self, k: float) -> tuple[float, float]:
        return self.centre - k * self.sigma, self.centre + k * self.sigma


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def stdev(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def individuals_limits(xs: Sequence[float]) -> Limits | None:
    """Centre and within sigma of an individuals chart; None below MIN_BASELINE values."""
    if len(xs) < MIN_BASELINE:
        return None
    mr = [abs(b - a) for a, b in zip(xs, xs[1:])]
    return Limits(centre=mean(xs), sigma=mean(mr) / D2, n=len(xs))


def nelson(xs: Sequence[float], lim: Limits) -> dict[int, list[int]]:
    """Rules broken, by the index of the point that completes them."""
    c, s = lim.centre, lim.sigma
    out: dict[int, list[int]] = {}

    def flag(i: int, rule: int) -> None:
        if rule not in out.setdefault(i, []):
            out[i].append(rule)

    side = [0 if x == c else (1 if x > c else -1) for x in xs]
    for i, x in enumerate(xs):
        if s > 0 and abs(x - c) > 3 * s:
            flag(i, 1)
        if i >= 8 and side[i] != 0 and all(side[j] == side[i] for j in range(i - 8, i + 1)):
            flag(i, 2)
        if i >= 5:
            w = xs[i - 5:i + 1]
            d = [b - a for a, b in zip(w, w[1:])]
            if all(v > 0 for v in d) or all(v < 0 for v in d):
                flag(i, 3)
        if i >= 13:
            w = xs[i - 13:i + 1]
            d = [b - a for a, b in zip(w, w[1:])]
            if all(v != 0 for v in d) and all(d[j] * d[j + 1] < 0 for j in range(len(d) - 1)):
                flag(i, 4)
        if s > 0:
            for rule, k, need, size in ((5, 2, 2, 3), (6, 1, 4, 5)):
                if i >= size - 1:
                    w = xs[i - size + 1:i + 1]
                    for sgn in (1, -1):
                        if sgn * (x - c) > k * s and sum(1 for v in w if sgn * (v - c) > k * s) >= need:
                            flag(i, rule)
            if i >= 14 and all(abs(v - c) < s for v in xs[i - 14:i + 1]):
                flag(i, 7)
            if i >= 7 and all(abs(v - c) > s for v in xs[i - 7:i + 1]) and len({side[j] for j in range(i - 7, i + 1)}) == 2:
                flag(i, 8)
    return out


def cpk(xs: Sequence[float], lsl: float | None, usl: float | None, sigma: float) -> float | None:
    if sigma <= 0 or (lsl is None and usl is None) or not xs:
        return None
    m = mean(xs)
    sides = [v for v in ((usl - m) if usl is not None else None, (m - lsl) if lsl is not None else None) if v is not None]
    return min(sides) / (3 * sigma)


def stability_out_of_trend(initial: float, value: float, limit: float) -> bool:
    return abs(value - initial) > limit


def process_check(prior: Sequence[float], value: float) -> tuple[Limits | None, list[int]]:
    """Limits from the earlier values and the rules the new value completes."""
    lim = individuals_limits(prior)
    if lim is None:
        return None, []
    series = list(prior) + [value]
    return lim, sorted(nelson(series, lim).get(len(series) - 1, []))


def trend_summary(values: Sequence[float], lsl: float | None, usl: float | None, window: int = 30) -> dict:
    """What the trend chart shows. Each point is judged as it was when recorded: against limits from
    up to `window` batches before it (process_check), so the chart and the out-of-trend records agree.
    The limits drawn are those the latest batch was judged against; capability uses every value."""
    flags: dict[int, list[int]] = {}
    for i in range(len(values)):
        _, rules = process_check(values[max(0, i - window):i], values[i])
        if rules:
            flags[i] = rules
    base = values[max(0, len(values) - 1 - window):len(values) - 1]
    lim = individuals_limits(base)
    within = individuals_limits(values)
    return {
        "n": len(values),
        "baseline": len(base) if lim else 0,
        "centre": lim.centre if lim else None,
        "sigma": lim.sigma if lim else None,
        "ucl": lim.zone(3)[1] if lim else None,
        "lcl": lim.zone(3)[0] if lim else None,
        "cpk": cpk(values, lsl, usl, within.sigma) if within else None,
        "ppk": cpk(values, lsl, usl, stdev(values)) if len(values) >= MIN_BASELINE else None,
        "flags": flags,
        "min_points": MIN_BASELINE,
    }
