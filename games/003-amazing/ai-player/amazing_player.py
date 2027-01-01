"""Verify and solve mazes printed by the Amazing BASIC game.

Amazing prints a perfect rectangular maze rather than asking the player to
type moves.  This module treats the rendered maze as an input format:

* ``parse_maze`` reconstructs cells and openings from the ASCII walls;
* ``verify_maze`` checks the guarantees expected from a perfect maze;
* ``solve_maze`` uses breadth-first search to return a shortest path.

The command-line player runs the real BASIC program through the subprocess
console boundary, forwards its transcript, and prints a teaching report.
Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from typing import TextIO


Coordinate = tuple[int, int]


@dataclass(frozen=True)
class Maze:
    """A parsed Amazing maze and its graph of legal internal moves."""

    width: int
    height: int
    start: Coordinate
    goal: Coordinate
    neighbors: dict[Coordinate, tuple[Coordinate, ...]]


def _add_edge(
    neighbors: dict[Coordinate, set[Coordinate]],
    first: Coordinate,
    second: Coordinate,
) -> None:
    neighbors[first].add(second)
    neighbors[second].add(first)


def _find_top_border(lines: list[str], width: int) -> int:
    expected_length = 3 * width + 1
    for index, line in enumerate(lines):
        if (
            len(line) == expected_length
            and line.startswith(".")
            and line.endswith(".")
        ):
            return index
    raise ValueError("could not find Amazing maze top border")


def parse_maze(text: str, width: int, height: int) -> Maze:
    """Parse Amazing's ASCII maze and reconstruct its undirected graph."""
    if width <= 1 or height <= 1:
        raise ValueError("maze dimensions must both be greater than one")

    lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    top_index = _find_top_border(lines, width)
    expected_length = 3 * width + 1
    required_lines = 1 + 2 * height
    maze_lines = lines[top_index:top_index + required_lines]
    if len(maze_lines) != required_lines:
        raise ValueError("Amazing output ended before the complete maze")

    top = maze_lines[0]
    if len(top) != expected_length:
        raise ValueError("invalid Amazing top border width")
    top_openings = [
        column for column in range(width)
        if top[3 * column:3 * column + 3] == ".  "
    ]
    if len(top_openings) != 1:
        raise ValueError("Amazing maze must have exactly one top entrance")
    start = (0, top_openings[0])

    mutable: dict[Coordinate, set[Coordinate]] = {
        (row, column): set()
        for row in range(height)
        for column in range(width)
    }
    bottom_openings: list[int] = []

    for row in range(height):
        vertical = maze_lines[1 + 2 * row]
        horizontal = maze_lines[2 + 2 * row]
        if (
            len(vertical) != expected_length
            or not vertical.startswith("I")
            or not vertical.endswith("I")
        ):
            raise ValueError("invalid Amazing vertical wall row")
        if (
            len(horizontal) != expected_length
            or not horizontal.startswith(":")
            or not horizontal.endswith(".")
        ):
            raise ValueError("invalid Amazing horizontal wall row")

        for column in range(width - 1):
            wall_position = 3 * (column + 1)
            if vertical[wall_position] != "I":
                _add_edge(
                    mutable,
                    (row, column),
                    (row, column + 1),
                )

        for column in range(width):
            opening = horizontal[3 * column:3 * column + 3] == ":  "
            if row == height - 1:
                if opening:
                    bottom_openings.append(column)
            elif opening:
                _add_edge(
                    mutable,
                    (row, column),
                    (row + 1, column),
                )

    if len(bottom_openings) != 1:
        raise ValueError("Amazing maze must have exactly one bottom exit")
    goal = (height - 1, bottom_openings[0])
    return Maze(
        width,
        height,
        start,
        goal,
        {cell: tuple(sorted(edges)) for cell, edges in mutable.items()},
    )


