# Changes

## v1.0.1

- resume guess and check at the domain size of the potential counterexample
- simplify the public reduct: keep output predicates unchanged in constraints
  and drop double negation of output predicates
- fix a crash of the guess and check solver for programs with self-loops
- report programs that cannot be grounded as a clean error instead of a
  traceback
- suppress clingo warnings about undefined atoms in the generated programs
- warn about predicates used in a program that are neither defined nor inputs

## v1.0.0

- initial release of *anthem-cx*

## v0.1.0

- create project
