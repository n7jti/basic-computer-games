# Amazing AI player

This player runs the real Amazing BASIC maze generator, parses its ASCII
output, verifies the perfect-maze guarantees, and reports a shortest path from
the randomized top entrance to the bottom exit.

```text
python games/003-amazing/ai-player/amazing_player.py
python games/003-amazing/ai-player/amazing_player.py --width 4 --height 3 --seed 12
```

The solver checks that all cells are present, walls are reciprocal, every cell
is reachable, and the graph has exactly one fewer edge than cells. It then
uses breadth-first search. BFS is preferred to A* here because every move has
equal cost and the maze is small; it is easy to teach and guarantees a
shortest path. A* with Manhattan distance is a useful future comparison.
