"""
Tests for analysis/undefined.py.
"""

from unittest import TestCase

from anthem_cx.analysis.undefined import undefined_predicates, warn_undefined_predicates
from anthem_cx.utils.data import Predicate

from . import parse_program


class TestUndefinedPredicates(TestCase):
    """Tests for undefined_predicates."""

    def test_undefined_predicates(self) -> None:
        """Test cases for finding used predicates that are neither defined nor inputs."""
        inputs = {Predicate("i", 1)}
        for prg, result in [
            ("", set()),
            # defined, input, and undefined body predicates
            ("p(X) :- i(X).", set()),
            ("p(X) :- i(X), q(X).", {Predicate("q", 1)}),
            ("p(X) :- i(X), not q(X).", {Predicate("q", 1)}),
            ("p(X) :- i(X), not not q(X).", {Predicate("q", 1)}),
            ("p(X) :- i(X). q(X) :- p(X).", set()),
            # the arity is part of the predicate
            ("p :- i(X). q :- p(X).", {Predicate("p", 1)}),
            # constraints and aggregates
            (":- q(X), i(X).", {Predicate("q", 1)}),
            ("p :- #count{ X : q(X) } > 0.", {Predicate("q", 1)}),
            ("p(X) :- i(X), q(Y) : r(Y).", {Predicate("q", 1), Predicate("r", 1)}),
            # choice and disjunctive heads define their elements but use their conditions
            ("{ p(X) : q(X) } :- i(X).", {Predicate("q", 1)}),
            ("1 { p(X) ; r(X) } 1 :- i(X).", set()),
            ("p(X) ; r(X) :- i(X).", set()),
            ("p(X) : q(X) ; r(X) :- i(X).", {Predicate("q", 1)}),
            ("#count{ X : p(X) : q(X) } = 1.", {Predicate("q", 1)}),
            # negated heads and negated choice elements do not define the predicate
            ("not p :- i(X).", {Predicate("p", 0)}),
            ("{ not p }.", {Predicate("p", 0)}),
            # #defined defines the predicate
            ("#defined q/1. p(X) :- q(X), i(X).", set()),
            # other statements use the predicates they mention
            (":~ q(X), i(X). [1@1,X]", {Predicate("q", 1)}),
            ("#show q/1.", set()),
            ("#show X : q(X).", {Predicate("q", 1)}),
            # classical negation is skipped (it is rejected during normalization)
            ("p :- -q.", set()),
        ]:
            with self.subTest(prg=prg):
                self.assertEqual(undefined_predicates(parse_program(prg), inputs), result)


class TestWarnUndefinedPredicates(TestCase):
    """Tests for warn_undefined_predicates."""

    def test_warns(self) -> None:
        """A warning is logged for each program with undefined predicates."""
        inputs = {Predicate("i", 0)}
        left = parse_program("p :- i, q, r(1).")
        right = parse_program("p :- s.")
        with self.assertLogs("anthem_cx.analysis.undefined", level="WARNING") as logs:
            warn_undefined_predicates(left, right, inputs)
        self.assertEqual(len(logs.output), 2)
        self.assertIn("the left program", logs.output[0])
        self.assertIn("q/0, r/1", logs.output[0])
        self.assertIn("the right program", logs.output[1])
        self.assertIn("s/0", logs.output[1])

    def test_no_warning(self) -> None:
        """No warning is logged if all used predicates are defined or inputs."""
        inputs = {Predicate("i", 0)}
        program = parse_program("p :- i. q :- p.")
        with self.assertNoLogs("anthem_cx.analysis.undefined", level="WARNING"):
            warn_undefined_predicates(program, program, inputs)
