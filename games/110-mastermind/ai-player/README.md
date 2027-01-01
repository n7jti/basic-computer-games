# Mastermind AI player

`mastermind_player.py` plays both roles in the repository's Mastermind II
listing through the real BASIC interpreter:

1. It guesses the computer's hidden combination.
2. It chooses a random secret and gives exact feedback to the BASIC computer
   while it guesses.

Run the default teaching configuration from the repository root:

```text
python games/110-mastermind/ai-player/mastermind_player.py
```

The defaults are six colors, four positions, and one round. Colors and
positions can be changed for small experiments:

```text
python games/110-mastermind/ai-player/mastermind_player.py --colors 2 --positions 2
```

The bundled game is found relative to the player. When using `--game` to
select another BASIC listing, relative paths are resolved from the current
working directory.

The current bridge intentionally supports one round only. Passing another
`--rounds` value reports an explicit error instead of leaving a subprocess
waiting for input.

Both the BASIC computer's secret and the Python player's secret are random on
each run. Use `--seed N` to seed both random generators for a repeatable
complete run:

```text
python games/110-mastermind/ai-player/mastermind_player.py --seed 42
```

The BASIC transcript is forwarded live to stdout. After the game, the player
prints every move, black/white feedback, candidate counts, the minimax
partition metric, the policy rationale, and the final score.

## Strategy

The human-guess phase starts with every possible code as a candidate. After a
guess, candidates inconsistent with the observed black/white result are
removed. For the next guess, the player partitions the candidates by the
feedback each possible guess would produce and minimizes the largest
partition. This is the classic minimax idea behind strong Mastermind solvers.

For very large generated code spaces, the player reports a candidate-only
fallback rather than paying the full minimax cost. The scoring function is
pure and duplicate-aware, so the same rules are used for candidate filtering
and for scoring the BASIC computer's guesses.

The implementation intentionally does not train an ML model. Mastermind is a
small deterministic constraint problem: exact feedback and candidate
elimination are more reproducible and easier for a learner to inspect than
trained weights.

## How this compares with the BASIC program

The BASIC listing does not use machine learning, and it does not maintain the
full set of possible secret combinations. In its computer-guess phase
(around lines 740-1080), it:

1. Uses `RND(1)` to select a still-available index.
2. Advances a counter through the generated combinations.
3. Scores the resulting guess.
4. Uses the `I()` array as a coarse mask to reject some future choices when
   the observed feedback does not match.

This is a clever small-program heuristic for 1970s BASIC, but it is not an
exact constraint solver. Its search order depends on randomness, its
elimination state is much less expressive than a set of complete candidate
codes, and the game gives it at most ten guesses. It can therefore use all
ten moves and print that its CPU had an “off day.”

The Python player is stronger when it is guessing the hidden combination:

| Capability | BASIC computer player | Python AI player |
| --- | --- | --- |
| Learning method | Randomized heuristic and partial elimination | Exact feedback filtering plus minimax |
| State retained | An `I()` availability mask and enumeration counter | Every code consistent with all feedback |
| Guess selection | Random available index, then sequential progression | Guess minimizing the largest possible remaining partition |
| Duplicate handling | Uses the BASIC scoring subroutine | Uses the same duplicate-aware scoring rule for filtering and scoring |
| Worst-case game limit | Ten moves in the BASIC listing | Still ten moves when playing through that listing |

“More powerful” is not one fixed multiplier: the Python solver does more work
per move to make each move more informative, while the BASIC program spends
very little computation choosing a guess. For a concrete default-size
experiment (six colors and four positions, or `6**4 = 1,296` possible codes),
the Python solver was sampled on 20 secrets and solved them in 2–5 moves,
averaging 4.5 moves. That is a measurement of the current deterministic
tie-breaking policy, not a proof that every one of the 1,296 secrets takes at
most five moves. The BASIC strategy has no comparable exact guarantee and can
consume its ten-move budget.

The comparison also has an important teaching caveat: when the Python player
is in the second phase, it is not making the BASIC program smarter. It picks
a secret and computes mathematically correct feedback for the BASIC program's
guesses. The improved minimax strategy is used in the first phase, where the
Python player is the one doing the guessing.
