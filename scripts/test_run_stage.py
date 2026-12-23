import os
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_stage.sh")


class RunStageTest(unittest.TestCase):
    def test_names_that_could_leave_the_folder_are_refused(self):
        for label, profile, suffix in (("../es9", "oob", ""), ("es9", "a/b", ""), ("es9", "oob", "/../x"), ("es9", "$(id)", "")):
            with self.subTest(label=label, profile=profile, suffix=suffix), tempfile.TemporaryDirectory() as folder:
                done = subprocess.run(["bash", SCRIPT, label, profile, "0", "elasticsearch", suffix], cwd=folder, capture_output=True, text=True)
                self.assertEqual(done.returncode, 2)
                self.assertIn("letters, digits", done.stderr)
                self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
