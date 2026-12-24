import io
import os
import subprocess
import sys
import tempfile
import unittest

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

    def test_load_resets_execution_state_and_keeps_configuration(self):
        output = []
        input_func = lambda _: "answer"
        runtime = BasicRuntime(output=output.append, input_func=input_func)
        runtime.breakpoints.add(90)
        runtime.load(
            "10 DATA 1:READ A:DIM B(2):B(1)=3:DEF FNA(X)=X+1\n"
            "20 FOR I=1 TO 2:GOSUB 40\n"
            "30 END\n"
            "40 STOP"
        )
        runtime.run()
        self.assertEqual(runtime.data_pos, 1)
        self.assertTrue(runtime.for_stack)
        self.assertTrue(runtime.return_stack)
        runtime.last_random = 0.9
        runtime.skip_line = True
        runtime.resume_index = 1
        runtime.returning = True
        runtime.paused = True
        runtime.pause_reason = "old"
        rng = runtime.rng

        runtime.load("10 DATA 2:READ A:END")
        self.assertEqual(runtime.vars, {})
        self.assertEqual(runtime.arrays, {})
        self.assertEqual(runtime.array_dims, {})
        self.assertEqual(runtime.functions, {})
        self.assertEqual(runtime.return_stack, [])
        self.assertEqual(runtime.for_stack, [])
        self.assertEqual(runtime.data_pos, 0)
        self.assertEqual(runtime.last_random, 0.5)
        self.assertEqual((runtime.pc, runtime.current_index), (0, 0))
        self.assertFalse(runtime.stopped or runtime.skip_line or runtime.returning or runtime.paused)
        self.assertIsNone(runtime.resume_index)
        self.assertEqual(runtime.pause_reason, "")
        self.assertEqual(runtime.breakpoints, {90})
        self.assertIs(runtime.rng, rng)
        self.assertEqual(runtime.output, output.append)
        self.assertIs(runtime.input, input_func)
        runtime.run()
        self.assertEqual(runtime.get("A"), 2)

    def test_repl_run_reloads_fresh_execution_state(self):
        result = subprocess.run(
            [sys.executable, "interpreter/basic.py"],
            input="10 DATA 1:READ A:B=B+1:PRINT A;B:END\nRUN\nRUN\nEXIT\n",
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.count(" 1  1 \n"), 2)
        self.assertEqual(result.stderr, "")

    def test_debug_restart_resets_state_and_preserves_breakpoints(self):
        with tempfile.NamedTemporaryFile("w", suffix=".bas", delete=False,
                                         encoding="utf-8") as handle:
            handle.write(
                "10 DATA 1:READ A:DIM B(2):B(1)=3\n"
                "20 FOR I=1 TO 2:GOSUB 40\n"
                "30 END\n"
                "40 STOP\n"
            )
            path = handle.name
        commands = iter(["BREAK 40", "CONTINUE", "SET DATA(1) = 9", "RESTART",
                         "VARS", "ARRAYS", "DATA", "WHERE", "BREAK",
                         "CONTINUE", "CONTINUE", "QUIT"])
        output = []
        try:
            debug_cli(path, input_func=lambda _: next(commands), output=output.append)
        finally:
            os.unlink(path)
        text = "\n".join(output)
        self.assertIn("(no scalar variables)", text)
        self.assertIn("(no arrays)", text)
        self.assertIn("READ pointer: 0\nDATA: 1", text)
        self.assertIn("GOSUB stack: []\nFOR stack: []", text)
        self.assertIn("Breakpoints: [40]", text)
        self.assertEqual(text.count("breakpoint at 40"), 2)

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

    def test_print_adjacent_expressions_without_tab(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.set("A$", "COACH")
        runtime.print_statement('A$ " ENTERS THE " "A) B"')
        self.assertEqual(output, ["COACH ENTERS THE A) B\n"])

    def test_print_imported_hockey_adjacent_expressions(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load(
            '10 DIM A$(10):DIM B$(10):'
            'A$(7)="CANADIENS":A$(2)="SMITH":B$(2)="JONES":'
            'R$="REF":END'
        )
        runtime.run()
        runtime.print_statement(' "WOULD THE " A$(7) " COACH ENTER HIS TEAM"')
        runtime.print_statement('R$ " WILL DROP THE PUCK BETWEEN " A$(2) " AND " B$(2)')
        self.assertEqual(output, [
            "WOULD THE CANADIENS COACH ENTER HIS TEAM\n",
            "REF WILL DROP THE PUCK BETWEEN SMITH AND JONES\n",
        ])

    def test_print_preserves_spaces_and_parentheses_in_quoted_strings(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.print_statement('TAB(3);"A) B"')
        self.assertEqual(output, ["   A) B\n"])

    def test_print_preserves_whitespace_before_function_or_array_parenthesis(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 DIM A$(10):A$(7)="COACH":END')
        runtime.run()
        runtime.print_statement('TAB (3);A$ (7)')
        self.assertEqual(output, ["   COACH\n"])

    def test_print_tab_positions_from_current_column(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 PRINT 1;TAB(5);1:END')
        runtime.run()
        self.assertEqual(output, [" 1    1 \n"])

    def test_print_tab_repeated_and_past_target_and_spc_relative(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 PRINT "A";TAB(4);"B";TAB(4);TAB(2);SPC(2);"C":END')
        runtime.run()
        self.assertEqual(output, ["A   B  C\n"])

    def test_print_tab_bounds_and_column_resets_on_load(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load('10 PRINT "AB";:END')
        runtime.run()
        runtime.load('10 PRINT TAB(0);TAB(-1);TAB(2);TAB(4.9);"X";SPC(-1):END')
        runtime.run()
        self.assertEqual(output, ["AB", "    X\n"])

    def test_print_column_across_statements_commas_and_line_resets(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.load(
            '10 PRINT "AB";:PRINT TAB(5);"C";:PRINT ,;TAB(16);"D"\n'
            '20 PRINT TAB(2);"E";CHR$(10);"F";TAB(3);"G"\n'
            '30 PRINT "H";CHR$(13);"I";TAB(3);"J":END'
        )
        runtime.run()
        self.assertEqual("".join(output),
                         "AB   C" + " " * 10 + "D\n"
                         "  E\nF  G\nH\rI  J\n")

    def test_print_column_resets_after_input(self):
        output = []
        runtime = BasicRuntime(output=output.append, input_func=lambda _: "answer")
        runtime.load('10 PRINT "LONG PROMPT";:INPUT A$:PRINT TAB(3);"X":END')
        runtime.run()
        self.assertEqual(output, ["LONG PROMPT", "   X\n"])

    def test_failed_print_does_not_change_output_column(self):
        output = []
        runtime = BasicRuntime(output=output.append)
        runtime.print_statement('"A";')
        with self.assertRaises(SyntaxError):
            runtime.print_statement('"B";UNKNOWN(1)')
        runtime.print_statement('TAB(3);"X"')
        self.assertEqual(output, ["A", "  X\n"])

    def test_print_semicolon_preserves_line_for_following_input(self):
        prompts = []
        stream = io.StringIO()
        runtime = BasicRuntime(
            input_func=lambda prompt: (prompts.append(prompt), "")[1],
            stdout=stream,
        )
        runtime.load('10 PRINT "MOVE # ";1;" GUESS ";:INPUT X$:END')
        runtime.run()
        printed = stream.getvalue()
        self.assertEqual(printed, "MOVE #  1  GUESS ")
        self.assertEqual(prompts, ["? "])

    def test_default_runtime_uses_supplied_console_streams(self):
        stdin = io.StringIO("Ada\n")
        stdout = io.StringIO()
        runtime = BasicRuntime(stdin=stdin, stdout=stdout)
        runtime.load('10 PRINT "NAME";:INPUT N$:PRINT N$:END')
        runtime.run()
        self.assertEqual(stdout.getvalue(), "NAME? Ada\n")

    def test_cli_pipes_input_and_keeps_program_output_on_stdout(self):
        with tempfile.NamedTemporaryFile("w", suffix=".bas", delete=False,
                                         encoding="utf-8") as handle:
            handle.write('10 INPUT "VALUE";A\n20 PRINT A:END\n')
            path = handle.name
        try:
            result = subprocess.run(
                [sys.executable, "interpreter/basic.py", path],
                input="7\n", text=True, capture_output=True, check=False,
            )
        finally:
            os.unlink(path)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "VALUE?  7 \n")
        self.assertEqual(result.stderr, "")

    def test_cli_reports_runtime_failure_on_stderr(self):
        with tempfile.NamedTemporaryFile("w", suffix=".bas", delete=False,
                                         encoding="utf-8") as handle:
            handle.write("10 GOTO 999\n")
            path = handle.name
        try:
            result = subprocess.run(
                [sys.executable, "interpreter/basic.py", path],
                text=True, capture_output=True, check=False,
            )
        finally:
            os.unlink(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("undefined line 999", result.stderr)

    def test_repl_and_debugger_can_be_driven_from_stdin(self):
        repl = subprocess.run(
            [sys.executable, "interpreter/basic.py"],
            input='10 PRINT "REPL"\nRUN\nEXIT\n',
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(repl.returncode, 0)
        self.assertIn("REPL\n", repl.stdout)
        self.assertEqual(repl.stderr, "")

        debugger = subprocess.run(
            [sys.executable, "interpreter/basic.py", "--debug",
             "tests/fixtures/debugger.bas"],
            input="STEP\nQUIT\n",
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(debugger.returncode, 0)
        self.assertIn("loaded; paused before first statement", debugger.stdout)
        self.assertIn("DEBUG> ", debugger.stdout)
        self.assertEqual(debugger.stderr, "")

        debugger_error = subprocess.run(
            [sys.executable, "interpreter/basic.py", "--debug",
             "tests/fixtures/debugger.bas"],
            input="SET A\nQUIT\n",
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(debugger_error.returncode, 0)
        self.assertIn("SET error: expected target = expression",
                      debugger_error.stderr)
        self.assertEqual(debugger_error.stdout.count("DEBUG> "), 2)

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

    def test_array_access_rejects_invalid_indexes_and_undeclared_arrays(self):
        cases = [
            ("", "A(0)", NameError),
            ("DIM A(2)", "A(100)", IndexError),
            ("DIM A(2)", "A(-1)", IndexError),
            ("DIM A(2)", "A(1.5)", IndexError),
            ("DIM A(2)", "A(0,1)", IndexError),
            ("DIM A(2,3)", "A(1)", IndexError),
            ("DIM A(2,3)", "A(1,4)", IndexError),
        ]
        for declaration, target, error in cases:
            for statement in (target + "=7", "X=" + target):
                with self.subTest(declaration=declaration, statement=statement):
                    runtime = BasicRuntime()
                    runtime.load("10 " + (declaration + ":" if declaration else "") +
                                 statement + ":END")
                    with self.assertRaises(RuntimeError) as raised:
                        runtime.run()
                    self.assertIsInstance(raised.exception.__cause__, error)
                    self.assertNotIn((100,), runtime.arrays.get("A", {}))

    def test_array_access_valid_boundaries_defaults_and_expressions(self):
        runtime = BasicRuntime()
        runtime.load('10 DIM A(2,3),B(2),S$(2)\n'
                     '20 B(0)=1:A(B(0),3)=7:S$(2)="OK"\n'
                     '30 X=A(1,3):Y=A(0,0):Z$=S$(0):W$=S$(2)\n'
                     '40 A(VAL(MID$("12",1,1)),2)=9:Q=ABS(-2):END')
        runtime.run()
        self.assertEqual(runtime.get("X"), 7.0)
        self.assertEqual(runtime.get("Y"), 0.0)
        self.assertEqual(runtime.get("Z$"), "")
        self.assertEqual(runtime.get("W$"), "OK")
        self.assertEqual(runtime.get("Q"), 2.0)
        self.assertEqual(runtime.arrays["A"][(1, 2)], 9.0)

    def test_input_and_debug_set_validate_array_indexes(self):
        runtime = BasicRuntime(input_func=lambda _: "7")
        runtime.load("10 DIM A(2):INPUT A(3):END")
        with self.assertRaises(RuntimeError) as raised:
            runtime.run()
        self.assertIsInstance(raised.exception.__cause__, IndexError)
        self.assertEqual(runtime.arrays["A"], {})
        for target in ("A(-1)", "A(1.5)", "A(0,1)", "B(0)"):
            with self.subTest(target=target):
                with self.assertRaises((IndexError, NameError)):
                    runtime.debug_set(target, "7")
        self.assertEqual(runtime.arrays["A"], {})

    def test_input_array_validation_precedes_all_assignments(self):
        runtime = BasicRuntime(input_func=lambda _: "7,8")
        runtime.load("10 DIM A(2):X=1:INPUT X,A(3):END")
        with self.assertRaises(RuntimeError) as raised:
            runtime.run()
        self.assertIsInstance(raised.exception.__cause__, IndexError)
        self.assertEqual(runtime.get("X"), 1.0)
        self.assertEqual(runtime.arrays["A"], {})

    def test_read_and_input_array_elements(self):
        responses = iter(['"HELLO"', ""])
        runtime = BasicRuntime(input_func=lambda _: next(responses))
        runtime.load('10 DIM A(2),S$(1):DATA 7\n'
                     '20 READ A(2):INPUT S$(0):INPUT S$(1):END')
        runtime.run()
        self.assertEqual(runtime.arrays["A"][(2,)], 7.0)
        self.assertEqual(runtime.arrays["S$"][(0,)], "HELLO")
        self.assertEqual(runtime.arrays["S$"][(1,)], "")

        runtime = BasicRuntime()
        runtime.load("10 DIM A(2):DATA 7:READ A(3):END")
        with self.assertRaises(RuntimeError) as raised:
            runtime.run()
        self.assertIsInstance(raised.exception.__cause__, IndexError)
        self.assertEqual(runtime.data_pos, 0)
        self.assertEqual(runtime.arrays["A"], {})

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
