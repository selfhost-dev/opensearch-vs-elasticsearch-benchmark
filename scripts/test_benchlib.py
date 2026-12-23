import json
import unittest

import benchlib


class PercentileTest(unittest.TestCase):
    def test_nearest_rank(self):
        values = list(range(1, 101))
        self.assertEqual(benchlib.percentile(values, 50), 50)
        self.assertEqual(benchlib.percentile(values, 95), 95)
        self.assertEqual(benchlib.percentile(values, 99), 99)

    def test_unsorted_and_single(self):
        self.assertEqual(benchlib.percentile([9, 1, 5], 50), 5)
        self.assertEqual(benchlib.percentile([7], 99), 7)


class RecallTest(unittest.TestCase):
    def test_counts_overlap_at_k(self):
        self.assertEqual(benchlib.recall([[1, 2, 9]], [[1, 2, 3]], 3), 2 / 3)

    def test_missing_hits_lower_recall(self):
        self.assertEqual(benchlib.recall([[1]], [[1, 2]], 2), 0.5)


class BulkBodyTest(unittest.TestCase):
    def test_every_document_gets_an_action_line(self):
        body = benchlib.bulk_body([b'{"a":1}\n', b'{"a":2}'])
        lines = body.decode().splitlines()
        self.assertEqual([json.loads(line) for line in lines], [{"index": {}}, {"a": 1}, {"index": {}}, {"a": 2}])
        self.assertTrue(body.endswith(b"\n"))


class QueryTest(unittest.TestCase):
    def test_same_seed_gives_same_requests(self):
        first = [benchlib.make_query("range_histogram", benchlib.rng(3), (0, 1000000)) for _ in range(2)]
        self.assertEqual(first[0], first[1])

    def test_sort_directions_are_separate_query_types(self):
        for name, order in (("sort_newest", "desc"), ("sort_oldest", "asc")):
            self.assertEqual(benchlib.make_query(name, benchlib.rng(1), (0, 1))["sort"], [{"@timestamp": order}])

    def test_filtered_aggregation_limits_the_documents(self):
        query = benchlib.make_query("terms_agg_filtered", benchlib.rng(1), (0, 1000))
        window = query["query"]["range"]["@timestamp"]
        self.assertEqual(window["lt"] - window["gte"], 250)
        self.assertEqual(query["aggs"], benchlib.make_query("terms_agg", benchlib.rng(1), (0, 1000))["aggs"])

    def test_time_bounds_are_declared_as_seconds(self):
        for name in ("range_histogram", "terms_agg_filtered"):
            window = benchlib.make_query(name, benchlib.rng(1), (0, 1000))["query"]["range"]["@timestamp"]
            self.assertEqual(window["format"], "epoch_second")

    def test_all_query_types_build(self):
        for name in benchlib.QUERY_TYPES:
            self.assertIn("size", benchlib.make_query(name, benchlib.rng(1), (0, 1000000)))


if __name__ == "__main__":
    unittest.main()
