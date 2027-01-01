# Acey Ducey

This is the Acey Ducey card game listing from the 1978 BASIC Computer Games
tradition. The runnable source is `source/aceyducey.bas`; the downloaded
upstream copy is retained as `source/aceyducey.upstream.bas`.

The game deals two ordered cards, accepts a bet, and deals a third card. A bet
wins when the third card is strictly between the first two. Entering `0`
declines a bet.

## Verification

The deterministic test seeds the interpreter, declines one hand, bets the full
bankroll on a known losing hand, and answers `NO` to the play-again prompt.
This covers compact `PRINT`/`INPUT` syntax, numeric expressions, `RND`,
conditional line jumps, and the losing game-over path.

```text
python interpreter/basic.py games/002-acey-ducey/source/aceyducey.bas
```

The scripted path is covered by `tests/test_acey_ducey.py`.
