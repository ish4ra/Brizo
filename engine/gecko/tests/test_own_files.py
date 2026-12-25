import contextlib
import io
import os
import shutil
import tempfile
import unittest

import mock_firefox as mock
import own_files


class OwnFiles(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = own_files.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_every_file_exists_here(self):
        for name, source in own_files.FILES.items():
            self.assertTrue(os.path.isfile(os.path.join(mock.GECKO, *source.split("/"))), name)
            self.assertNotIn(name, own_files.UNWANTED)

    def test_copy_then_check(self):
        self.assertEqual(self.run_main("copy", self.root), (0, "", ""))
        self.assertEqual(self.run_main("check", self.root), (0, "", ""))
        self.assertEqual(sorted(mock.contents(self.root)), sorted(own_files.FILES))
        self.assertEqual(self.run_main("list"), (0, "\n".join(own_files.FILES) + "\n", ""))

    def test_missing_and_unwanted_files(self):
        code, _, problem = self.run_main("check", self.root)
        self.assertEqual((code, problem.count("::error::")), (1, len(own_files.FILES)))
        own_files.copy(self.root)
        mock.write(self.root, "distribution/policies.json", "{}")
        self.assertEqual(self.run_main("check", self.root), (1, "", "::error::distribution/policies.json must not be there\n"))

    def test_wrong_use(self):
        for argv in ((), ("copy",), ("list", "x"), ("remove", self.root)):
            code, _, usage = self.run_main(*argv)
            self.assertEqual(code, 2)
            self.assertIn("own_files.py check <folder>", usage)


if __name__ == "__main__":
    unittest.main()
