# Mastermind

This is the Creative Computing Mastermind II listing by Steve North. The
working source is `source/mastermind.bas`; the downloaded upstream copy is
retained as `source/mastermind.upstream.bas`.

The book pages are in [`scan/Master Mind.pdf`](<scan/Master Mind.pdf>). This game is
being used as an interpreter compatibility exercise because it combines DATA,
arrays, string operations, subroutines, and interactive input.

## Verification

A deterministic one-round scripted game was completed with two colors, two
positions, and the human guess `BB`. The computer-guess phase also completed,
and the final score was Computer 2 / Human 1.

```text
2
2
1
(human guesses)
(return)
(feedback for each computer guess)
```

The same end-to-end path is covered by
`tests/test_mastermind.py`.
