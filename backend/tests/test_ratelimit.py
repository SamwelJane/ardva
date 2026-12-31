"""The in-process rate limit: a sliding window per key."""

from app.security.ratelimit import RateLimit


def test_sliding_window_per_key():
    lim = RateLimit(3, 60)
    assert [lim.allow("a", now=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert lim.allow("b", now=3)  # another key has its own window
    assert not lim.allow("a", now=59.9) and lim.allow("a", now=60.5)  # the first hit has left the window
