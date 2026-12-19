import unittest
from unittest.mock import Mock

from pagination import paginate_and_sort
from rate_limit import RateLimit


class PagingTests(unittest.TestCase):
    def test_pages(self):
        rows = [{"group": 1, "rank": r, "id": i} for i, r in [(3, 1), (2, 2), (1, 2)]]
        opts = dict(
            limit=1,
            sort_keys=[("group", "asc"), ("rank", "desc")],
            tie_breaker="id",
            allowed_sort_fields=["group", "rank", "id"],
            cursor_secret=b"test-only",
        )
        page = paginate_and_sort(rows, **opts)
        self.assertEqual(page["items"][0]["id"], 1)
        token = page["meta"]["next_cursor"]
        second = paginate_and_sort(rows[::-1], cursor=token, **opts)
        self.assertEqual(second["items"][0]["id"], 2)
        for invalid in (token + "x", "!", 1, token[:-1] + "!"):
            with self.assertRaises(ValueError):
                paginate_and_sort(rows, cursor=invalid, **opts)
        for change in (
            {"tie_breaker": "bad"},
            {"sort_keys": [("rank", "asc")]},
            {"cursor_secret": b"wrong"},
        ):
            with self.assertRaises(ValueError):
                paginate_and_sort(rows, cursor=token, **{**opts, **change})

    def test_limits(self):
        now = 0
        start = Mock()
        limiter = RateLimit(lambda env, start: [b"ok"], limit=1, window=3, clock=lambda: now)
        env = {"REMOTE_ADDR": "a"}
        self.assertEqual(limiter(env, start), [b"ok"])
        limiter(env, start)
        start.assert_called_once_with("429 Too Many Requests", [("Retry-After", "3")])
        self.assertEqual(limiter({"REMOTE_ADDR": "b"}, start), [b"ok"])
        now = 3
        self.assertEqual(limiter(env, start), [b"ok"])
        limiter.enabled = False
        self.assertEqual(limiter(env, start), [b"ok"])
