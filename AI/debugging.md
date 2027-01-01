# Debugger Reproduction Guide

Use the project debugger when a game diverges, reports impossible feedback, or
needs a controlled internal state. Start it with:

```text
python interpreter/basic.py --debug games/110-mastermind/source/mastermind.bas
```

The session starts paused before the first statement.

## Core workflow

```text
BREAK 4500
CONTINUE
WHERE
VARS
ARRAYS
DATA
AST
STEP
CONTINUE
```

`BREAK` uses BASIC line numbers. `WHERE` shows the current line, statement,
GOSUB stack, and FOR stack. `ARRAYS` shows dimensions and populated values.
`DATA` shows the DATA list and READ pointer. `AST` shows the current statement
representation.

`RESTART` reloads the original source and pauses before its first statement.
It clears execution state and debugger edits to DATA while retaining
breakpoints. `STEP` and `CONTINUE` preserve state instead.

## Editing state

While paused, use:

```text
SET A = 42
SET NAME$ = "TEST"
SET Q(1) = 2
SET DATA(1) = "GREEN"
```

The right-hand side is evaluated as a BASIC expression. `DATA(n)` uses
one-based debugger indexing. Array elements must refer to an existing DIM'd
array and valid indexes. Invalid edits are rejected without partial mutation.

For a reproducible game case, first make setup inputs deterministic, then use
`SET` after the relevant DIM or initialization statements have executed. For
Mastermind, inspect `Q`, `A$`, `G$`, `B`, and `W` around lines 4000-4660.
The scoring routine mutates `A$` and `G$` while matching, so inspect those
arrays before and after line 4500 rather than assuming they remain guesses.

## Turning a finding into a fix

1. Record the observed line, statement, variables, arrays, DATA pointer, and
   exact input.
2. Create a minimal regression test that fails before the fix.
3. Add or refine a stable requirement in `docs/requirements.md`.
4. Fix the reusable interpreter behavior, not only the game symptom.
5. Run diagnostics and the complete test suite.
6. Update this directory only when the durable workflow or project state
   changes.
