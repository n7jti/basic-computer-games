# Game index

The repository contains the 96 numbered games from the upstream
`coding-horror/basic-computer-games` collection. Each game directory contains
the runnable BASIC source, an exact upstream copy, a source-comparison note,
the book pages (`scan/<Program Title>.pdf`), and test fixtures/documentation.

The directory name uses a readable form of the upstream title and the
`source/` directory contains the primary listing plus any alternate listings.
For example:

```text
games/
  animal/
    README.md
    source/animal.bas
    source/animal.upstream.bas
    source-comparison.md
    scan/Animal.pdf
    tests/README.md
```

The four games with game-specific AI players keep those players under their
own directories:

- `acey-ducey/ai-player/`
- `amazing/ai-player/`
- `mastermind/ai-player/`

No AI players were added to the remaining imported games.
