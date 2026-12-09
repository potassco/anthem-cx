"""
Module to transform a program into its public reduct.
"""

from clingo.ast import AST, ASTType, Function, Literal, Rule, Sign, SymbolicAtom, Transformer

from ..utils.data import Auxiliaries, Predicate
from ..utils.transformation import (
    LOC,
    atom_to_predicate,
    is_mapped_predicate,
    map_atom,
    unmap_atom,
)


def _is_constraint(head: AST) -> bool:
    """
    Check whether a rule head is empty, i.e., an empty disjunction or the literal #false.
    """
    return (head.ast_type == ASTType.Disjunction and len(head.elements) == 0) or (
        head.ast_type == ASTType.Literal and head.atom.ast_type == ASTType.BooleanConstant and head.atom.value == 0
    )


class ReplacePositiveOutputPredicates(Transformer):
    """
    Replace positive output predicates by their auxiliary version.

    Output predicates in constraints are not replaced: constraints act like negation
    and can use the fixed outputs.
    """

    def __init__(self, outputs: set[Predicate], auxiliaries: Auxiliaries) -> None:
        """Store the output predicates and auxiliary suffix."""
        super().__init__()
        self.outputs = outputs
        self.suffix = auxiliaries.suffix

    def visit_Rule(self, node: AST) -> AST:  # pylint: disable=invalid-name
        """
        Transform the literals of a rule, keeping track of whether the rule is a constraint.
        """
        return node.update(**self.visit_children(node, in_constraint=_is_constraint(node.head)))

    def visit_Literal(self, node: AST, in_constraint: bool = False) -> AST:  # pylint: disable=invalid-name
        """
        Transform positive output literals.
        """
        atom = node.atom

        match atom.ast_type:
            case ASTType.BooleanConstant:
                # boolean constants are not changed
                return node

            case ASTType.Comparison:
                # comparisons are not changed
                return node

            case ASTType.Aggregate | ASTType.BodyAggregate:
                # transform the elements of aggregates without mutating the shared node
                new_elements = self.visit_sequence(atom.elements, in_constraint=in_constraint)
                return node.update(atom=atom.update(elements=new_elements))

            case ASTType.SymbolicAtom:
                # change positive literals outside of constraints
                if node.sign == Sign.NoSign and not in_constraint:
                    # get the predicate of the atom
                    predicate = atom_to_predicate(atom)

                    if predicate in self.outputs:
                        # change the predicate if it is an output predicate
                        new_atom = map_atom(atom, self.suffix)
                        new_literal = Literal(
                            location=LOC,
                            sign=Sign.NoSign,
                            atom=new_atom,
                        )
                        return new_literal

                return node

            case _:  # nocoverage
                raise RuntimeError(f"Unexpected atom type {atom.ast_type} for literal {node}")


class TransformRuleHeads(Transformer):
    """
    Transform rule heads.

    1. empty heads:
          :- body. is turned into
    unsat :- body.

    2. literal heads:
    unchanged

    3. choice heads:
    { l' } :- body.    with l output, is changed to
      l'   :- body, l.
    """

    def __init__(self, outputs: set[Predicate], auxiliaries: Auxiliaries) -> None:
        """Store the output predicates and auxiliary names."""
        super().__init__()
        self.outputs = outputs
        self.unsat = auxiliaries.unsat
        self.suffix = auxiliaries.suffix

    def visit_Rule(self, node: AST) -> AST:  # pylint: disable=invalid-name
        """
        Transform choices and constraints into basic rules.
        """
        head = node.head

        # the only type of disjunction should be the empty disjunction
        if head.ast_type == ASTType.Disjunction and len(head.elements) != 0:
            raise RuntimeError(f"Unexpected disjunctive rule {node}")

        # 1: empty head, i.e. empty disjunction or the literal #false
        if _is_constraint(head):
            # new head is the unsat predicate
            unsat_head = Literal(
                location=LOC,
                sign=Sign.NoSign,
                atom=SymbolicAtom(
                    Function(
                        location=LOC,
                        name=self.unsat,
                        arguments=[],
                        external=False,
                    )
                ),
            )

            return Rule(location=LOC, head=unsat_head, body=node.body)

        # 2: head is a literal
        if head.ast_type == ASTType.Literal:
            return node

        # 3: choice rule
        if head.ast_type == ASTType.Aggregate and len(head.elements) == 1:
            # the choice rule should not contain any guards
            if head.left_guard is not None or head.right_guard is not None:  # nocoverage
                raise RuntimeError(f"Unexpected choice rule with guards {node}")

            # the elements of an aggregate are always conditional literals
            literal = head.elements[0].literal

            if literal.sign != Sign.NoSign:
                raise RuntimeError(f"Unexpected negation in choice head {node}")

            atom = literal.atom
            # check if the choice atom is a mapped predicate (i.e. was originally an output predicate)
            if is_mapped_predicate(atom, self.suffix):
                # add the original predicate as a positive literal to the body
                new_body = list(node.body)
                original_atom = unmap_atom(atom, self.suffix)
                original_literal = Literal(
                    location=LOC,
                    sign=Sign.DoubleNegation,
                    atom=original_atom,
                )
                new_body.append(original_literal)

                # the head of the new rule is the choice atom
                new_rule = Rule(
                    location=LOC,
                    head=Literal(location=LOC, sign=Sign.NoSign, atom=atom),
                    body=new_body,
                )

                return new_rule

            return node

        raise RuntimeError(f"Unexpected rule head {node}")
