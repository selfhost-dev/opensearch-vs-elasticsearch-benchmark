import hashlib
import os
import tempfile
import unittest
from unittest import mock

import download

GOOD = b"good data"
DIGEST = hashlib.sha256(GOOD).hexdigest()


class FetchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.path = os.path.join(folder.name, "data.bin")

    def serve(self, content):
        def fake_curl(command, check):
            with open(command[command.index("-o") + 1], "wb") as handle:
                handle.write(content)

        return mock.patch("download.subprocess.run", side_effect=fake_curl)

    def read(self):
        with open(self.path, "rb") as handle:
            return handle.read()

    def test_a_matching_download_is_kept(self):
        with self.serve(GOOD):
            download.fetch("https://example.com/data.bin", self.path, DIGEST)
        self.assertEqual(self.read(), GOOD)
        self.assertEqual(os.listdir(self.folder), ["data.bin"])

    def test_a_changed_download_is_never_put_in_place(self):
        with self.serve(b"tampered"), self.assertRaisesRegex(SystemExit, "checksum"):
            download.fetch("https://example.com/data.bin", self.path, DIGEST)
        self.assertFalse(os.path.exists(self.path))

    def test_a_partial_file_from_an_earlier_run_is_replaced(self):
        with open(self.path, "wb") as handle:
            handle.write(b"good")
        with self.serve(GOOD):
            download.fetch("https://example.com/data.bin", self.path, DIGEST)
        self.assertEqual(self.read(), GOOD)

    def test_a_valid_file_is_not_downloaded_again(self):
        with open(self.path, "wb") as handle:
            handle.write(GOOD)
        with self.serve(b"tampered") as curl:
            download.fetch("https://example.com/data.bin", self.path, DIGEST)
        curl.assert_not_called()


if __name__ == "__main__":
    unittest.main()
