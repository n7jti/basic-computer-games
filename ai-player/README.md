# Acey Ducey AI player

This directory contains a learner-oriented player for the real Acey Ducey
BASIC listing. It uses only the Python standard library and launches
`interpreter/basic.py` as a subprocess, so the game remains visible on the
console and uses the same stdin/stdout/stderr boundary as a human session.

## Run it

From the repository root:

```text
python ai-player/acey_ducey_player.py
```

The script can also be invoked by its path from another working directory.
The bundled interpreter and default game are located relative to the script,
not the caller's working directory. An explicit `--game` path is used as
provided (relative paths are relative to the caller); `--interpreter` selects
the Python executable as usual.

The player runs at computer speed and leaves the complete game transcript
visible. It stops when the bankroll reaches 1000 dollars or reaches zero. It
never sends a negative bet or a bet larger than the displayed bankroll.

Useful options:

```text
python ai-player/acey_ducey_player.py --target 250
python ai-player/acey_ducey_player.py --interpreter python
python ai-player/acey_ducey_player.py --game path/to/game.bas
```

## How the policy works

The game deals the third card uniformly from 2 through 14. If the visible
cards are `low` and `high`, exactly `high - low - 1` of the 13 possible cards
win. The player computes that probability directly. For an even-money wager,
the Kelly fraction is `2 * probability - 1`; the implementation uses half
Kelly to reduce volatility. If the hand has no positive expected value, it
waits by betting zero. Otherwise it wagers at least one dollar, even when
rounding half Kelly down would give zero. This allows a one-dollar bankroll
to change on a favorable hand, though reaching the target is not guaranteed.

The policy is deliberately a pure function:

```python
state = GameState(bankroll=100, low_card=3, high_card=13)
wager = choose_bet(state)
```

This makes the decision logic easy to test, explain, and replace with a
different policy later. The `AI/` subdirectory records durable handoff notes.

## Final report

After the BASIC transcript, the player prints an aligned report with one row
per completed hand:

```text
Round First Second Bet Third Result P(win) Exp.change Actual Bank start Bank end Reason
```

`Exp.change` is the net expected bankroll change,
`bet * (2 * P(win) - 1)`. `Actual` is the result of the observed third card.
The report also includes the starting and ending bankroll and explains whether
the policy waited for a positive edge or placed a wager.

## Mastermind

The Mastermind player is documented in
[`mastermind_player.md`](mastermind_player.md). It plays both phases of the
real BASIC listing through the same visible console boundary. During the
Python-controlled guessing phase, it keeps every feedback-consistent code and
uses deterministic minimax partitioning to choose informative guesses. During
the BASIC-controlled guessing phase, it chooses a random secret and computes
exact duplicate-aware feedback.

```text
python ai-player/mastermind_player.py
python ai-player/mastermind_player.py --colors 2 --positions 2
python ai-player/mastermind_player.py --seed 42
```

The Mastermind bridge currently supports one round. It prints the live BASIC
transcript followed by a teaching report containing each move, feedback,
candidate counts, selection rationale, and final scores. See the
[`mastermind/AI` handoff note](AI/mastermind.md) for implementation state and
invariants.
