"""Word attachments: the LibreOffice call, with fake converters only."""

import hashlib
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from familiekilder import live_attachments, pdf_windows
from familiekilder.core import FamiliekilderError


class WordConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "oppdiktet-skriv.docx"
        self.source.write_bytes(b"fictional docx bytes")
        self.work = self.root / ".private/work"
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_run(self, args, **kwargs):
        name = Path(args[0]).name
        self.calls.append((name, kwargs["env"]))
        stdout = b""
        if name == "soffice":
            temp = Path(kwargs["env"]["TMPDIR"])
            self.assertTrue(temp.is_dir())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(temp.stat().st_mode), 0o700)
            outdir = Path(args[args.index("--outdir") + 1])
            (outdir / (self.source.stem + ".pdf")).write_bytes(b"%PDF-fictional")
        elif name == "pdfinfo":
            stdout = b"Pages:          1\n"
        elif name == "pdftoppm":
            Path(args[-1]).with_suffix(".png").write_bytes(b"fictional png")
        elif name == "pdftotext":
            stdout = "Oppdiktet juleverksted på fredag".encode()
        return subprocess.CompletedProcess(args, 0, stdout, b"")

    def test_libreoffice_gets_a_private_temp_directory_inside_the_work_directory(self):
        with (
            patch.object(live_attachments, "_executable", side_effect=lambda name: name),
            patch.object(live_attachments.subprocess, "run", side_effect=self.fake_run),
        ):
            pages = live_attachments.render(
                self.source,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                self.work,
            )
        self.assertEqual(pages[0]["text"], "Oppdiktet juleverksted på fredag")
        environments = dict(self.calls)
        self.assertEqual(environments["soffice"]["TMPDIR"], str(self.work / "tmp"))
        # Only LibreOffice gets its own TMPDIR; the Poppler tools keep the environment.
        self.assertEqual(environments["pdfinfo"].get("TMPDIR"), os.environ.get("TMPDIR"))

    def test_windows_run_omits_posix_umask(self):
        seen = []

        def fake_run(args, **kwargs):
            seen.append(kwargs)
            return subprocess.CompletedProcess(args, 0, b"ok", b"")

        with (
            patch.object(live_attachments.sys, "platform", "win32"),
            patch.object(live_attachments.subprocess, "run", side_effect=fake_run),
        ):
            output = live_attachments._run(["soffice", "--version"])
        self.assertEqual(output, "ok")
        self.assertNotIn("umask", seen[0])

    def test_windows_pdf_runner_omits_posix_process_group_and_kills_on_timeout(self):
        seen = []

        class HangingProcess:
            pid = 99999
            returncode = None

            def __init__(self):
                self.killed = 0
                self.waited = 0

            def poll(self):
                return None

            def kill(self):
                self.killed += 1
                self.returncode = -1

            def wait(self):
                self.waited += 1
                return self.returncode

        proc = HangingProcess()

        def fake_popen(args, **kwargs):
            seen.append((args, kwargs))
            return proc

        pdf_windows.ensure_private_directory(self.work)
        target = self.work / "out.txt"
        with (
            patch.object(pdf_windows.sys, "platform", "win32"),
            patch.object(pdf_windows.subprocess, "Popen", side_effect=fake_popen),
            self.assertRaises(FamiliekilderError),
        ):
            pdf_windows._run_file(["pdfinfo", "doc.pdf"], target, self.work, deadline=0.0)
        self.assertNotIn("umask", seen[0][1])
        self.assertNotIn("start_new_session", seen[0][1])
        self.assertEqual((proc.killed, proc.waited), (1, 1))

    def test_pdf_windows_reads_pages_and_window_with_mocked_poppler(self):
        pdf_path = self.root / "fictional.pdf"
        raw_pdf = b"%PDF-1.4\n%fictional\n"
        pdf_path.write_bytes(raw_pdf)
        digest = hashlib.sha256(raw_pdf).hexdigest()
        work = self.root / ".private/pdf-work"

        class DoneProcess:
            pid = 12345
            returncode = 0

            def poll(self):
                return 0

            def wait(self):
                return 0

        def fake_popen(args, **kwargs):
            tool = Path(args[0]).name
            out = kwargs["stdout"]
            if tool == "pdfinfo":
                out.write(b"Pages:          2\n")
            elif tool == "pdftotext":
                out.write("Første oppdiktede side".encode("utf-8"))
            elif tool == "pdftoppm":
                Path(args[-1] + ".png").write_bytes(b"\x89PNG\r\n\x1a\nfictional")
            out.flush()
            return DoneProcess()

        with (
            patch.object(pdf_windows, "_executable", side_effect=lambda name: name),
            patch.object(pdf_windows.subprocess, "Popen", side_effect=fake_popen),
        ):
            reader = pdf_windows.PDFWindows(pdf_path, work, digest)
            window, image = reader.window(1, 0)
        self.assertEqual(reader.page_count, 2)
        self.assertTrue(reader.original_matches())
        self.assertTrue(window["readable"])
        self.assertEqual(window["text"], "Første oppdiktede side")
        self.assertTrue(window["image_included"])
        self.assertEqual(image, work / "1.png")


if __name__ == "__main__":
    unittest.main()
