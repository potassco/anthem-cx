"""
Test cases for main application functionality.
"""

import os
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from anthem_cx.__main__ import main
from anthem_cx.utils import logging
from anthem_cx.utils.parser import get_parser


class TestMain(TestCase):
    """
    Test cases for main application functionality.
    """

    def test_parser(self) -> None:
        """
        Test the parser.
        """
        parser = get_parser()
        ret = parser.parse_args(["--log", "info", "left", "right", "user_guide"])
        self.assertEqual(ret.log, logging.INFO)

    def test_reports_anthem_cx_error_cleanly(self) -> None:
        """
        A user-facing error exits with code 1 and a clean message (no traceback).
        """
        fd, guide = tempfile.mkstemp(suffix=".ug")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("input: a/0.\noutput: b/0.\n")

        argv = ["anthem-cx", "/nonexistent/left.lp", "/nonexistent/right.lp", guide]
        try:
            with (
                patch.object(sys, "argv", argv),
                redirect_stderr(StringIO()),
                self.assertRaises(SystemExit) as cm,
            ):
                main()
        finally:
            os.unlink(guide)

        # the AnthemCXError is caught and turned into a clean exit, not a traceback
        self.assertEqual(cm.exception.code, 1)

    def test_reports_grounding_error_cleanly(self) -> None:
        """
        A program that cannot be grounded exits with code 1 and a clean message (no traceback).
        """
        files = {
            "left.lp": "o :- p(X).\np(X) :- X > 1.\n",
            "right.lp": "o :- i.\n",
            "guide.ug": "input: i/0.\noutput: o/0.\n",
        }
        for uniqueness in ["auto", "fail"]:
            with self.subTest(uniqueness=uniqueness), tempfile.TemporaryDirectory() as tmp:
                for name, content in files.items():
                    with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                        f.write(content)
                argv = ["anthem-cx", *(os.path.join(tmp, name) for name in files), "-u", uniqueness]
                with (
                    patch.object(sys, "argv", argv),
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()),
                    self.assertLogs("main", level="ERROR") as logs,
                    self.assertRaises(SystemExit) as cm,
                ):
                    main()

                # the AnthemCXError is logged and turned into a clean exit, not a traceback
                self.assertEqual(cm.exception.code, 1)
                self.assertIn("could not ground the counterexample program", "\n".join(logs.output))

    def test_resumes_guess_and_check_at_domain_size(self) -> None:
        """
        After a failed local uniqueness check, the search resumes at the domain size parameter.

        The search resumes at the domain size parameter of the potential counterexample, not at its size.
        Every counterexample uses the program constant 1, which belongs to the domain already for the
        domain size parameter 0, so its size is 1. The private choice of the right program makes the
        local uniqueness check fail. Resuming at the size 1 would exceed the maximum domain size 0 and
        miss the counterexample.
        """
        files = {
            "left.lp": "o :- i(1).\n",
            "right.lp": "{ a(X) : i(X) }.\no :- a(X), X != 1.\n",
            "guide.ug": "input: i/1.\noutput: o/0.\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in files.items():
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                    f.write(content)
            argv = ["anthem-cx", *(os.path.join(tmp, name) for name in files), "--max", "0"]
            out = StringIO()
            with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(StringIO()):
                main()

        self.assertIn("Found a counterexample of size 1 in the forward direction", out.getvalue())
