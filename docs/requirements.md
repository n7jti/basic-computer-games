# BASIC Interpreter Requirements

This is the living requirements baseline for the interpreter. Requirements
describe the intended ANSI Minimal BASIC plus Microsoft BASIC-80 behavior
needed by the games in this repository. `Implemented` means covered by current
tests; `Partial` means some behavior exists but important cases remain; and
`Planned` means the requirement is documented but not yet implemented.

When a defect or new compatibility rule is found:

1. Add or refine a requirement here.
2. Add a focused regression test linked to its requirement ID.
3. Run the complete test and coverage workflow.

## Traceability

| ID | Requirement | Status | Tests |
| --- | --- | --- | --- |
| LEX-001 | Accept line-numbered source with `\n`, `\r\n`, or `\r` line endings. | Implemented | `BasicRuntimeTests` source-loading tests |
| LEX-002 | Accept multiple statements separated by `:` outside string literals. | Implemented | `test_false_if_skips_remainder_of_line` |
| LEX-003 | Accept `REM` and apostrophe comments without treating comment punctuation as syntax. | Partial | game execution tests |
| LEX-004 | Accept compact 1970s forms such as `FORI=1TO8` and `IFX=1THEN100`. | Partial | `test_next_named_outer_loop_discards_inner_loop` |
| LEX-005 | Preserve strings and punctuation containing colons, commas, and operators. | Implemented | `test_input_quoted_commas_and_array_elements` |
| EXP-001 | Apply arithmetic precedence for `+`, `-`, `*`, `/`, and `^`. | Implemented | diagnostics, `test_expression_alias_and_strings` |
| EXP-002 | Support unary plus/minus and parentheses. | Implemented | diagnostics |
| EXP-003 | Support relational aliases `=`, `<>`, `><`, `<`, `>`, `<=`, `=<`, `>=`, `=>`. | Implemented | diagnostics |
| EXP-004 | Support `AND`, `OR`, and `NOT` with Microsoft integer truth values (`-1`/`0`). | Implemented | diagnostics |
| EXP-005 | Build and expose a deterministic AST for the current expression/statement. | Implemented | debugger tests |
| VAR-001 | Use default numeric variables and `$`-suffixed string variables. | Implemented | `test_expression_alias_and_strings` |
| VAR-002 | Treat only the first two variable-name characters as significant. | Implemented | `test_expression_alias_and_strings` |
| VAR-003 | Initialize unseen numeric variables to `0` and strings to `""`. | Implemented | runtime and INPUT tests |
| VAR-004 | Support one- and two-dimensional arrays with `DIM`, including indices `0` through the declared bound. | Partial | `test_next_named_outer_loop_discards_inner_loop`, debugger tests |
| VAR-005 | Reject or clearly report invalid array dimensions and indexes. | Partial | `test_array_access_rejects_invalid_indexes_and_undeclared_arrays` |
| VAR-006 | Require `DIM` before array access; reject wrong numbers of indexes, non-integer indexes, and indexes outside `0` through the declared bound on expression reads, assignments, `READ`, `INPUT`, and debugger `SET`. Unassigned valid elements default to `0` or `""` according to type. | Implemented | `test_array_access_rejects_invalid_indexes_and_undeclared_arrays`, `test_array_access_valid_boundaries_defaults_and_expressions`, `test_input_and_debug_set_validate_array_indexes`, `test_input_array_validation_precedes_all_assignments`, `test_read_and_input_array_elements` |
| CTRL-001 | Implement `GOTO`, `GOSUB`, `RETURN`, `STOP`, and `END`. | Implemented | control-flow and game tests |
| CTRL-002 | Implement `IF ... THEN` with line-number and inline actions. | Partial | `test_false_if_skips_remainder_of_line` |
| CTRL-003 | Correctly handle false `IF` branches and colon-separated remainder semantics for the target dialect. | Partial | `test_false_if_skips_remainder_of_line` |
| CTRL-004 | Implement `ON expr GOTO` and `ON expr GOSUB`. | Implemented | `test_control_flow_and_function` |
| CTRL-005 | Implement `FOR ... TO ... STEP` and named/unnamed `NEXT`, including nested-loop unwinding used by Mastermind. | Implemented | `test_next_named_outer_loop_discards_inner_loop` |
| CTRL-006 | Report undefined line targets and invalid control-flow stack operations clearly. | Partial | runtime error context tests |
| CTRL-007 | A jump from a colon-separated statement starts execution at statement 0 of the target line. | Implemented | `BasicRuntimeTests.test_goto_from_colon_statement_starts_target_line`, `MastermindTests.test_feedback_counts_both_whites_for_reversed_guess` |
| DATA-001 | Load unquoted and quoted `DATA` values. | Implemented | `test_unquoted_string_data` |
| DATA-002 | Implement `READ` with a persistent DATA pointer and `RESTORE`. | Implemented | `test_unquoted_string_data`, debugger tests |
| DATA-003 | Report DATA exhaustion and type mismatches clearly. | Planned | — |
| IO-001 | Implement `PRINT` expressions, `;`, comma tab zones, `TAB`, and `SPC`. | Partial | `BasicRuntimeTests.test_print_formats_numeric_values_with_microsoft_spacing` |
| IO-008 | Format numeric `PRINT` values with a leading blank for nonnegative values and a trailing blank; do not pad string values. | Implemented | `test_print_formats_numeric_values_with_microsoft_spacing`, `test_print_keeps_strings_unpadded_and_formats_negative_numbers` |
| IO-002 | Implement Microsoft BASIC `INPUT` prompt output as `prompt? ` with one trailing space. | Implemented | INPUT edge tests, `MastermindTests` |
| IO-003 | Support no-prompt INPUT and prompt forms such as `INPUT"COMMAND";A$`. | Implemented | `test_input_prompt_and_multiple_variables` |
| IO-004 | Support comma-separated multiple numeric/string variables and array elements without partial assignment. | Implemented | INPUT edge tests |
| IO-005 | Accept blank input for string variables, including “press return” prompts. | Implemented | `test_input_accepts_blank_string`, Mastermind |
| IO-006 | Retry incomplete input with a continuation prompt and retry excess/type-invalid input with `?Redo from start`. | Implemented | `test_input_retries_extra_and_invalid_values_without_partial_assignment` |
| IO-007 | Implement `PRINT USING` gracefully. | Partial | — |
| IO-009 | A trailing `PRINT` semicolon suppresses the newline so a following colon-separated `INPUT` prompt remains on the same terminal line. | Implemented | `test_print_semicolon_preserves_line_for_following_input` |
| IO-010 | Route BASIC, REPL, and debugger interaction through explicit stdin/stdout streams, route diagnostics and failures to stderr, flush interactive output, support piping/redirection and embedding, and return zero only for normal completion or user exit. | Implemented | `test_default_runtime_uses_supplied_console_streams`, `test_cli_pipes_input_and_keeps_program_output_on_stdout`, `test_cli_reports_runtime_failure_on_stderr`, `test_repl_and_debugger_can_be_driven_from_stdin` |
| IO-011 | `TAB(n)` pads to zero-based output column `n`, or emits no spaces if already at or past it; `SPC(n)` adds `n` spaces relative to the current position. Track columns across continued PRINT statements, use them for comma zones, and reset on carriage return, newline, or completed INPUT. | Implemented | `test_print_tab_positions_from_current_column`, `test_print_tab_repeated_and_past_target_and_spc_relative`, `test_print_tab_bounds_and_column_survives_load`, `test_print_column_across_statements_commas_and_line_resets`, `test_print_column_resets_after_input`, `test_failed_print_does_not_change_output_column` |
| FN-001 | Implement required math functions, including floor behavior for `INT`. | Partial | diagnostics |
| FN-002 | Implement `RND` repeat, next-value, and reseed semantics. | Partial | game tests |
| FN-003 | Implement required string functions and slicing behavior. | Implemented | `test_expression_alias_and_strings` |
| FN-004 | Implement single-line `DEF FN` functions. | Implemented | `test_control_flow_and_function` |
| RUN-001 | Execute Super Star Trek through startup and representative gameplay paths. | Partial | game smoke execution |
| RUN-002 | Execute Mastermind through a complete deterministic human/computer round. | Implemented | `MastermindTests.test_complete_one_round` |
| RUN-003 | Execute Acey Ducey through deterministic betting, losing, and play-again paths. | Implemented | `AceyDuceyTests.test_deterministic_losing_hand_and_play_again_exit` |
| RUN-004 | Loading source starts fresh execution state, including variables, arrays and dimensions, DATA cursor, user functions, control-flow stacks, last random value, position and execution flags; retain I/O configuration, random generator and breakpoints. REPL `RUN` and debugger `RESTART` reload the source; stepping and continuing preserve state. | Implemented | `test_load_resets_execution_state_and_keeps_configuration`, `test_repl_run_reloads_fresh_execution_state`, `test_debug_restart_resets_state_and_preserves_breakpoints`, `test_debug_step_breakpoint_and_inspection` |
| RUN-005 | Execute Amazing with seeded randomized maze generation, dimension validation, two-dimensional arrays, nested control flow, and ASCII output. | Implemented | `AmazingTests.test_seeded_maze_generation_completes` |
| AI-006 | Provide an Amazing AI player that parses the rendered maze, verifies dimensions/connectivity/reciprocal walls/acyclicity and the `cells - 1` edge guarantee, then reports a shortest entrance-to-exit BFS path. | Implemented | `AmazingPlayerTests` |
| AI-001 | Provide a standard-library Acey Ducey player with a pure state-vector decision function, legal bankroll-safe bets, visible subprocess console I/O, target/zero-bankroll stopping, and computer-speed execution. | Implemented | `AceyDuceyPlayerTests` |
| AI-002 | Print an aligned final Acey Ducey report with per-round cards, bet, result, probability, net expected change, actual change, bankroll progression, and policy reason. | Implemented | `AceyDuceyPlayerTests.test_round_summary_calculates_expected_and_actual_change`, real-player subprocess test |
| AI-003 | Locate the bundled interpreter and default Acey Ducey game independently of the caller's working directory; preserve explicitly supplied game paths and Python executables. | Implemented | `AceyDuceyPlayerTests.test_cli_finds_bundled_paths_outside_repository`, `test_cli_preserves_explicit_relative_game_path`, `test_cli_uses_explicit_interpreter` |
| AI-004 | Below the target and above zero bankroll, wager at least one dollar on positive-edge hands, including when half Kelly rounds down to zero; wait on non-positive-edge hands. Preserve target and zero-bankroll stopping. | Implemented | `AceyDuceyPlayerTests.test_positive_edge_always_bets_at_least_one_below_target`, `test_one_dollar_does_not_bet_when_stopped`, `test_one_dollar_round_can_reach_target_or_go_broke` |
| AI-005 | Provide a standard-library Mastermind player for both human-guess and computer-guess phases, with duplicate-aware scoring, minimax candidate elimination, large-space fallback, random choices in both phases controlled by an optional seed for reproducible complete runs, visible subprocess I/O, and a detailed move/final-score report. | Implemented | `MastermindPlayerTests` |
| CLI-001 | Run a `.bas` file with `python interpreter/basic.py FILE`. | Implemented | CLI smoke tests |
| CLI-002 | Provide BASIC REPL commands `RUN`, `LIST`, `LOAD`, `NEW`, and `EXIT`. | Implemented | CLI tests |
| CLI-003 | Provide debugger CLI mode with line breakpoints, stepping, inspection, AST, restart, help, and quit. | Implemented | `test_debug_cli_file_session` |
| DBG-001 | Preserve execution state while stepping through loops, subroutines, and DATA. | Implemented | `test_debug_step_breakpoint_and_inspection` |
| DBG-002 | While paused, allow `SET target = expression` edits to scalar variables, array elements, and `DATA(n)` values using BASIC expression evaluation; reject invalid edits without partial mutation. | Implemented | `test_debug_set_edits_scalars_arrays_and_data`, `test_debug_set_rejects_invalid_target_without_mutation`, `test_debug_cli_file_session` |
| PORT-001 | Use only Python 3 standard-library modules at runtime and work on Windows, macOS, and Linux. | Partial | CI on Windows/Ubuntu |
| TEST-001 | Run all repository tests through one reproducible command in CI. | Implemented | GitHub Actions workflow |
| TEST-002 | Produce code coverage reports and maintain requirements-to-test traceability. | Implemented | GitHub Actions workflow, this document |

## Coverage interpretation

Coverage is initially report-only. A high line percentage does not prove that
the BASIC dialect is complete; requirements coverage and end-to-end game
execution are separate quality signals. Threshold enforcement can be added
after the baseline and missing requirement areas are understood.
