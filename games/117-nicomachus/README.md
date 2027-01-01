# Nicomachus

This directory contains the original BASIC listing(s) for **Nicomachus** from the
1978 *BASIC Computer Games* collection. The runnable source is `source/nicomachus.bas` and its upstream copy.
Each upstream file is retained byte-for-byte beside its local listing for
comparison and provenance.

## Verification

Run a listing with the repository BASIC interpreter, for example:

```text
python interpreter/basic.py games/117-nicomachus/source/nicomachus.bas
```

Game-specific fixtures and test notes belong in `tests/`; scan provenance and
comparison notes are documented in `source-comparison.md`.
