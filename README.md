# Classic BASIC Games

This repository collects David H. Ahl's classic computer games, beginning
with **Super Star Trek** and **Mastermind**, together with faithful BASIC listings, source
provenance, and scans organized by game.

## Status

The repository now contains all 96 numbered games from the upstream
collection. The complete game-directory convention is documented in the
[game index](games/README.md). Every imported listing has an exact upstream
copy, source-comparison note, book-page PDF, and test fixture documentation.
The repository-wide source test loads and starts all 102 runnable listings
with a deterministic seed; interactive full-game transcripts remain
game-specific where a short universal input script would be misleading.

The first game source is in
[`games/157-super-star-trek/source/superstartrek.bas`](games/157-super-star-trek/source/superstartrek.bas).
The linked upstream listing is retained as
`superstartrek.upstream.bas` so changes can be audited. Its book pages are in
[`Super Star Trek.pdf`](<games/157-super-star-trek/scan/Super Star Trek.pdf>).

Mastermind is in
[`games/110-mastermind/source/mastermind.bas`](games/110-mastermind/source/mastermind.bas)
with its upstream copy and comparison note alongside it.

Acey Ducey is in
[`games/002-acey-ducey/source/aceyducey.bas`](games/002-acey-ducey/source/aceyducey.bas)
with its upstream copy and comparison note alongside it.

Amazing is in
[`games/003-amazing/source/amazing.bas`](games/003-amazing/source/amazing.bas) with
its upstream copy and comparison note alongside it.

Each game keeps its AI player and learner documentation in its own
`games/<page>-<game>/ai-player/` directory:

- [Amazing AI](games/003-amazing/ai-player/README.md) verifies the perfect-maze
  guarantees and reports a shortest BFS path.
- [Acey Ducey AI](games/002-acey-ducey/ai-player/README.md) uses an
  exact-probability half-Kelly betting policy and prints a round report.
- [Mastermind AI](games/110-mastermind/ai-player/README.md) uses deterministic
  minimax candidate elimination and prints move rationales and final scores.

The Mastermind computer secret is random by default; use its game-local player
with `--seed N` for a repeatable run:

```text
python games/110-mastermind/ai-player/mastermind_player.py --seed 42
```

## Book scans

Every game has its pages from the book in its `scan/` directory. The PDF is
named for the program's title as printed in the book's table of contents, not
for the game folder:

```text
games/<page>-<game-name>/scan/<Program Title>.pdf

games/002-acey-ducey/scan/Acey Ducey.pdf
games/110-mastermind/scan/Master Mind.pdf
games/137-rock-scissors-paper/scan/Rock, Scissors, Paper.pdf
```

Titles and page ranges are recorded in
[`scans/metadata/programs.json`](scans/metadata/programs.json). Do not edit the
PDFs by hand; regenerate all of them from `scans/black-and-white` with:

```powershell
scans\src\setup.ps1
scans\src\.venv\Scripts\python.exe scans\src\build_pdfs.py
```

The processed page images are not checked in, so regenerating requires running
the [scan pipeline](scans/src/README.md) first.

## Public-domain and source references

