import unittest

import summarize


def row(p50, attempt, label="os"):
    return {"test": "search", "label": label, "profile": "matched", "query": "match", "clients": 1, "pass": attempt, "p50_ms": p50, "p95_ms": p50 * 2, "p99_ms": p50 * 3, "qps": 10.0, "requests": 5, "errors": 0}


class SummaryTest(unittest.TestCase):
    def test_median_across_passes_with_spread(self):
        result = summarize.collapse([row(3, 1), row(1, 2), row(2, 3)])
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]["p50_ms"], result[0]["p50_min"], result[0]["p50_max"]), (2, 1, 3))
        self.assertEqual(result[0]["requests"], 15)

    def test_runs_are_not_mixed(self):
        self.assertEqual(len(summarize.collapse([row(1, 1), row(5, 1, "es9")])), 2)

    def test_zero_match_time_ranges_and_mixed_sorts_are_dropped(self):
        rows = [{"query": "range_histogram"}, {"query": "range_histogram", "sample_hits": 10000}, {"query": "sort_timestamp"}, {"query": "match"}]
        self.assertEqual(summarize.usable(rows), rows[1:2] + rows[3:])

    def test_reruns_belong_to_their_profile_but_the_repeat_stays_separate(self):
        self.assertEqual(summarize.run_name("raw/out-es9-oob-fix.jsonl"), "es9-oob")
        self.assertEqual(summarize.run_name("raw/out-es9-oob-sort.jsonl"), "es9-oob")
        self.assertEqual(summarize.run_name("raw/out-es9-matched-repeat.jsonl"), "es9-matched-repeat")


if __name__ == "__main__":
    unittest.main()
