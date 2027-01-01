# Architecture and Invariants

## Repository layout

- `interpreter/basic.py` is the standard-library-only BASIC runtime, evaluator,
  debugger, CLI, and REPL.
- `interpreter/syntax.py` owns statement/value splitting, lexical tokens, AST
  nodes, and the shared operator-precedence table.
- `tests/test_basic.py` contains interpreter and debugger regressions.
- `tests/test_mastermind.py` contains deterministic end-to-end Mastermind
  playthroughs.
- `games/<page>-<name>/source/` contains runnable and upstream BASIC listings.
- `games/<page>-<name>/scan/` contains the book scan as `<Program Title>.pdf`, with
  titles from `scans/metadata/programs.json`; `scans/src/build_pdfs.py`
  generates these files.
- `docs/requirements.md` is the requirements-to-test traceability baseline.
- `games/<page>-<game>/ai-player/` contains each game's standard-library AI player,
  learner documentation, and durable game-specific handoff notes.

## Runtime model

`BasicRuntime` stores scalar variables in `vars`, arrays in `arrays` with
dimensions in `array_dims`, DATA values in `data`, and the READ cursor in
`data_pos`. Program execution uses `pc` and `current_index`; `resume_index`
handles FOR/NEXT and RETURN continuation. `return_stack` and `for_stack` must
remain coherent across jumps.

`load()` resets execution state before collecting the new program's DATA.
It preserves I/O callbacks, the random generator, and debugger breakpoints;
the last random value returns to its default. REPL `RUN` and debugger
`RESTART` reload the source. `step()` and `continue_run()` preserve state;
`run(reset=True)` resets only the execution position and flags, not variables
or stacks, so use `load()` for a fresh execution.

Variable names are canonicalized to their first two uppercase characters.
Numeric variables default to `0.0`; `$` variables default to an empty string.
Array bounds are stored as lengths, so a `DIM A(10)` allocation accepts indexes
0 through 10. Expression reads, assignments, `READ`, `INPUT`, and debugger
`SET` share DIM, dimensionality, integer-index, and bounds validation.
Unassigned valid numeric and string elements default to `0.0` and `""`.

## Execution invariants

- A jump to a different BASIC line starts at statement index 0.
- A `PRINT` trailing semicolon suppresses the newline; the default terminal
  writer must not add one independently.
- Positive numeric PRINT values have a leading and trailing blank.
- PRINT tracks the current zero-based column across continued statements:
  `TAB(n)` pads to that absolute column without moving backward, `SPC(n)`
  adds relative spaces, and comma zones use the same column. Carriage return,
  newline, and completed INPUT reset it; failed buffered PRINTs do not change it.
- INPUT prompts use Microsoft-style `? ` with one trailing space.
- False inline IF branches skip the remaining colon-separated statements.
- Changes to interpreter behavior require a requirement entry and a focused
  regression test in `docs/requirements.md`.

## Console I/O contract

`BasicRuntime` never calls Python's global `input()` for program interaction.
Its default reader writes prompts to the selected stdout stream, flushes, then
reads from the selected stdin stream. Its default output writer writes exact
BASIC text and flushes. Embedders may provide streams or callbacks, while the
CLI, REPL, and debugger bind those interfaces to the process console.

Normal interaction stays on stdout; diagnostics and failures use stderr.
`main()` returns zero for normal BASIC completion and interactive exits, and
nonzero for file/load/runtime failures. Keep this separation intact because it
is required for shell piping, redirection, transcript capture, and wrapper
processes that let an AI drive a game while a human observes it.

## AI player pattern

An AI player should keep its policy separate from its console bridge. Use an
immutable state vector and a pure next-move function for decisions; use a
subprocess bridge when verifying that the real game remains observable through
stdin/stdout/stderr. Store this code and its learner documentation under the
owning game's `ai-player/` directory. For Acey Ducey, exact probability and
half-Kelly betting are preferred over trained weights because the distribution
is explicit.
Positive-edge wagers must be at least one dollar even when half Kelly rounds
to zero; non-positive-edge hands wait with a zero bet.

The Acey Ducey player runs at computer speed without artificial delays or
keyboard pacing controls. The Mastermind player uses the same visible
subprocess boundary and keeps its deterministic minimax policy separate from
the bridge; its report records candidate counts, feedback, rationale, and
both final scores. Its computer secret is random by default, with an optional
seed for reproducible demonstrations and tests. The bridge currently supports
one round and rejects other round counts explicitly rather than hanging.

## Latest Python review

The deep review of all Python files at commit `3342b6f` found five verified
actionable issues. They are tracked as
[#1](https://github.com/n7jti/basic-computer-games/issues/1),
[#2](https://github.com/n7jti/basic-computer-games/issues/2),
[#3](https://github.com/n7jti/basic-computer-games/issues/3),
[#4](https://github.com/n7jti/basic-computer-games/issues/4), and
[#5](https://github.com/n7jti/basic-computer-games/issues/5). Fixes should add
focused regressions and preserve the existing console and game contracts.

## Validation

```text
python interpreter/basic.py --test
python -m unittest discover -s tests -v
```

Coverage is CI-only tooling and is report-only at present. The workflow is
`.github/workflows/tests.yml` and targets Ubuntu and Windows.
