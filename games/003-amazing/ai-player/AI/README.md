# Amazing AI handoff

`amazing_player.py` treats the BASIC program's rendered maze as a verifiable
input format. It identifies the randomized top entrance and bottom exit,
reconstructs reciprocal cell edges, checks connectivity and the
`cells - 1` edge invariant, then solves with breadth-first search.

BFS is preferred to A* as the first implementation because every move costs
one step and the generated maze is small. It guarantees a shortest path while
also serving as an independent correctness oracle. A* with Manhattan
distance can be added later as a teaching comparison, but it should produce
the same shortest path on this grid.
