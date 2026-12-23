# Acey Ducey AI handoff

`acey_ducey_player.py` has two layers:

1. `GameState`, `win_probability`, and `choose_bet` are pure policy code.
2. `run_player` is the console bridge that launches the real BASIC game,
   parses visible prompts/cards, sends legal answers, and forwards streams.

The approved strategy is exact probability plus half-Kelly betting. The game
is uniform over cards 2 through 14 after its rejection loops, so no training
corpus or third-party ML library is needed.

When debugging, test the pure functions first. Then run with a small target
and capture stdout/stderr separately. The final report is generated from the
child BASIC transcript, so verify that the child process remains the source of
the visible cards, outcomes, and bankroll changes.
