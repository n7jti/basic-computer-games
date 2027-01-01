import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


MODULE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "games", "110-mastermind",
    "ai-player",
    "mastermind_player.py",
)
SPEC = importlib.util.spec_from_file_location("mastermind_player", MODULE_PATH)
PLAYER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = PLAYER
SPEC.loader.exec_module(PLAYER)


class MastermindPlayerTests(unittest.TestCase):
    def test_scoring_handles_duplicates(self):
        self.assertEqual(PLAYER.score_guess("BRRW", "BWRB"), (2, 1))
        self.assertEqual(PLAYER.score_guess("BBBB", "BBBB"), (4, 0))

    def test_filtering_keeps_only_feedback_consistent_codes(self):
        universe = PLAYER.all_codes(2, 2)
        filtered = PLAYER.filter_candidates(universe, "BB", (1, 0))
        self.assertEqual(filtered, ("BW", "WB"))

    def test_minimax_selection_is_deterministic_and_explainable(self):
        universe = PLAYER.all_codes(2, 2)
        decision = PLAYER.choose_guess(
            PLAYER.SolverState(universe), universe
        )
        self.assertEqual(decision.guess, "BB")
        self.assertEqual(decision.strategy, "minimax partition")
        self.assertIn("largest possible", decision.reason)

    def test_secret_selection_is_random_but_seedable(self):
        universe = PLAYER.all_codes(2, 2)
        first = PLAYER.choose_secret(universe, PLAYER.random.Random(1))
        second = PLAYER.choose_secret(universe, PLAYER.random.Random(2))
        repeat = PLAYER.choose_secret(universe, PLAYER.random.Random(1))
        self.assertNotEqual(first, second)
        self.assertEqual(first, repeat)

    def test_large_space_uses_candidate_fallback(self):
        universe = tuple("%04d" % value for value in range(6001))
        state = PLAYER.SolverState(("0000", "0001"), ("0000",))
        decision = PLAYER.choose_guess(state, universe, 5000)
        self.assertEqual(decision.strategy, "candidate-only fallback")
        self.assertEqual(decision.guess, "0001")

    def test_report_contains_moves_and_final_score(self):
        record = PLAYER.MoveRecord(
            "HUMAN", 1, "BB", 2, 0, 4, 1, "minimax partition",
            1, "minimizes the largest possible feedback partition",
        )
        report = PLAYER.format_report([record], [], "BB", 1, 2)
        self.assertIn("MASTERMIND AI REPORT", report)
        self.assertIn("Cand.before", report)
        self.assertIn("FINAL SCORE", report)
        self.assertIn("COMPUTER: 1", report)

    def test_rejects_unimplemented_multiple_rounds_before_starting_game(self):
        with self.assertRaisesRegex(ValueError, "exactly one round"):
            PLAYER.run_player(
                sys.executable,
                "games/110-mastermind/source/mastermind.bas",
                colors=2,
                positions=2,
                rounds=2,
                seed=1,
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )

    def test_runs_real_game_with_visible_console_streams(self):
        output = io.StringIO()
        error = io.StringIO()
        status = PLAYER.run_player(
            sys.executable,
            os.path.join(
                "games", "110-mastermind", "source", "mastermind.bas"
            ),
            colors=2,
            positions=2,
            rounds=1,
            seed=1,
            stdout=output,
            stderr=error,
        )
        self.assertEqual(status, 0)
        self.assertIn("MASTERMIND", output.getvalue())
        self.assertIn("MASTERMIND AI REPORT", output.getvalue())
        self.assertIn("FINAL SCORE", output.getvalue())
        self.assertEqual(error.getvalue(), "")

    def test_seeded_run_is_reproducible(self):
        outputs = []
        for _ in range(2):
            output = io.StringIO()
            error = io.StringIO()
            status = PLAYER.run_player(
                sys.executable,
                os.path.join(
                    "games", "110-mastermind", "source", "mastermind.bas"
                ),
                colors=2,
                positions=2,
                seed=123,
                stdout=output,
                stderr=error,
            )
            self.assertEqual(status, 0)
            self.assertEqual(error.getvalue(), "")
            outputs.append(output.getvalue())
        self.assertEqual(outputs[0], outputs[1])

    def test_no_argument_entry_point_works_outside_repository(self):
        result = subprocess.run(
            [sys.executable, MODULE_PATH],
            cwd=os.path.abspath(os.sep),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MASTERMIND AI REPORT", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_explicit_game_paths_work_outside_repository(self):
        source = os.path.join(
            os.path.dirname(
                os.path.dirname(
                    os.path.dirname(os.path.dirname(MODULE_PATH))
                )
            ),
            "games", "110-mastermind", "source", "mastermind.bas",
        )
        with tempfile.TemporaryDirectory() as directory:
            game = os.path.join(directory, "custom_mastermind.bas")
            shutil.copyfile(source, game)
            for path in ("custom_mastermind.bas", game):
                with self.subTest(path=path):
                    result = subprocess.run(
                        [sys.executable, MODULE_PATH, "--game", path,
                         "--colors", "2", "--positions", "2", "--seed", "1"],
                        cwd=directory,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        check=False,
                        timeout=30,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("MASTERMIND AI REPORT", result.stdout)
                    self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
