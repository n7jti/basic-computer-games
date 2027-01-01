import importlib.util
import io
import os
import sys
import unittest

PLAYER_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "games", "003-amazing",
    "ai-player",
    "amazing_player.py",
)
SPEC = importlib.util.spec_from_file_location("amazing_player", PLAYER_PATH)
PLAYER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = PLAYER
SPEC.loader.exec_module(PLAYER)


class AmazingPlayerTests(unittest.TestCase):
    def test_real_game_is_verified_and_solved(self):
        output = io.StringIO()
        error = io.StringIO()
        status = PLAYER.run_player(
            sys.executable,
            os.path.join(
                "games", "003-amazing", "source", "amazing.bas"
            ),
            3,
            3,
            seed=7,
            stdout=output,
            stderr=error,
        )
        self.assertEqual(status, 0)
        self.assertEqual(error.getvalue(), "")
        self.assertIn("AMAZING AI REPORT", output.getvalue())
        self.assertIn("Guarantees: connected, reciprocal, acyclic", output.getvalue())

    def test_rejects_disconnected_maze(self):
        maze = PLAYER.Maze(
            2, 2, (0, 0), (1, 1),
            {
                (0, 0): (),
                (0, 1): (),
                (1, 0): (),
                (1, 1): (),
            },
        )
        with self.assertRaisesRegex(ValueError, "disconnected"):
            PLAYER.verify_maze(maze)

    def test_rejects_cycle_instead_of_calling_it_perfect(self):
        maze = PLAYER.Maze(
            2, 2, (0, 0), (1, 1),
            {
                (0, 0): ((0, 1), (1, 0)),
                (0, 1): ((0, 0), (1, 1)),
                (1, 0): ((0, 0), (1, 1)),
                (1, 1): ((0, 1), (1, 0)),
            },
        )
        with self.assertRaisesRegex(ValueError, "not perfect"):
            PLAYER.verify_maze(maze)

    def test_rejects_nonreciprocal_edge(self):
        maze = PLAYER.Maze(
            2, 2, (0, 0), (1, 1),
            {
                (0, 0): ((0, 1),),
                (0, 1): (),
                (1, 0): (),
                (1, 1): (),
            },
        )
        with self.assertRaisesRegex(ValueError, "reciprocal"):
            PLAYER.verify_maze(maze)


if __name__ == "__main__":
    unittest.main()