David H. Ahl dedicated the 1978 *BASIC Computer Games: Microcomputer Edition*
to the public domain in 2022. See the
[Internet Archive announcement and scan record](https://archive.org/details/basic-computer-games-microcomputer-edition)
and the [David H. Ahl public-domain notice](https://www.davidhahl.com/).
The game listing used here is also compared with
[coding-horror/basic-computer-games, Super Star Trek](https://github.com/coding-horror/basic-computer-games/blob/main/84_Super_Star_Trek/superstartrek.bas).
Historical attribution and original author notices in the BASIC listing are
preserved.

## Running BASIC

The interpreter uses only the Python 3 standard library:

```text
python interpreter/basic.py --test
python interpreter/basic.py games/157-super-star-trek/source/superstartrek.bas
python interpreter/basic.py games/110-mastermind/source/mastermind.bas
python interpreter/basic.py --debug games/110-mastermind/source/mastermind.bas
python interpreter/basic.py
```

The interactive mode supports `RUN`, `LIST`, `LOAD`, `NEW`, and `EXIT`.
Compatibility is being expanded incrementally; see
[`interpreter/basic.py`](interpreter/basic.py) and the game's comparison notes.
Durable context for future AI-assisted development is in
[`AI/`](AI/README.md).

Pass `--seed N` before the game file to seed the interpreter's `RND` generator:

```text
python interpreter/basic.py --seed 42 games/110-mastermind/source/mastermind.bas
```

`INPUT` follows the Microsoft BASIC behavior used by these listings: a prompt
is followed by `? ` (one space), multiple variables accept comma-separated
values, blank input is valid for string variables, and invalid or incomplete
input is retried without partially assigning variables. For example,
`INPUT"COMMAND";A$` displays `COMMAND? `. BASIC dialects differ on some
semicolon conventions; this interpreter prioritizes the 1978 Microsoft game
behavior.

`PRINT TAB(n)` pads to output column `n`, counting from zero; it adds no
spaces when output has already reached or passed that column. `SPC(n)` instead
adds `n` spaces. Continued `PRINT` statements share the current column until a
line ending or completed `INPUT`.

Console integration is explicit and automation-friendly. Direct execution,
the REPL, and the debugger read commands or BASIC input from standard input
and write normal interaction to standard output; diagnostics, load failures,
and uncaught BASIC errors are written to standard error. Interactive writes
are flushed, so a wrapper process can pipe input, capture output, or display a
live game while driving the interpreter. Normal `END`, `STOP`, `EXIT`, `QUIT`,
and EOF exits return status 0; load and runtime failures return nonzero.
Embedding callers can inject `stdin`/`stdout` streams or `input_func`/`output`
callbacks into `BasicRuntime`.

Each `BasicRuntime.load()` starts a fresh execution: variables, arrays,
functions, control-flow stacks, the READ pointer, and execution flags are
reset. REPL `RUN` and debugger `RESTART` reload the source and do the same.
Breakpoints, I/O configuration, and the random generator are retained;
`RND(0)` starts with its default value until another random value is drawn.
Debugger `STEP` and `CONTINUE` instead preserve execution state. Calling
`run(reset=True)` alone resets the execution position, not all program state;
reload the source for a fresh execution.

## Tests, coverage, and requirements

Run the complete test suite and interpreter diagnostics locally:

```text
python interpreter/basic.py --test
python -m unittest discover -s tests -v
```

With `coverage` installed, generate the same report formats used by CI:

```text
python -m coverage run -m unittest discover -s tests
python -m coverage report
python -m coverage xml
python -m coverage html
```

The XML report is `coverage.xml`; the browsable report is under
`coverage_html/`. Coverage is currently report-only. Intended interpreter
behavior and test traceability are maintained in
[`docs/requirements.md`](docs/requirements.md); add a requirement and a
linked regression test when a new compatibility problem is found.

### Debugging a BASIC program

The REPL also includes a project debugger. It is not a historical
vendor-standard command language; it uses familiar debugger conventions plus
BASIC-specific inspection:

```text
BREAK 2060   # set a line breakpoint
RUN
WHERE       # current line, statement, and stacks
VARS        # scalar variables
ARRAYS      # array dimensions and populated values
DATA        # DATA values and READ pointer
SET A = 42  # edit a scalar using a BASIC expression
SET Q(1) = 2
SET DATA(1) = "GREEN"
AST         # AST for the current statement
LIST        # nearby source lines
STEP        # execute one statement
CONTINUE    # resume execution
BREAK       # list breakpoints
BREAK CLEAR
```

Breakpoints use BASIC line numbers. `STEP` preserves the interpreter's
FOR/NEXT, GOSUB/RETURN, and DATA state, making it useful for investigating a
game that diverges or crashes. While paused, `SET target = expression` edits
scalar variables, array elements, or one-based `DATA(n)` values; the expression
is evaluated by the BASIC runtime and invalid edits are rejected.

To debug a file directly, use `--debug`; the session starts paused before the
first statement:

```text
python interpreter/basic.py --debug games/110-mastermind/source/mastermind.bas
```

## Planning a change

When using GitHub Copilot CLI, start an implementation plan with:

```text
/plan Add the next BASIC game from <source URL> and verify it runs
```

Describe the desired outcome, relevant source URLs or files, compatibility
requirements, and how you want the result verified. Review the proposed scope,
file changes, and validation steps before approving implementation. You can
also start the CLI in plan mode with `copilot --plan`, or switch modes during
an interactive session with `Shift+Tab`.

For this repository, a useful plan should usually cover:

1. The game's `source/`, `scan/`, and `tests/` locations.
2. Upstream source provenance and any comparison against a book scan.
3. Interpreter features the game requires.
4. A deterministic scripted playthrough or other concrete verification.

## Adding a game

Create `games/<page>-<game-name>/source/`, `games/<page>-<game-name>/scan/`, and
`games/<page>-<game-name>/tests/`, using the three-digit printed starting page.
Keep the original listing, an upstream copy when
available, and a short provenance/difference report together. Each scan belongs
to its game directory as `scan/<Program Title>.pdf` (see
[Book scans](#book-scans)).