def verify_maze(maze: Maze) -> None:
    """Assert Amazing's perfect-maze guarantees or raise ``ValueError``."""
    cells = {
        (row, column)
        for row in range(maze.height)
        for column in range(maze.width)
    }
    if set(maze.neighbors) != cells:
        raise ValueError("maze graph does not contain exactly all cells")
    if maze.start not in cells or maze.goal not in cells:
        raise ValueError("maze entrance or exit is outside the grid")

    edge_count = 0
    for cell, neighbors in maze.neighbors.items():
        for neighbor in neighbors:
            if neighbor not in cells:
                raise ValueError("maze edge leaves the grid")
            if cell not in maze.neighbors.get(neighbor, ()):
                raise ValueError("maze edges are not reciprocal")
            edge_count += 1
    edge_count //= 2

    reachable = {maze.start}
    pending = deque([maze.start])
    while pending:
        cell = pending.popleft()
        for neighbor in maze.neighbors[cell]:
            if neighbor not in reachable:
                reachable.add(neighbor)
                pending.append(neighbor)
    if reachable != cells:
        raise ValueError("maze is disconnected")
    if edge_count != len(cells) - 1:
        raise ValueError(
            "maze is not perfect: expected %d edges, found %d"
            % (len(cells) - 1, edge_count)
        )


def solve_maze(maze: Maze) -> tuple[Coordinate, ...]:
    """Return a shortest entrance-to-exit path using breadth-first search."""
    verify_maze(maze)
    pending = deque([maze.start])
    previous: dict[Coordinate, Coordinate | None] = {maze.start: None}
    while pending:
        cell = pending.popleft()
        if cell == maze.goal:
            path = []
            while cell is not None:
                path.append(cell)
                cell = previous[cell]
            return tuple(reversed(path))
        for neighbor in maze.neighbors[cell]:
            if neighbor not in previous:
                previous[neighbor] = cell
                pending.append(neighbor)
    raise ValueError("maze exit cannot be reached from its entrance")


def format_report(maze: Maze, path: tuple[Coordinate, ...]) -> str:
    """Format verification results and the path for a learner."""
    directions = []
    for first, second in zip(path, path[1:]):
        delta = (second[0] - first[0], second[1] - first[1])
        directions.append({(-1, 0): "N", (1, 0): "S",
                           (0, -1): "W", (0, 1): "E"}[delta])
    return (
        "\nAMAZING AI REPORT\n"
        "Dimensions: %d x %d\n"
        "Entrance: %s\n"
        "Exit: %s\n"
        "Cells verified: %d\n"
        "Edges verified: %d\n"
        "Shortest path length: %d\n"
        "Path: %s\n"
        "Guarantees: connected, reciprocal, acyclic perfect maze\n"
        % (
            maze.width,
            maze.height,
            maze.start,
            maze.goal,
            maze.width * maze.height,
            maze.width * maze.height - 1,
            len(path) - 1,
            "".join(directions) or "(already at exit)",
        )
    )


def run_player(
    interpreter: str,
    game: str,
    width: int,
    height: int,
    seed: int | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    """Run Amazing, forward its transcript, verify it, and print the path."""
    repository = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )))
    basic = os.path.join(repository, "interpreter", "basic.py")
    command = [interpreter, basic]
    if seed is not None:
        command.extend(["--seed", str(seed)])
    command.append(game)
    result = subprocess.run(
        command,
        input="%d\n%d\n" % (width, height),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    stdout.write(result.stdout)
    stdout.flush()
    if result.stderr:
        stderr.write(result.stderr)
        stderr.flush()
    if result.returncode != 0:
        return result.returncode
    maze = parse_maze(result.stdout, width, height)
    path = solve_maze(maze)
    stdout.write(format_report(maze, path))
    stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse CLI options and report user-facing failures on stderr."""
    repository = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description="Solve Amazing mazes")
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--height", type=int, default=3)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument(
        "--game",
        default=os.path.join(
            repository, "source", "amazing.bas"
        ),
    )
    parser.add_argument("--interpreter", default=sys.executable)
    args = parser.parse_args(argv)
    try:
        return run_player(
            args.interpreter,
            args.game,
            args.width,
            args.height,
            seed=args.seed,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
    except (OSError, ValueError, RuntimeError) as error:
        sys.stderr.write("Amazing AI error: %s\n" % error)
        sys.stderr.flush()
        return 1


if __name__ == "__main__":
    sys.exit(main())
