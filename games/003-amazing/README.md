# Amazing

This is the `Amazing` maze-generation program from the Creative Computing
listing. The runnable source is `source/amazing.bas`; the downloaded upstream
copy is retained as `source/amazing.upstream.bas`.

The program asks for a maze width and length, then uses randomized traversal
to generate and print an ASCII maze. The interpreter RNG can be seeded for a
repeatable demonstration:

```text
python interpreter/basic.py --seed 7 games/003-amazing/source/amazing.bas
```

The deterministic integration path uses dimensions `3` by `3` and is covered
by `tests/test_amazing.py`.
