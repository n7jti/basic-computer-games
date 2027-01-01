import os
import unittest

from interpreter.basic import BasicRuntime


class AmazingTests(unittest.TestCase):
    def test_seeded_maze_generation_completes(self):
        output = []
        answers = iter(["1", "1", "3", "3"])

        def input_func(prompt):
            return next(answers)

        runtime = BasicRuntime(output.append, input_func)
        runtime.rng.seed(7)
        source_path = os.path.join(
            "games", "003-amazing", "source", "amazing.bas"
        )
        with open(source_path, encoding="utf-8") as source:
            runtime.load(source.read())
        runtime.run()

        text = "".join(output)
        self.assertTrue(runtime.stopped)
        self.assertIn("AMAZING PROGRAM", text)
        self.assertIn("MEANINGLESS DIMENSIONS.", text)
        self.assertIn(
            ".  .--.--.\n"
            "I        I\n"
            ":--:  :  .\n"
            "I     I  I\n"
            ":  :--:  .\n"
            "I  I     I\n"
            ":  :--:--.\n",
            text,
        )
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
