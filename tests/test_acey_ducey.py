import unittest

from interpreter.basic import BasicRuntime


class AceyDuceyTests(unittest.TestCase):
    def test_deterministic_losing_hand_and_play_again_exit(self):
        output = []
        prompts = []
        responses = iter(["0", "100", "NO"])
        runtime = BasicRuntime(
            output=output.append,
            input_func=lambda prompt: (
                prompts.append(prompt), next(responses)
            )[1],
        )
        runtime.rng.seed(1)
        with open("games/002-acey-ducey/source/aceyducey.bas",
                  encoding="utf-8") as source:
            runtime.load(source.read())

        runtime.run()

        text = "".join(output)
        self.assertTrue(runtime.stopped)
        self.assertEqual(
            prompts,
            ["WHAT IS YOUR BET? ", "WHAT IS YOUR BET? ",
             "TRY AGAIN (YES OR NO)? "],
        )
        self.assertIn("CHICKEN!!", text)
        self.assertIn("SORRY, YOU LOSE", text)
        self.assertIn("SORRY, FRIEND, BUT YOU BLEW YOUR WAD.", text)
        self.assertIn("O.K., HOPE YOU HAD FUN!", text)


if __name__ == "__main__":
    unittest.main()
