"""
Tests for utils/solving.py.
"""

import os
from unittest import TestCase
from unittest.mock import patch

from anthem_cx.utils.data import Counterexample, Predicate
from anthem_cx.utils.errors import AnthemCXError
from anthem_cx.utils.solving import (
    _get_holds,
    _solve_gc_with_size,
    _solve_with_size,
    solve_for_counterexample,
    solve_gc_for_counterexample,
)

from .. import recording_control


class _FakeModel:
    """Minimal stand-in for a clingo Model that yields no symbols."""

    def symbols(self, **_kwargs: object) -> list[object]:
        """Return no symbols."""
        return []


class TestClingoWarnings(TestCase):
    """Tests that clingo reports no warnings about undefined atoms when solving."""

    def test_no_undefined_atom_warnings(self) -> None:
        """Undefined atoms in the (guess and) check programs do not make clingo report a message."""
        messages: list[str] = []
        with patch("anthem_cx.utils.solving.Control", recording_control(messages)):
            self.assertIsNotNone(_solve_with_size("a :- b.", True, 0, set(), set(), [], "n"))
        self.assertEqual(messages, [])

        # the guess and check solver uses clingo.Control directly
        with patch("clingo.Control", recording_control(messages)):
            solve_gc_for_counterexample(
                "{ a }. c :- d.", ":- a. e :- f.", None, None, {Predicate("a", 0)}, set(), 0, 0, [], "n"
            )
        self.assertEqual(messages, [])


class TestGetHolds(TestCase):
    """Tests for _get_holds."""

    def test_get_holds(self) -> None:
        """Generated holds rules match expected patterns; empty set returns only the #defined declaration."""
        self.assertEqual(_get_holds(set()), "#defined holds/1.")
        for preds, undo, expected in [
            ({Predicate("a", 0)}, False, "holds(a) :- a."),
            ({Predicate("p", 1)}, False, "holds(p(X0)) :- p(X0)."),
            ({Predicate("r", 2)}, False, "holds(r(X0,X1)) :- r(X0,X1)."),
            ({Predicate("a", 0)}, True, "a :- holds(a)."),
            ({Predicate("p", 1)}, True, "p(X0) :- holds(p(X0))."),
            ({Predicate("r", 2)}, True, "r(X0,X1) :- holds(r(X0,X1))."),
            (set(), False, "#defined holds/1."),
        ]:
            self.assertIn(expected, _get_holds(preds, undo=undo))


class TestSolve(TestCase):
    """Tests for solving the counterexample program."""

    def test_solve_with_size(self) -> None:
        """SAT programs return a counterexample, UNSAT return None; domain-size constant is substituted."""
        for prog, size, sat in [
            ("a.", 0, True),
            (":- #true.", 0, False),
            ("#const n=0. a :- n > 1.", 2, True),
        ]:
            result = _solve_with_size(prog, True, size, set(), set(), [], "n")
            if sat:
                self.assertIsInstance(result, Counterexample)
            else:
                self.assertIsNone(result)

        # the returned counterexample carries the size, direction, and matching input atoms
        result = _solve_with_size("a.", True, 0, {Predicate("a", 0)}, set(), [], "n")
        assert result is not None
        self.assertEqual(result.size, 0)
        self.assertEqual(result.domain_size, 0)
        self.assertTrue(result.is_forward)
        self.assertEqual(result.input, ["a"])

    def test_solve_with_size_grounding_error(self) -> None:
        """A program that cannot be grounded raises an AnthemCXError, not a bare RuntimeError."""
        with self.assertRaises(AnthemCXError):
            _solve_with_size("p(X).", True, 0, set(), set(), [], "n")

    def test_counterexample_domain_size(self) -> None:
        """The domain size parameter is recorded and may differ from the size of the counterexample."""
        # the input uses three constants while the domain size parameter is 1
        result = _solve_with_size(
            "#const n=0. a(1). a(2). a(3) :- n > 0.", True, 1, {Predicate("a", 1)}, set(), [], "n"
        )
        assert result is not None
        self.assertEqual(result.size, 3)
        self.assertEqual(result.domain_size, 1)

    def test_solve_for_counterexample(self) -> None:
        """The loop returns a counterexample when found and None when the domain size max is exhausted."""
        # no programs: returns None once the domain size max is exceeded, including across several sizes
        for fwd, bwd, start, max_size in [
            (None, None, 2, 1),
            (None, None, 0, 0),
            (None, None, 0, 3),
        ]:
            self.assertIsNone(solve_for_counterexample(fwd, bwd, set(), set(), start, max_size, [], "n"))

        # a satisfiable program yields a counterexample in the corresponding direction
        for fwd, bwd, is_forward in [
            ("a.", None, True),
            (":- #true.", "a.", False),
        ]:
            result = solve_for_counterexample(fwd, bwd, set(), set(), 0, None, [], "n")
            assert result is not None
            self.assertEqual(result.is_forward, is_forward)


