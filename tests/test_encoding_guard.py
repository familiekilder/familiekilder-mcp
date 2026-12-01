"""The test runner fails a test file whose own code leaves out the text encoding.

Without an encoding, Python uses the system's default: UTF-8 on macOS and
Linux, often cp1252 on Windows. scripts/parallel_tests.py makes that mistake
fail the tests on every system; see "Tegnsett" in docs/adding-a-service.md.
These tests run the runner on a small made-up project, so a later change to
the runner cannot switch the check off unnoticed.
"""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "parallel_tests.py"
SETTING = '[tool.parallel_tests]\nencoding_errors = ["src", "tests"]\n'
READ_WITHOUT_ENCODING = (
    "from pathlib import Path\n\n\ndef read(path):\n    return Path(path).read_text()\n"
)
REPORT = "Tekst ble lest eller skrevet uten oppgitt tegnsett"


class EncodingGuardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.data = self.root / "data.txt"
        self.data.write_text("oppdiktet\n", encoding="utf-8")
        self.write("pyproject.toml", SETTING)
        # The project's own package, and a module outside the project's
        # folders, like an installed dependency. Both read the same way.
        self.write("src/own/__init__.py", READ_WITHOUT_ENCODING)
        self.write("vendor/other.py", READ_WITHOUT_ENCODING)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_test(self, body):
        test = self.write(
            "tests/test_made_up.py",
            "import subprocess\nimport sys\nimport unittest\n\n\n"
            "class MadeUp(unittest.TestCase):\n"
            "    def test_it(self):\n" + textwrap.indent(textwrap.dedent(body), " " * 8),
        )
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in {"PYTHONWARNINGS", "PYTHONWARNDEFAULTENCODING"}
        }
        environment["PYTHONPATH"] = os.pathsep.join(
            [str(self.root / "src"), str(self.root / "vendor")]
        )
        return subprocess.run(
            [sys.executable, str(RUNNER), "--jobs", "1", str(test)],
            cwd=self.root,
            env=environment,
            capture_output=True,
            text=True,
            # The runner writes to a pipe in the system's encoding.
            encoding="locale",
            timeout=120,
        )

    def test_own_code_without_encoding_fails_and_names_the_line(self):
        result = self.run_test(f"import own\nown.read({str(self.data)!r})\n")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(REPORT, result.stdout)
        # The line that left out the encoding, not the line in pathlib.
        self.assertIn(f"{Path('src', 'own', '__init__.py')}:5", result.stdout)

    def test_own_code_fails_even_when_it_catches_the_error(self):
        result = self.run_test(f"""
            import own
            try:
                own.read({str(self.data)!r})
            except Exception:
                pass
        """)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(REPORT, result.stdout)

    def test_code_outside_the_project_folders_does_not_fail(self):
        result = self.run_test(f"import other\nother.read({str(self.data)!r})\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn(REPORT, result.stdout)

    def test_a_python_program_the_test_starts_fails_too(self):
        result = self.run_test(f"""
            code = 'import own, sys; own.read(sys.argv[1])'
            subprocess.run([sys.executable, '-c', code, {str(self.data)!r}], check=True)
        """)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("EncodingWarning", result.stdout)

    def test_a_project_without_the_setting_runs_as_before(self):
        self.write("pyproject.toml", "")
        result = self.run_test(f"import own\nown.read({str(self.data)!r})\n")
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()
