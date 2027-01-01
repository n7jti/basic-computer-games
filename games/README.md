# Game index

The repository contains the 96 numbered games from the upstream
`coding-horror/basic-computer-games` collection. Each game directory contains
the runnable BASIC source, an exact upstream copy, a source-comparison note,
the book pages (`scan/<Program Title>.pdf`), and test fixtures/documentation.

Each directory starts with the game's three-digit printed starting page in
the book, followed by its readable game ID. This makes directory listings
follow the table of contents; the IDs in `scans/metadata/programs.json`
remain unprefixed. The `source/` directory contains the primary listing plus
any alternate listings. For example:

```text
games/
  004-animal/
    README.md
    source/animal.bas
    source/animal.upstream.bas
    source-comparison.md
    scan/Animal.pdf
    tests/README.md
```

The games with game-specific AI players keep those players under their
own directories:

- `002-acey-ducey/ai-player/`
- `003-amazing/ai-player/`
- `110-mastermind/ai-player/`

No AI players were added to the remaining imported games.
