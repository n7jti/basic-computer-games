# Acey Ducey AI handoff

`acey_ducey_player.py` has two layers:

1. `GameState`, `win_probability`, and `choose_bet` are pure policy code.
2. `run_player` is the console bridge that launches the real BASIC game,
   parses visible prompts/cards, sends legal answers, and forwards streams.

The approved strategy is exact probability plus half-Kelly betting. The game
is uniform over cards 2 through 14 after its rejection loops, so no training
corpus or third-party ML library is needed.
On positive-edge hands, wager at least one dollar even if half Kelly rounds
down to zero; on other hands, wait with a zero bet. Preserve the target and
zero-bankroll stopping checks. This avoids a rounding-induced bankroll
livelock, but random play does not guarantee reaching the target.

When debugging, test the pure functions first. Then run with a small target
and capture stdout/stderr separately. The final report is generated from the
child BASIC transcript, so verify that the child process remains the source of
the visible cards, outcomes, and bankroll changes.

The bundled interpreter and default game paths are anchored to the player's
location. Preserve explicitly supplied Python executables and game paths;
relative game paths are resolved by the caller's working directory. Exercise
the CLI from outside the repository when changing path handling (AI-003).
