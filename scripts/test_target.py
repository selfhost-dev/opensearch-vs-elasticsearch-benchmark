import os
import tempfile
import unittest
from unittest import mock

import benchlib


class TargetFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "es9.env")

    def write(self, text, mode=0o600):
        with open(self.path, "w") as handle:
            handle.write(text)
        os.chmod(self.path, mode)

    def test_reads_values_without_running_them_as_shell(self):
        self.write("URL=https://node:9200\nUSER=elastic\nPASSWORD=a$(id)='\"b #c\n")
        target = benchlib.read_target(self.path)
        self.assertEqual(target, {"URL": "https://node:9200", "USER": "elastic", "PASSWORD": "a$(id)='\"b #c"})

    def test_refuses_a_file_that_other_users_can_read(self):
        self.write("URL=https://node:9200\nUSER=u\nPASSWORD=p\n", mode=0o644)
        with self.assertRaisesRegex(SystemExit, "chmod 600"):
            benchlib.read_target(self.path)

    def test_refuses_missing_and_unknown_keys(self):
        self.write("URL=https://node:9200\nUSER=u\n")
        with self.assertRaisesRegex(SystemExit, "PASSWORD"):
            benchlib.read_target(self.path)
        self.write("URL=https://node:9200\nUSER=u\nPASSWORD=p\nPATH=/x\n")
        with self.assertRaisesRegex(SystemExit, "PATH"):
            benchlib.read_target(self.path)

    def test_errors_do_not_show_the_password(self):
        self.write("URL=https://node:9200\nUSER=u\nhunter2\n")
        with self.assertRaises(SystemExit) as caught:
            benchlib.read_target(self.path)
        self.assertNotIn("hunter2", str(caught.exception))


class TlsTest(unittest.TestCase):
    base = {"URL": "https://node:9200", "USER": "u", "PASSWORD": "p"}

    def test_certificates_are_checked_by_default(self):
        self.assertEqual(benchlib.tls_options(self.base), {"cert_reqs": "CERT_REQUIRED"})

    def test_a_private_ca_can_be_trusted(self):
        self.assertEqual(benchlib.tls_options({**self.base, "CA_CERT": "ca.crt"}), {"cert_reqs": "CERT_REQUIRED", "ca_certs": "ca.crt"})

    def test_the_check_is_skipped_only_on_request(self):
        self.assertEqual(benchlib.tls_options({**self.base, "INSECURE_TLS": "1"}), {"cert_reqs": "CERT_NONE"})
        self.assertEqual(benchlib.tls_options({**self.base, "INSECURE_TLS": "0"}), {"cert_reqs": "CERT_REQUIRED"})


class Node(benchlib.Client):
    def __init__(self, *indexes):
        self.indexes = set(indexes)

    def raw(self, method, path, body=None):
        index = path.strip("/")
        if index not in self.indexes:
            raise RuntimeError(f"{method} {path} 404 b''")
        if method == "DELETE":
            self.indexes.remove(index)
        return b"{}"


class ClearTest(unittest.TestCase):
    def test_an_existing_index_is_kept_without_the_flag(self):
        node = Node("logs")
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(SystemExit, "BENCH_ALLOW_DESTRUCTIVE=1"):
            node.clear("logs")
        self.assertEqual(node.indexes, {"logs"})

    def test_an_existing_index_is_dropped_with_the_flag(self):
        node = Node("logs", "other")
        with mock.patch.dict(os.environ, {"BENCH_ALLOW_DESTRUCTIVE": "1"}, clear=True):
            node.clear("logs")
        self.assertEqual(node.indexes, {"other"})

    def test_a_missing_index_needs_no_flag(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            Node().clear("logs")


if __name__ == "__main__":
    unittest.main()
