"""
Module to find predicates that are used in a program but never defined.
"""

from clingo.ast import AST, ASTType, Sign, Transformer

from ..utils.data import Predicate
from ..utils.logging import get_logger
from ..utils.transformation import atom_to_predicate

log = get_logger(__name__)


def warn_undefined_predicates(left: list[AST], right: list[AST], inputs: set[Predicate]) -> None:
    """
    Log a warning for each program using predicates that are neither defined nor inputs.

    Such predicates often hint at a typo or a missing input in the user guide.
    """
    for program, name in [(left, "left"), (right, "right")]:
        undefined = undefined_predicates(program, inputs)
        if undefined:
            predicates = ", ".join(str(p) for p in sorted(undefined, key=str))
            log.warning(
                "the %s program uses predicate(s) that are neither defined in the program nor inputs: %s",
                name,
                predicates,
            )


def undefined_predicates(program: list[AST], inputs: set[Predicate]) -> set[Predicate]:
    """
    Get the predicates used in a program that are neither defined in the program nor inputs.

    A predicate is defined if it occurs (positively) in a rule head or in a #defined directive.
    """
    collector = PredicateUsageCollector()
    for node in program:
        collector(node)
    return collector.used - collector.defined - inputs


class PredicateUsageCollector(Transformer):
    """
    Class to collect the predicates defined and used in a program.
    """

    def __init__(self) -> None:
        """Initialize empty sets of defined and used predicates."""
        super().__init__()
        self.defined: set[Predicate] = set()
        self.used: set[Predicate] = set()

    def visit_Rule(self, node: AST) -> AST:  # pylint: disable=invalid-name
        """
        Collect the predicates defined in the head and used in the body of a rule.
        """
        head = node.head
        match head.ast_type:
            case ASTType.Literal:
                self._visit_head_literal(head)
            case ASTType.Disjunction | ASTType.Aggregate:
                for element in head.elements:
                    self._visit_head_conditional_literal(element)
            case ASTType.HeadAggregate:
                for element in head.elements:
                    self._visit_head_conditional_literal(element.condition)
            case _:  # nocoverage
                # theory atoms are not supported
                self(head)

        self.visit_sequence(node.body)
        return node

    def visit_Defined(self, node: AST) -> AST:  # pylint: disable=invalid-name
        """
        Collect the predicate of a #defined directive.
        """
        self.defined.add(Predicate(node.name, node.arity))
        return node

    def visit_SymbolicAtom(self, node: AST) -> AST:  # pylint: disable=invalid-name
        """
        Collect the predicate of a symbolic atom outside of rule heads as used.
        """
        self._add(node, self.used)
        return node

    def _visit_head_conditional_literal(self, node: AST) -> None:
        """
        Collect the predicates of a conditional literal in a rule head.
        """
        self._visit_head_literal(node.literal)
        self.visit_sequence(node.condition)

    def _visit_head_literal(self, node: AST) -> None:
        """
        Collect the predicate of a positive head literal as defined, otherwise as used.
        """
        if node.sign == Sign.NoSign and node.atom.ast_type == ASTType.SymbolicAtom:
            self._add(node.atom, self.defined)
        else:
            self(node)

    @staticmethod
    def _add(atom: AST, predicates: set[Predicate]) -> None:
        """
        Add the predicate of a symbolic atom to the given set.

        Atoms whose symbol is neither a function nor a pool (e.g. classical negation) are skipped.
        """
        if atom.symbol.ast_type in [ASTType.Function, ASTType.Pool]:
            predicates.add(atom_to_predicate(atom))