class TestSolveGC(TestCase):
    """Tests for solving the guess and check counterexample program."""

    def test_solve_gc_with_size(self) -> None:
        """A counterexample is returned only when the underlying solver reports a model."""
        for model_found in [True, False]:

            def fake_solve(*_args: object, on_model: object = None, **_kwargs: object) -> bool:
                # pylint: disable=cell-var-from-loop
                if model_found and on_model is not None:
                    on_model(_FakeModel())  # type: ignore
                return model_found

            with patch("anthem_cx.utils.solving.solve_guess_and_check", side_effect=fake_solve):
                result = _solve_gc_with_size("a.", "b.", True, 0, set(), set(), [], "n")
            if model_found:
                self.assertIsInstance(result, Counterexample)
            else:
                self.assertIsNone(result)

    def test_solve_gc_with_size_grounding_error(self) -> None:
        """Unsafe guess or check programs raise an AnthemCXError, and the temporary files are removed."""
        for guess, check in [("p(X).", "b."), ("{ a }.", "p(X).")]:
            with self.subTest(guess=guess, check=check), patch("anthem_cx.utils.solving.os.unlink") as unlink:
                with self.assertRaises(AnthemCXError):
                    _solve_gc_with_size(guess, check, True, 0, set(), set(), [], "n")
                # both temporary files are still removed
                self.assertEqual(unlink.call_count, 2)
                for call in unlink.call_args_list:
                    os.remove(call.args[0])

    def test_solve_gc_with_self_loop(self) -> None:
        """Atoms with a self-loop in the check program are handled (and unfounded) in the guess and check solver."""
        # b keeps its self-loop after grounding because it can also be derived from c
        check = "{ c }. b :- c. b :- b. :- not b."

        # without c, b is unfounded, so the check program has no stable model and the guess is a counterexample
        result = _solve_gc_with_size("{ a }.", check + " :- c.", True, 0, set(), set(), [], "n")
        self.assertIsInstance(result, Counterexample)

        # the check program has the stable model {b, c} for every guess, so there is no counterexample
        result = _solve_gc_with_size("{ a }.", check, True, 0, set(), set(), [], "n")
        self.assertIsNone(result)

    def test_solve_gc_for_counterexample(self) -> None:
        """The loop returns a counterexample when found and None when the domain size max is exhausted."""
        # no programs: returns None once the domain size max is exceeded
        for fg, fc, bg, bc, start, max_size in [
            (None, None, None, None, 2, 1),
            (None, None, None, None, 0, 0),
        ]:
            result = solve_gc_for_counterexample(fg, fc, bg, bc, set(), set(), start, max_size, [], "n")
            self.assertIsNone(result)

        # a found counterexample is returned in the corresponding direction
        cex = Counterexample(0, True, [], [])
        with patch("anthem_cx.utils.solving._solve_gc_with_size", return_value=cex):
            for fg, fc, bg, bc in [
                ("g.", "c.", None, None),
                (None, None, "bg.", "bc."),
            ]:
                result = solve_gc_for_counterexample(fg, fc, bg, bc, set(), set(), 0, None, [], "n")
                self.assertIs(result, cex)

        # nothing found within the domain size max returns None
        with patch("anthem_cx.utils.solving._solve_gc_with_size", return_value=None):
            result = solve_gc_for_counterexample(
                "g.", "c.", "bg.", "bc.", {Predicate("a", 0)}, {Predicate("b", 1)}, 0, 0, [], "n"
            )
        self.assertIsNone(result)
