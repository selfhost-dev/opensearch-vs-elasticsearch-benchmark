import unittest
from unittest import mock

import benchlib


class IdleShard(benchlib.Client):
    def __init__(self):
        self.visible = 10

    def call(self, method, path, body=None):
        if path.endswith("/_refresh"):
            self.visible = 1
        if "_stats/segments" in path:
            return {"_all": {"primaries": {"segments": {"count": self.visible}}}}
        if "_stats/merge" in path:
            return {"_all": {"primaries": {"merges": {"current": 0}}}}
        return {}


class ForceMergeTest(unittest.TestCase):
    def test_finishes_on_an_idle_shard_that_only_refreshes_on_request(self):
        clock = iter(range(0, 100000, 100))
        with mock.patch("benchlib.time.sleep"), mock.patch("benchlib.time.time", lambda: next(clock)):
            IdleShard().force_merge("logs")


if __name__ == "__main__":
    unittest.main()
