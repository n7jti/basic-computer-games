# Mastermind AI handoff

The player is split into pure policy code and a subprocess console bridge.

- `all_codes` creates the deterministic universe.
- `score_guess` computes duplicate-aware black/white feedback.
- `filter_candidates` applies feedback constraints.
- `choose_guess` selects minimax guesses and returns a rationale.
- `run_player` drives the unchanged BASIC listing and records both phases.

The default configuration is 6 colors, 4 positions, 1 round. The bridge
currently supports one round; reject other values explicitly rather than
allowing a partially automated subprocess to hang. The default
human-phase universe has 1,296 codes, which is small enough for exhaustive
minimax partitioning. Larger spaces use the candidate-only fallback after code
generation. When changing the solver, preserve deterministic ordering so
reports and tests remain reproducible.

Both phases use random numbers. An optional integer seed is accepted by the
CLI and `run_player` and seeds both the BASIC interpreter and Python secret
selection for reproducible runs; an omitted seed uses system-seeded generators.
