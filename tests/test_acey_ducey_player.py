import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch


MODULE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "games", "002-acey-ducey",
    "ai-player",
    "acey_ducey_player.py",
)
SPEC = importlib.util.spec_from_file_location("acey_ducey_player", MODULE_PATH)
PLAYER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = PLAYER
SPEC.loader.exec_module(PLAYER)


class AceyDuceyPlayerTests(unittest.TestCase):
    def test_probability_and_policy_are_explainable(self):
        self.assertAlmostEqual(PLAYER.win_probability(3, 13), 9 / 13)
        state = PLAYER.GameState(100, 3, 13)
        self.assertEqual(PLAYER.choose_bet(state), 19)
        self.assertEqual(
            PLAYER.choose_bet(PLAYER.GameState(100, 7, 8)), 0
        )

    def test_policy_never_bets_outside_bankroll_or_after_target(self):
        for bankroll in (0, 1, 10, 100):
            wager = PLAYER.choose_bet(
                PLAYER.GameState(bankroll, 2, 14)
            )
            self.assertGreaterEqual(wager, 0)
            self.assertLessEqual(wager, bankroll)
        self.assertEqual(
            PLAYER.choose_bet(PLAYER.GameState(1000, 2, 14)), 0
        )

    def test_positive_edge_always_bets_at_least_one_below_target(self):
        for bankroll in (1, 2, 10, 100):
            for low in range(2, 14):
                for high in range(low + 1, 15):
                    with self.subTest(bankroll=bankroll, low=low, high=high):
                        bet = PLAYER.choose_bet(
                            PLAYER.GameState(bankroll, low, high, target=101)
                        )
                        if PLAYER.win_probability(low, high) > 0.5:
                            self.assertGreaterEqual(bet, 1)
                            self.assertLessEqual(bet, bankroll)
                        else:
                            self.assertEqual(bet, 0)

    def test_one_dollar_does_not_bet_when_stopped(self):
        self.assertEqual(PLAYER.choose_bet(PLAYER.GameState(0, 2, 14)), 0)
        self.assertEqual(PLAYER.choose_bet(PLAYER.GameState(1, 2, 14, 1)), 0)

    def test_one_dollar_round_can_reach_target_or_go_broke(self):
        first_hand = (
            "YOU NOW HAVE 1 DOLLARS.\n"
            "HERE ARE YOUR NEXT TWO CARDS:\n7\n8\nWHAT IS YOUR BET? "
            "CHICKEN!!\n"
            "HERE ARE YOUR NEXT TWO CARDS:\n2\nACE\nWHAT IS YOUR BET? "
        )
        endings = (
            ("3\nYOU WIN!!!\nYOU NOW HAVE 2 DOLLARS.\n"
             "HERE ARE YOUR NEXT TWO CARDS:\n2\nACE\nWHAT IS YOUR BET? ",
             [call("0\n"), call("1\n")], "WIN"),
            ("2\nSORRY, YOU LOSE\nBLEW YOUR WAD\n"
             "TRY AGAIN (YES OR NO)? ",
             [call("0\n"), call("1\n"), call("NO\n")], "LOSS"),
        )
        for ending, writes, result in endings:
            with self.subTest(result=result):
                process = MagicMock()
                process.stdout = io.StringIO(first_hand + ending)
                process.stderr = io.StringIO()
                process.poll.return_value = None
                process.wait.return_value = 0
                output = io.StringIO()
                with patch.object(PLAYER.subprocess, "Popen", return_value=process):
                    status = PLAYER.run_player(
                        sys.executable, "game.bas", target=2,
                        stdout=output, stderr=io.StringIO(),
                    )
                self.assertEqual(status, 0)
                self.assertEqual(process.stdin.write.call_args_list, writes)
                self.assertIn("WAIT", output.getvalue())
                self.assertIn(result, output.getvalue())

    def test_card_and_output_parsers(self):
        transcript = (
            "YOU NOW HAVE  100  DOLLARS.\n"
            "HERE ARE YOUR NEXT TWO CARDS: \n"
            " 3 \nKING\n\nWHAT IS YOUR BET? "
        )
        self.assertEqual(PLAYER.parse_hand(transcript), (3, 13))
        self.assertEqual(PLAYER.parse_bankroll(transcript), 100)
        self.assertEqual(PLAYER.card_value("queen"), 12)

    def test_round_summary_calculates_expected_and_actual_change(self):
        state = PLAYER.GameState(100, 3, 13)
        summary = PLAYER.summarize_round(
            1, state, 19, "3\nYOU WIN!!!\nYOU NOW HAVE  119  DOLLARS.\n",
            119,
        )
        self.assertEqual(summary.result, "WIN")
        self.assertAlmostEqual(summary.expected_change, 7.3076923)
        self.assertEqual(summary.actual_change, 19)
        self.assertIn("Exp.change", PLAYER.format_report([summary]))
        self.assertIn("POSITIVE EDGE", PLAYER.format_report([summary]))

    def test_runs_real_game_to_small_target_with_console_streams(self):
        output = io.StringIO()
        error = io.StringIO()
        status = PLAYER.run_player(
            sys.executable,
            os.path.join(
                "games", "002-acey-ducey", "source", "aceyducey.bas"
            ),
            target=101,
            stdout=output,
            stderr=error,
        )
        self.assertEqual(status, 0)
        self.assertIn("ACEY DUCEY CARD GAME", output.getvalue())
        self.assertEqual(error.getvalue(), "")

    def test_cli_finds_bundled_paths_outside_repository(self):
        # AI-003: bundled paths do not depend on the caller's directory.
        with tempfile.TemporaryDirectory() as directory:
            for arguments in (
                [],
                ["--game", os.path.join(
                    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "games", "002-acey-ducey", "source", "aceyducey.bas",
                )],
            ):
                with self.subTest(arguments=arguments):
                    result = subprocess.run(
                        [sys.executable, os.path.abspath(MODULE_PATH),
                         "--target", "100", *arguments],
                        cwd=directory, capture_output=True, text=True,
                        timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("ACEY DUCEY CARD GAME", result.stdout)
                    self.assertEqual(result.stderr, "")

    def test_cli_preserves_explicit_relative_game_path(self):
        # AI-003: explicitly supplied game paths remain relative to the caller.
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "custom.bas"), "w") as game:
                game.write('10 PRINT "CUSTOM GAME"\n20 END\n')
            result = subprocess.run(
                [sys.executable, os.path.abspath(MODULE_PATH),
                 "--interpreter", sys.executable, "--game", "custom.bas"],
                cwd=directory, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("CUSTOM GAME", result.stdout)
            self.assertNotIn("ACEY DUCEY CARD GAME", result.stdout)
            self.assertEqual(result.stderr, "")

    def test_cli_uses_explicit_interpreter(self):
        # AI-003: an explicit Python executable is not replaced by the default.
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "missing-python")
            result = subprocess.run(
                [sys.executable, os.path.abspath(MODULE_PATH),
                 "--interpreter", missing, "--target", "100"],
                cwd=directory, capture_output=True, text=True, timeout=15,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("AI player error:", result.stderr)


if __name__ == "__main__":
    unittest.main()
