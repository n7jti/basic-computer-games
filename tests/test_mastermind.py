import unittest

from interpreter.basic import BasicRuntime


class MastermindTests(unittest.TestCase):
    def test_feedback_counts_both_whites_for_reversed_guess(self):
        output = []
        prompts = []
        state = {"guess": 0, "secret": "WB"}
        runtime = None

        def score(guess, secret):
            black = sum(a == b for a, b in zip(guess, secret))
            guesses = [a for a, b in zip(guess, secret) if a != b]
            secret_left = [b for a, b in zip(guess, secret) if a != b]
            white = sum(min(guesses.count(c), secret_left.count(c))
                        for c in set(guesses))
            return black, white

        def input_func(prompt):
            prompts.append(prompt)
            prompt_upper = prompt.upper()
            if "NUMBER OF COLORS" in prompt_upper:
                return "2"
            if "NUMBER OF POSITIONS" in prompt_upper:
                return "2"
            if "NUMBER OF ROUNDS" in prompt_upper:
                return "1"
            if "HIT RETURN" in prompt_upper:
                return ""
            if prompt.strip() == "?":
                state["guess"] += 1
                return "BW" if state["guess"] == 1 else "WB"
            if "BLACKS, WHITES" in prompt_upper:
                guess = "".join(runtime.arrays["H$"][(i,)] for i in (1, 2))
                return "%d,%d" % score(guess, state["secret"])
            raise AssertionError("unexpected prompt: %r" % prompt)

        runtime = BasicRuntime(output.append, input_func)
        runtime.rng.seed(7)
        with open("games/110-mastermind/source/mastermind.bas", encoding="utf-8") as source:
            runtime.load(source.read())
        runtime.run()

        text = "".join(output)
        self.assertIn("YOU HAVE  0  BLACKS AND  2  WHITES.", text)
        self.assertIn("YOU GUESSED IT IN  2  MOVES!", text)

    def test_complete_one_round(self):
        output = []
        prompts = []
        state = {"moves": 0, "secret": None, "feedback": 0}
        runtime = None

        def score(guess, secret):
            black = sum(a == b for a, b in zip(guess, secret))
            guesses = [a for a, b in zip(guess, secret) if a != b]
            secret_left = [b for a, b in zip(guess, secret) if a != b]
            white = sum(min(guesses.count(c), secret_left.count(c))
                        for c in set(guesses))
            return black, white

        def input_func(prompt):
            prompts.append(prompt)
            prompt_upper = prompt.upper()
            if "NUMBER OF COLORS" in prompt_upper:
                return "2"
            if "NUMBER OF POSITIONS" in prompt_upper:
                return "2"
            if "NUMBER OF ROUNDS" in prompt_upper:
                return "1"
            if "HIT RETURN" in prompt_upper:
                return ""
            if "BLACKS, WHITES" in prompt_upper:
                guess = "".join(runtime.arrays["H$"][(i,)] for i in (1, 2))
                result = score(guess, state["secret"])
                state["feedback"] += 1
                return "%d,%d" % result
            if prompt.strip() == "?":
                state["moves"] += 1
                if state["secret"] is None:
                    state["secret"] = "".join(
                        runtime.get("L$")[int(runtime.arrays["Q"][(i,)]) - 1]
                        for i in (1, 2)
                    )
                return "BB"
            raise AssertionError("unexpected prompt: %r" % prompt)

        runtime = BasicRuntime(output.append, input_func)
        runtime.rng.seed(1)
        with open("games/110-mastermind/source/mastermind.bas", encoding="utf-8") as source:
            runtime.load(source.read())
        runtime.run()

        text = "".join(output)
        self.assertTrue(runtime.stopped)
        self.assertEqual(state["feedback"], 2)
        self.assertIn("GAME OVER", text)
        self.assertIn("COMPUTER  2 ", text)
        self.assertIn("HUMAN     1 ", text)
        self.assertIn("? ", prompts)
        self.assertIn("HIT RETURN WHEN READY:? ", prompts)
        self.assertIn("  BLACKS, WHITES ? ", prompts)


if __name__ == "__main__":
    unittest.main()
