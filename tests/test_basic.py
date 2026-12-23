import io
import unittest
from contextlib import redirect_stdout

from interpreter.basic import BasicRuntime, debug_cli, lex, split_csv, split_statements


class BasicRuntimeTests(unittest.TestCase):
    def test_expression_alias_and_strings(self):
        runtime = BasicRuntime()
        self.assertEqual(runtime.eval("1+2*3"), 7)
        runtime.set("SCORE", 42)
        self.assertEqual(runtime.get("SC"), 42)
        self.assertEqual(runtime.call("LEFT$", ["ABCDE", 2]), "AB")
        self.assertEqual(runtime.call("MID$", ["ABCDE", 2, 2]), "BC")

    def test_syntax_helpers_reject_unterminated_constructs(self):
        with self.assertRaises(SyntaxError):
            lex('"unterminated')
        with self.assertRaises(SyntaxError):
            split_statements('PRINT "unterminated')
        with self.assertRaises(SyntaxError):
            split_csv('A,(1,2')

    def test_control_flow_and_function(self):
        runtime = BasicRuntime()
        runtime.load("10 DEF FNA(X)=X^2+1\n20 ON 2 GOTO 30,40\n30 A=0:END\n40 A=FNA(3):END")
        runtime.run()
        self.assertEqual(runtime.get("A"), 10)

    def test_false_if_skips_remainder_of_line(self):
        runtime = BasicRuntime()
        runtime.load("10 A=0:IF 0 THEN A=1:A=2\n20 END")
        runtime.run()
        self.assertEqual(runtime.get("A"), 0)

    def test_goto_from_colon_statement_starts_target_line(self):
        runtime = BasicRuntime()
        runtime.load("10 A=0:GOTO 30\n20 A=2\n30 A=1:END")
        runtime.run()
        self.assertEqual(runtime.get("A"), 1)

    def test_print_formats_numeric_values_with_microsoft_spacing(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 R=1:PRINT "ROUND NUMBER ";R;"----":END')
        runtime.run()
        self.assertEqual(output, ["ROUND NUMBER  1 ----\n"])

    def test_print_keeps_strings_unpadded_and_formats_negative_numbers(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 PRINT "A";-2;"B";"C":END')
        runtime.run()
        self.assertEqual(output, ["A-2 BC\n"])

    def test_print_semicolon_preserves_line_for_following_input(self):
        prompts = []
        runtime = BasicRuntime(input_func=lambda prompt: (prompts.append(prompt), "")[1])
        runtime.load('10 PRINT "MOVE # ";1;" GUESS ";:INPUT X$:END')
        with io.StringIO() as stream, redirect_stdout(stream):
            runtime.run()
            printed = stream.getvalue()
        self.assertEqual(printed, "MOVE #  1  GUESS ")
        self.assertEqual(prompts, ["? "])

    def test_unquoted_string_data(self):
        runtime = BasicRuntime()
        runtime.load("10 DATA BLACK,WHITE\n20 READ A$,B$:END")
        runtime.run()
        self.assertEqual(runtime.get("A$"), "BLACK")
        self.assertEqual(runtime.get("B$"), "WHITE")

    def test_next_named_outer_loop_discards_inner_loop(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 DIM G$(2)\n"
            "20 X$=\"BW\":L$=\"BW\":C9=2:P9=2\n"
            "30 FOR X=1 TO P9\n"
            "40 FOR Y=1 TO C9\n"
            "50 IF MID$(X$,X,1)=MID$(L$,Y,1) THEN 80\n"
            "60 NEXT Y\n"
            "70 GOTO 90\n"
            "80 G$(X)=MID$(X$,X,1)\n"
            "90 NEXT X\n"
            "100 END"
        )
        runtime.run()
        self.assertEqual(runtime.arrays["G$"][(1,)], "B")
        self.assertEqual(runtime.arrays["G$"][(2,)], "W")

    def test_debug_step_breakpoint_and_inspection(self):
        runtime = BasicRuntime()
        runtime.load("10 DIM A(2):A(1)=7\n20 DATA RED,BLUE\n30 READ X$:END")
        runtime.breakpoints.add(30)
        runtime.run(max_steps=1)
        self.assertTrue(runtime.paused)
        self.assertIn("Assignment:A(1)", runtime.debug_ast())
        runtime.step()
        self.assertIn("(1,): 7.0", runtime.debug_arrays())
        runtime.continue_run()
        self.assertTrue(runtime.paused)
        self.assertIn("breakpoint at 30", runtime.pause_reason)
        self.assertIn("READ pointer: 0", runtime.debug_data())
        runtime.continue_run()
        self.assertEqual(runtime.get("X$"), "RED")

    def test_debug_set_edits_scalars_arrays_and_data(self):
        runtime = BasicRuntime()
        runtime.load('10 DIM A(2),N$(1)\n20 DATA RED,BLUE\n30 END')
        runtime.run()
        self.assertEqual(runtime.debug_set("A", "2+3"), "A = 5.0")
        self.assertEqual(runtime.debug_set("N$", '"TEST"'), "N$ = 'TEST'")
        self.assertEqual(runtime.debug_set("A(1)", "A+1"), "A(1,) = 6.0")
        self.assertEqual(runtime.debug_set("DATA(1)", '"GREEN"'), "DATA(1) = 'GREEN'")
        self.assertEqual(runtime.get("A"), 5.0)
        self.assertEqual(runtime.get("N$"), "TEST")
        self.assertEqual(runtime.arrays["A"][(1,)], 6.0)
        self.assertEqual(runtime.data[0], "GREEN")

    def test_debug_set_rejects_invalid_target_without_mutation(self):
        runtime = BasicRuntime()
        runtime.load("10 A=7\n20 END")
        runtime.run()
        with self.assertRaises((IndexError, NameError, SyntaxError, ValueError)):
            runtime.debug_set("A(9)", "3")
        self.assertEqual(runtime.get("A"), 7.0)

    def test_debug_cli_file_session(self):
        commands = iter(["HELP", "SET A = 4", "VARS", "STEP", "WHERE", "RESTART", "BREAK 20",
                         "CONTINUE", "QUIT"])
        output = []
        debug_cli(
            "tests/fixtures/debugger.bas",
            input_func=lambda _: next(commands),
            output=output.append,
        )
        text = "\n".join(output)
        self.assertIn("paused before first statement", text)
        self.assertIn("Commands:", text)
        self.assertIn("SET target = expr", text)
        self.assertIn("A = 4.0", text)
        self.assertIn("line 20 statement 0: END", text)
        self.assertIn("breakpoint at 20", text)

    def test_input_prompt_and_multiple_variables(self):
        prompts = []
        responses = iter(["1", "hello"])
        runtime = BasicRuntime(input_func=lambda prompt: (prompts.append(prompt), next(responses))[1])
        runtime.load('10 INPUT "COMMAND";A,B$:END')
        runtime.run()
        self.assertEqual(prompts, ["COMMAND? ", "COMMAND?? "])
        self.assertEqual(runtime.get("A"), 1.0)
        self.assertEqual(runtime.get("B$"), "hello")

    def test_input_retries_extra_and_invalid_values_without_partial_assignment(self):
        prompts = []
        output = []
        responses = iter(["1,2,3", "x,ok", "4,good"])
        runtime = BasicRuntime(
            output=output.append,
            input_func=lambda prompt: (prompts.append(prompt), next(responses))[1],
        )
        runtime.load('10 INPUT A,B$:END')
        runtime.run()
        self.assertEqual(output, ["?Redo from start", "?Redo from start"])
        self.assertEqual(runtime.get("A"), 4.0)
        self.assertEqual(runtime.get("B$"), "good")
        self.assertEqual(prompts, ["? ", "? ", "? "])

    def test_input_quoted_commas_and_array_elements(self):
        responses = iter(['"HELLO, WORLD",7'])
        runtime = BasicRuntime(input_func=lambda _: next(responses))
        runtime.load("10 DIM A(2)\n20 INPUT A$,A(1):END")
        runtime.run()
        self.assertEqual(runtime.get("A$"), "HELLO, WORLD")
        self.assertEqual(runtime.arrays["A"][(1,)], 7.0)

    def test_input_accepts_blank_string(self):
        runtime = BasicRuntime(input_func=lambda _: "")
        runtime.load('10 INPUT "HIT RETURN WHEN READY:";X$:END')
        runtime.run()
        self.assertEqual(runtime.get("X$"), "")


if __name__ == "__main__":
    unittest.main()
