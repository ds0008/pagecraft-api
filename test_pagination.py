import unittest

from pagination import paginate_and_sort


SAMPLE = [
    {"id": 1, "name": "charlie", "score": 30},
    {"id": 2, "name": "alice", "score": 90},
    {"id": 3, "name": "bob", "score": 60},
]


class TestPagination(unittest.TestCase):
    def test_sort_and_paginate(self):
        first = paginate_and_sort(SAMPLE, limit=2, cursor=0, sort_by="name", allowed_sort_fields=["name", "score"])
        self.assertEqual([r["name"] for r in first["items"]], ["alice", "bob"])
        self.assertTrue(first["meta"]["has_more"])
        self.assertEqual(first["meta"]["next_cursor"], 2)

        second = paginate_and_sort(SAMPLE, limit=2, cursor=2, sort_by="name", allowed_sort_fields=["name", "score"])
        self.assertEqual([r["name"] for r in second["items"]], ["charlie"])
        self.assertFalse(second["meta"]["has_more"])
        self.assertIsNone(second["meta"]["next_cursor"])

    def test_descending_sort_and_limit_cap(self):
        res = paginate_and_sort(SAMPLE, limit=500, max_limit=2, sort_by="score", sort_dir="desc", allowed_sort_fields=["score"])
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(res["items"][0]["score"], 90)
        self.assertEqual(res["meta"]["limit"], 2)

    def test_empty_results(self):
        res = paginate_and_sort([], limit=10)
        self.assertEqual(res["items"], [])
        self.assertEqual(res["meta"]["total"], 0)
        self.assertFalse(res["meta"]["has_more"])

    def test_invalid_sort_field_rejected(self):
        with self.assertRaises(ValueError):
            paginate_and_sort(SAMPLE, sort_by="secret", allowed_sort_fields=["name"])

    def test_invalid_cursor_or_direction_rejected(self):
        with self.assertRaises(ValueError):
            paginate_and_sort(SAMPLE, cursor=-1)
        with self.assertRaises(ValueError):
            paginate_and_sort(SAMPLE, sort_dir="sideways")

    def test_page_uses_capped_limit_and_filtered_total(self):
        result = paginate_and_sort(
            SAMPLE, page=2, limit=50, max_limit=1, max_offset=1,
            filters=[("score", "gte", 60)], allowed_filter_fields=["score"],
            sort_by="score", allowed_sort_fields=["score"], fields=["id"],
        )
        self.assertEqual(result["items"], [{"id": 2}])
        self.assertEqual(result["meta"], {
            "total": 2, "limit": 1, "cursor": 1, "next_cursor": None,
            "has_more": False, "current_page": 2, "total_pages": 2,
        })

    def test_partial_and_empty_pages(self):
        for items, page, pages, expected in (
            (SAMPLE, 2, 2, SAMPLE[2:]), (SAMPLE, 3, 2, []), ([], 1, 0, []),
        ):
            result = paginate_and_sort(items, page=page, limit=2)
            self.assertEqual(result["items"], expected)
            self.assertEqual(result["meta"]["current_page"], page)
            self.assertEqual(result["meta"]["total_pages"], pages)
        self.assertNotIn("current_page", paginate_and_sort(SAMPLE)["meta"])

    def test_invalid_page_options(self):
        for options in ({"page": 0}, {"page": True}, {"page": 1.5}, {"max_limit": 0},
                        {"max_offset": -1}, {"max_offset": False}, {"max_offset": 1.5},
                        {"page": 2, "cursor": 1}, {"page": 2, "cursor_secret": b"test"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                paginate_and_sort(SAMPLE, **options)

    def test_offset_boundary_and_next_cursor(self):
        first = paginate_and_sort(SAMPLE, max_offset=1, limit=1)
        self.assertEqual(first["meta"]["next_cursor"], 1)
        second = paginate_and_sort(SAMPLE, cursor=1, max_offset=1, limit=1)
        self.assertTrue(second["meta"]["has_more"])
        self.assertIsNone(second["meta"]["next_cursor"])
        self.assertEqual(paginate_and_sort(SAMPLE, max_offset=0)["items"], SAMPLE)

    def test_deep_requests_rejected_before_iteration(self):
        def records():
            self.fail("read input before checking offset")
            yield {}

        token = paginate_and_sort(SAMPLE, cursor_secret=b"test", limit=2)["meta"]["next_cursor"]
        for options in ({"cursor": 2}, {"page": 2}, {"cursor": token, "cursor_secret": b"test"}):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "max_offset=1"):
                paginate_and_sort(records(), max_offset=1, limit=2, **options)


if __name__ == "__main__":
    unittest.main()
