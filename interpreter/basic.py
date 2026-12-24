"""A small, standard-library-only Microsoft BASIC interpreter.

It is intentionally pragmatic: the parser accepts the compact syntax used by
classic BASIC listings while keeping the runtime independent of any one game.
"""

from __future__ import annotations

import argparse
import math
import random
import re
import sys
from typing import Callable, TextIO

try:
    from .syntax import (
        AstNode, PRECEDENCE, Token, expression_ast, lex, split_csv,
        split_statements, statement_ast,
    )
except ImportError:  # Supports direct execution: python interpreter/basic.py
    from syntax import (  # type: ignore
        AstNode, PRECEDENCE, Token, expression_ast, lex, split_csv,
        split_statements, statement_ast,
    )


def write_stream(stream: TextIO, text: str) -> None:
    """Write exactly what BASIC produced and flush interactive output."""
    stream.write(text)
    stream.flush()


def read_stream(stream: TextIO, prompt: str, output: TextIO) -> str:
    """Display a prompt on the selected output and read one input line.

    Python's built-in ``input`` always writes to the process-global stdout.
    That is unsuitable for redirected or embedded sessions, so the
    interpreter owns both sides of the operation explicitly.
    """
    write_stream(output, prompt)
    line = stream.readline()
    if line == "":
        raise EOFError
    return line.rstrip("\r\n")


class ExpressionParser:
    """Evaluate one tokenized BASIC expression.

    This is a small Pratt-style parser.  The ``minimum`` argument is the
    binding power of the expression being parsed; recursively asking for a
    higher minimum makes ordinary operators left-associative while the
    special case for ``^`` preserves BASIC's right-associative exponentiation.
    """

    def __init__(self, runtime: "BasicRuntime", tokens: list[Token]):
        self.runtime, self.tokens, self.pos = runtime, tokens, 0

    def peek(self, value: str | None = None) -> Token | None:
        if self.pos >= len(self.tokens):
            return None
        token = self.tokens[self.pos]
        return token if value is None or token.value == value else None

    def take(self, value: str | None = None) -> Token:
        token = self.peek(value)
        if token is None:
            expected = value or "token"
            raise SyntaxError("expected %s" % expected)
        self.pos += 1
        return token

    def parse(self, minimum: int = 0):
        left = self.prefix()
        while self.peek() and self.peek().value in PRECEDENCE:
            op = self.peek().value
            rank = PRECEDENCE[op]
            if rank < minimum:
                break
            self.take()
            right = self.parse(rank if op == "^" else rank + 1)
            left = self.apply(op, left, right)
        return left

    def prefix(self):
        token = self.take()
        if token.value in ("+", "-"):
            value = self.parse(7)
            return value if token.value == "+" else -self.runtime.number(value)
        if token.value == "NOT":
            return ~int(self.runtime.number(self.parse(7)))
        if token.kind == "NUMBER":
            return float(token.value)
        if token.kind == "STRING":
            return token.value
        if token.value == "(":
            value = self.parse()
            self.take(")")
            return value
        if token.kind == "IDENT":
            if self.peek("("):
                self.take("(")
                args = []
                if not self.peek(")"):
                    while True:
                        args.append(self.parse())
                        if not self.peek(","):
                            break
                        self.take(",")
                self.take(")")
                key = self.runtime.canon(token.value)
                if key in self.runtime.array_dims:
                    return self.runtime.get_array(token.value, args)
                return self.runtime.call(token.value, args)
            return self.runtime.get(token.value)
        raise SyntaxError("unexpected token %s" % token.value)

    def apply(self, op: str, left, right):
        if op == "+":
            return left + right
        if op == "-":
            return self.runtime.number(left) - self.runtime.number(right)
        if op == "*":
            return self.runtime.number(left) * self.runtime.number(right)
        if op == "/":
            return self.runtime.number(left) / self.runtime.number(right)
        if op == "^":
            return self.runtime.number(left) ** self.runtime.number(right)
        if op in ("AND", "OR"):
            a, b = int(self.runtime.number(left)), int(self.runtime.number(right))
            return (a & b) if op == "AND" else (a | b)
        a, b = left, right
        result = {"=": a == b, "<>": a != b, "><": a != b,
                  "<": a < b, ">": a > b, "<=": a <= b, "=<": a <= b,
                  ">=": a >= b, "=>": a >= b}[op]
        return -1 if result else 0


class BasicRuntime:
    def __init__(self, output: Callable[[str], None] | None = None,
                 input_func: Callable[[str], str] | None = None,
                 stdin: TextIO | None = None, stdout: TextIO | None = None):
        stdout = stdout or sys.stdout
        stdin = stdin or sys.stdin
        self.output = output or (lambda text: write_stream(stdout, text))
        self.input = input_func or (lambda prompt: read_stream(stdin, prompt, stdout))
        self.rng = random.Random()
        self.program: dict[int, list[str]] = {}
        self.lines: list[int] = []
        self.data: list[object] = []
        self.breakpoints: set[int] = set()
        self._reset_execution_state()

    def _reset_execution_state(self):
        self.vars: dict[str, object] = {}
        self.arrays: dict[str, dict[tuple[int, ...], object]] = {}
        self.array_dims: dict[str, tuple[int, ...]] = {}
        self.data_pos = 0
        self.functions: dict[str, tuple[str, str]] = {}
        self.last_random = 0.5
        self.print_column = 0
        self.pending_print_column: int | None = None
        self.pc = 0
        self.return_stack: list[tuple[int, int]] = []
        self.for_stack: list[dict[str, object]] = []
        self.stopped = False
        self.skip_line = False
        self.resume_index: int | None = None
        self.returning = False
        self.current_index = 0
        self.paused = False
        self.pause_reason = ""

    @staticmethod
    def canon(name: str) -> str:
        return name.upper()[:2]

    @staticmethod
    def number(value) -> float:
        if isinstance(value, str):
            return float(value.strip() or 0)
        return float(value)

    def get(self, name: str):
        key = self.canon(name)
        if key not in self.vars:
            self.vars[key] = "" if name.endswith("$") else 0.0
        return self.vars[key]

    def set(self, name: str, value):
        key = self.canon(name)
        if name.endswith("$"):
            self.vars[key] = str(value)
        else:
            self.vars[key] = self.number(value)

    def array_indexes(self, name: str, indexes: list) -> tuple[int, ...]:
        key = self.canon(name)
        if key not in self.array_dims:
            raise NameError("array not DIM'd: %s" % name)
        if len(indexes) != len(self.array_dims[key]):
            raise IndexError("wrong number of array indexes")
        coords = []
        for index in indexes:
            numeric_index = self.number(index)
            if not math.isfinite(numeric_index) or not numeric_index.is_integer():
                raise IndexError("array index must be an integer")
            coords.append(int(numeric_index))
        if any(index < 0 or index >= size
               for index, size in zip(coords, self.array_dims[key])):
            raise IndexError("array index out of range")
        return tuple(coords)

    def get_array(self, name: str, indexes: list):
        coords = self.array_indexes(name, indexes)
        return self.arrays[self.canon(name)].get(coords, "" if name.endswith("$") else 0.0)

    def array_target(self, name: str):
        array = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*\$?)\s*\((.*)\)", name.strip())
        if not array:
            return None
        variable, indexes = array.groups()
        coords = self.array_indexes(variable, [self.eval(item) for item in split_csv(indexes)])
        return self.canon(variable), coords

    def eval(self, text: str):
        parser = ExpressionParser(self, lex(text))
        value = parser.parse()
        if parser.pos != len(parser.tokens):
            raise SyntaxError("trailing expression: %s" % text)
        return value

    def call(self, name: str, args: list):
        name = name.upper()
        if name in self.functions:
            variable, formula = self.functions[name]
            old = self.get(variable)
            self.set(variable, args[0])
            try:
                return self.eval(formula)
            finally:
                self.set(variable, old)
        one = lambda f: f(self.number(args[0]))
        if name == "ABS": return one(abs)
        if name == "ATN": return one(math.atan)
        if name == "COS": return one(math.cos)
        if name == "EXP": return one(math.exp)
        if name == "INT": return math.floor(self.number(args[0]))
        if name == "LOG": return one(math.log)
        if name == "SGN": return -1 if self.number(args[0]) < 0 else (1 if self.number(args[0]) > 0 else 0)
        if name == "SIN": return one(math.sin)
        if name == "SQR": return one(math.sqrt)
        if name == "TAN": return one(math.tan)
        if name == "ASC": return ord(str(args[0])[0])
        if name == "CHR$": return chr(int(self.number(args[0])))
        if name == "LEN": return len(str(args[0]))
        if name == "LEFT$": return str(args[0])[:int(self.number(args[1]))]
        if name == "RIGHT$": return str(args[0])[-int(self.number(args[1])):]
        if name == "MID$": return str(args[0])[int(self.number(args[1])) - 1:int(self.number(args[1])) - 1 + (int(self.number(args[2])) if len(args) > 2 else 32767)]
        if name == "STR$": return str(self.number(args[0])).replace(".0", "")
        if name == "VAL": return self.number(args[0])
        if name == "RND":
            value = self.number(args[0])
            if value < 0:
                self.rng.seed(value)
            elif value == 0:
                return self.last_random
            self.last_random = self.rng.random()
            return self.last_random
        if name == "TAB":
            column = (self.print_column if self.pending_print_column is None
                      else self.pending_print_column)
            return " " * max(0, int(self.number(args[0])) - column)
        if name == "SPC":
            return " " * max(0, int(self.number(args[0])))
        return self.get_array(name, args)

    def load(self, text: str):
        """Load numbered source for a fresh execution, preserving configuration.

        DATA is collected while loading because READ follows DATA statements
        in source order, not execution order.  The DATA cursor itself is reset
        here; a later RESTORE changes only that cursor.
        """
        self._reset_execution_state()
        self.program.clear()
        self.data.clear()
        for raw in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
            line = raw.strip()
            if not line:
                continue
            match = re.match(r"(\d+)\s*(.*)", line)
            if not match:
                raise SyntaxError("missing line number: %s" % raw)
            number, body = int(match.group(1)), match.group(2)
            if body.startswith("'"):
                body = "REM " + body[1:]
            self.program[number] = split_statements(body)
        self.lines = sorted(self.program)
        for number in self.lines:
            for statement in self.program[number]:
                if statement.upper().startswith("DATA"):
                    self.data.extend(self.parse_data(statement[4:]))

    def parse_data(self, text: str) -> list[object]:
        values = []
        for item in split_csv(text):
            item = item.strip()
            if item.startswith('"') and item.endswith('"'):
                values.append(item[1:-1])
            elif re.fullmatch(r"[A-Za-z][A-Za-z0-9]*\$?", item):
                # Classic BASIC DATA commonly leaves string literals
                # unquoted, as in DATA BLACK,WHITE,RED.
                values.append(item)
            else:
                values.append(self.eval(item))
        return values

    def jump(self, line: int):
        if line not in self.program:
            raise RuntimeError("undefined line %d" % line)
        self.pc = self.lines.index(line)

    def run(self, reset: bool = True, max_steps: int | None = None,
            ignore_breakpoint: bool = False):
        """Run until STOP/END, a breakpoint, or a debugger step boundary.

        ``pc`` identifies a BASIC line, while ``current_index`` identifies a
        colon-separated statement within that line.  A jump to another line
        must reset the statement index; FOR/NEXT and RETURN instead use
        ``resume_index`` to resume at a deliberate position.
        """
        if reset:
            self.pc = 0
            self.stopped = False
            self.skip_line = False
            self.resume_index = None
            self.returning = False
            self.current_index = 0
        self.paused = False
        self.pause_reason = ""
        steps = 0
        while self.pc < len(self.lines) and not self.stopped:
            line = self.lines[self.pc]
            if (not ignore_breakpoint and self.current_index == 0
                    and line in self.breakpoints):
                self.paused = True
                self.pause_reason = "breakpoint at %d" % line
                return
            ignore_breakpoint = False
            statements = self.program[line]
            index = self.resume_index if self.resume_index is not None else self.current_index
            self.resume_index = None
            jumped = False
            while index < len(statements) and not self.stopped:
                self.current_index = index
                old_pc = self.pc
                try:
                    self.execute(statements[index], line, index)
                except Exception as error:
                    raise RuntimeError(
                        "line %d: %s: %s" % (line, statements[index], error)
                    ) from error
                if self.returning:
                    self.returning = False
                    jumped = True
                    break
                if self.resume_index is not None:
                    if self.pc != old_pc:
                        jumped = True
                        break
                    index = self.resume_index
                    self.resume_index = None
                    continue
                if self.pc != old_pc:
                    self.current_index = 0
                    jumped = True
                    break
                if self.skip_line:
                    self.skip_line = False
                    break
                index += 1
                steps += 1
                if max_steps is not None and steps >= max_steps:
                    if index < len(statements):
                        self.current_index = index
                    else:
                        self.pc += 1
                        self.current_index = 0
                    self.paused = True
                    self.pause_reason = "single-step"
                    return
            if not jumped:
                self.pc += 1
                self.current_index = 0
        self.paused = False

    def continue_run(self):
        self.run(reset=False, ignore_breakpoint=True)

    def step(self):
        self.run(reset=False, max_steps=1, ignore_breakpoint=True)

    def location(self) -> tuple[int | None, int]:
        if self.pc >= len(self.lines):
            return None, self.current_index
        return self.lines[self.pc], self.current_index

    def debug_where(self) -> str:
        line, index = self.location()
        if line is None:
            return "program stopped"
        statement = self.program[line][index] if index < len(self.program[line]) else ""
        return ("line %d statement %d: %s\nGOSUB stack: %s\nFOR stack: %s"
                % (line, index, statement, self.return_stack, self.for_stack))

    def debug_vars(self) -> str:
        return "\n".join("%s = %r" % item for item in sorted(self.vars.items())) or "(no scalar variables)"

    def debug_arrays(self) -> str:
        if not self.arrays:
            return "(no arrays)"
        return "\n".join("%s%s = %s" % (name, self.array_dims.get(name, ()), self.arrays[name])
                         for name in sorted(self.arrays))

    def debug_data(self) -> str:
        values = ", ".join(repr(value) for value in self.data)
        return "READ pointer: %d\nDATA: %s" % (self.data_pos, values)

    def debug_set(self, target: str, expression: str) -> str:
        target = target.strip()
        expression = expression.strip()
        if not target or not expression:
            raise SyntaxError("SET requires a target and expression")
        value = self.eval(expression)

        data_match = re.fullmatch(r"DATA\s*\(\s*(\d+)\s*\)", target, re.I)
        if data_match:
            position = int(data_match.group(1))
            if not 1 <= position <= len(self.data):
                raise IndexError("DATA index out of range: %d" % position)
            self.data[position - 1] = value
            return "DATA(%d) = %r" % (position, value)

        array_match = re.fullmatch(
            r"([A-Za-z][A-Za-z0-9]*\$?)\s*\((.*)\)", target)
        if array_match:
            name, index_text = array_match.groups()
            key = self.canon(name)
            coords = self.array_indexes(name, [self.eval(part) for part in split_csv(index_text)])
            self.arrays[key][coords] = str(value) if name.endswith("$") else self.number(value)
            return "%s%s = %r" % (name, coords, self.arrays[key][coords])

        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*\$?", target):
            raise SyntaxError("invalid SET target: %s" % target)
        self.set(target, value)
        return "%s = %r" % (target, self.get(target))

    def debug_ast(self) -> str:
        line, index = self.location()
        if line is None:
            return "(program stopped)"
        statement = self.program[line][index]
        return "line %d statement %d\n%s" % (line, index, statement_ast(statement).render())

    def debug_list(self, line: int | None = None) -> str:
        if not self.lines:
            return "(no program loaded)"
        if line is None:
            line = self.location()[0] or self.lines[0]
        position = self.lines.index(line) if line in self.lines else 0
        selected = self.lines[max(0, position - 2):position + 3]
        return "\n".join("%s%d %s" % ("> " if value == line else "  ",
                                      value, ":".join(self.program[value]))
                        for value in selected)

    def execute(self, statement: str, line: int, index: int):
        """Execute one statement and update the explicit machine state.

        Statements may change the next program location, push or pop a control
        stack, or request that the rest of the current line be skipped.  The
        outer run loop observes those state changes after this method returns.
        """
        text = statement.strip()
        upper = text.upper()
        if not text or upper.startswith("REM") or text.startswith("'"):
            return
        if upper.startswith("IF"):
            match = re.match(r"IF\s*(.*?)\s*THEN\s*(.*)$", text, re.I)
            if not match:
                raise SyntaxError(text)
            condition, action = match.groups()
            if self.number(self.eval(condition)) != 0:
                if re.fullmatch(r"\d+", action.strip()):
                    self.jump(int(action.strip()))
                else:
                    self.execute(action, line, index)
            else:
                # Classic line-number branches continue with the next
                # statement; an inline statement branch consumes the rest.
                self.skip_line = not re.fullmatch(r"\d+", action.strip())
            return
        match = re.match(r"ON\s+(.+?)\s+(GOTO|GOSUB)\s+(.+)$", text, re.I)
        if match:
            choice = int(self.number(self.eval(match.group(1)))) - 1
            targets = [int(self.number(self.eval(x))) for x in split_csv(match.group(3))]
            if 0 <= choice < len(targets):
                if match.group(2).upper() == "GOSUB":
                    self.return_stack.append((self.pc, index + 1))
                self.jump(targets[choice])
            return
        match = re.match(r"FOR\s*([A-Za-z][A-Za-z0-9]*\$?)\s*=\s*(.*?)\s*TO\s*(.*?)(?:\s*STEP\s*(.*))?$", text, re.I)
        if match:
            name, start, stop, step = match.groups()
            self.set(name, self.eval(start))
            self.for_stack.append({"name": self.canon(name), "stop": self.eval(stop),
                                   "step": self.eval(step) if step else 1.0,
                                   "pc": self.pc, "index": index})
            return
        if upper.startswith("NEXT"):
            name = text[4:].strip()
            loop = None
            loop_index = len(self.for_stack) - 1
            if name:
                wanted = self.canon(name)
                for candidate_index in range(len(self.for_stack) - 1, -1, -1):
                    if self.for_stack[candidate_index]["name"] == wanted:
                        loop_index = candidate_index
                        loop = self.for_stack[candidate_index]
                        break
                if loop is not None:
                    # NEXT X may legally leave an inner FOR Y loop when the
                    # body branches directly to the outer NEXT.
                    del self.for_stack[loop_index + 1:]
            elif self.for_stack:
                loop = self.for_stack[-1]
            if loop:
                value = self.number(self.get(loop["name"])) + self.number(loop["step"])
                self.set(loop["name"], value)
                keep = value <= loop["stop"] if loop["step"] >= 0 else value >= loop["stop"]
                if keep:
                    self.pc = loop["pc"]
                    self.resume_index = int(loop["index"]) + 1
                else:
                    self.for_stack.pop()
            return
        if upper.startswith("GOTO"):
            self.jump(int(self.number(self.eval(text[4:].strip()))))
            return
        if upper.startswith("GOSUB"):
            self.return_stack.append((self.pc, index + 1))
            self.jump(int(self.number(self.eval(text[5:].strip()))))
            return
        if upper == "RETURN":
            self.pc, self.resume_index = self.return_stack.pop()
            self.returning = True
            return
        if upper in ("END", "STOP"):
            self.stopped = True
            return
        if upper.startswith("DIM"):
            for item in split_csv(text[3:].strip()):
                name, dimensions = item.split("(", 1)
                dims = tuple(int(self.number(self.eval(x))) + 1 for x in dimensions.rstrip(")").split(","))
                self.array_dims[self.canon(name)] = dims
                self.arrays[self.canon(name)] = {}
            return
        if upper.startswith("READ"):
            for name in split_csv(text[4:].strip()):
                self.assign_input_value(name, self.data[self.data_pos])
                self.data_pos += 1
            return
        if upper.startswith("RESTORE"):
            self.data_pos = 0
            return
        if upper.startswith("DATA"):
            return
        if upper.startswith("DEF"):
            match = re.match(r"DEF\s+FN([A-Z][A-Z0-9]*)\s*\(\s*([A-Z][A-Z0-9]*)\s*\)\s*=\s*(.*)", text, re.I)
            if not match:
                raise SyntaxError(text)
            self.functions["FN" + match.group(1).upper()] = (match.group(2), match.group(3))
            return
        if upper.startswith("PRINT") or upper.startswith("?"):
            self.print_statement(text[5:] if upper.startswith("PRINT") else text[1:])
            return
        if upper.startswith("INPUT"):
            self.input_statement(text[5:].strip())
            return
        if upper.startswith("LET"):
            text = text[3:].strip()
        if "=" in text:
            left, right = text.split("=", 1)
            left = left.strip()
            value = self.eval(right)
            self.assign_input_value(left, value)
            return
        raise SyntaxError("cannot execute: %s" % statement)

    def print_statement(self, text: str):
        """Implement PRINT while preserving terminal spacing and line state.

        The output callback receives the exact text BASIC would emit.  In
        particular, a final semicolon suppresses the newline; callers must not
        replace the callback with Python's ``print`` unless they intentionally
        want to lose that distinction.
        """
        if text.upper().startswith("USING"):
            text = text[5:].lstrip()
        pieces, start, quoted, depth = [], 0, False, 0
        for i, char in enumerate(text):
            if char == '"':
                quoted = not quoted
            elif not quoted and char == "(":
                depth += 1
            elif not quoted and char == ")":
                depth -= 1
            elif not quoted and depth == 0 and char in ";,":
                pieces.extend((text[start:i], char))
                start = i + 1
            elif not quoted and depth == 0 and char.isspace():
                end = i
                while end < len(text) and text[end].isspace():
                    end += 1
                if end == len(text):
                    continue
                left = text[i - 1] if i else ""
                right = text[end]
                right_word = re.match(r"[A-Za-z]+", text[end:])
                right_word = right_word.group(0).upper() if right_word else ""
                left_word = re.search(r"[A-Za-z]+$", text[start:i])
                left_word = left_word.group(0).upper() if left_word else ""
                operators = ("AND", "OR", "NOT", "XOR", "EQV", "IMP", "MOD")
                if (i > start and left not in "+-*/=<>"
                        and right not in "+-*/=<>;,("):
                    if right_word not in operators and left_word not in operators:
                        pieces.extend((text[start:i], ";"))
                        start = end
        pieces.append(text[start:])
        output, newline, column = "", True, self.print_column
        try:
            for piece in pieces:
                part = ""
                if piece == ";":
                    newline = False
                elif piece == ",":
                    part = " " * (14 - column % 14)
                    newline = False
                elif piece.strip():
                    self.pending_print_column = column
                    try:
                        value = self.eval(piece.strip())
                    except Exception as error:
                        raise SyntaxError("PRINT expression %r" % piece.strip()) from error
                    part = self.format_print_value(value)
                    newline = True
                output += part
                column = self.column_after(column, part)
        finally:
            self.pending_print_column = None
        output += "" if not newline else "\n"
        self.output(output)
        self.print_column = self.column_after(column, "" if not newline else "\n")

    @staticmethod
    def column_after(column: int, text: str) -> int:
        lines = re.split(r"[\r\n]", text)
        return len(lines[-1]) if len(lines) > 1 else column + len(text)

    @staticmethod
    def format_print_value(value) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = int(value) if isinstance(value, float) and value.is_integer() else value
            return (" " if number >= 0 else "") + str(number) + " "
        return str(value)

    def input_statement(self, text: str):
        """Read one or more values using Microsoft BASIC retry semantics.

        Conversion and assignment are deliberately separate.  A malformed
        response must not leave the first variables changed before BASIC asks
        the user to retry the complete input line.
        """
        prompt_text = ""
        text = text.strip()
        if text.startswith('"'):
            end = text.find('"', 1)
            if end < 0:
                raise SyntaxError("unterminated INPUT prompt")
            prompt_text = text[1:end]
            text = text[end + 1:].lstrip(" ;,")
        else:
            text = text.lstrip(";")
        names = split_csv(text)
        if not names or any(not name for name in names):
            raise SyntaxError("missing INPUT variable")
        prompt = prompt_text + "? "
        continuation_prompt = prompt_text + "?? "
        while True:
            raw_values = []
            current_prompt = prompt
            try:
                while len(raw_values) < len(names):
                    response = self.input(current_prompt)
                    self.print_column = 0
                    if response.strip():
                        values = split_csv(response)
                    elif names[len(raw_values)].strip().split("(", 1)[0].rstrip().endswith("$"):
                        values = [""]
                    else:
                        values = []
                    raw_values.extend(values)
                    if len(raw_values) < len(names):
                        current_prompt = continuation_prompt
                if len(raw_values) > len(names):
                    raise ValueError("too many values")
                converted = [
                    self.parse_input_value(name, value)
                    for name, value in zip(names, raw_values)
                ]
            except (ValueError, TypeError):
                self.output("?Redo from start")
                self.print_column = self.column_after(self.print_column, "?Redo from start")
                continue
            targets = [self.array_target(name) for name in names]
            for name, target, value in zip(names, targets, converted):
                if target is None:
                    self.set(name.strip(), value)
                else:
                    key, coords = target
                    self.arrays[key][coords] = value
            return

    def parse_input_value(self, name: str, value: str):
        value = value.strip()
        if name.strip().split("(", 1)[0].rstrip().endswith("$"):
            if len(value) >= 2 and value[0] == value[-1] == '"':
                return value[1:-1]
            return value
        return self.number(value)

    def assign_input_value(self, name: str, value):
        target = self.array_target(name)
        if target is None:
            self.set(name.strip(), value)
            return
        key, coords = target
        self.arrays[key][coords] = value


def diagnostics() -> None:
    out: list[str] = []
    runtime = BasicRuntime(out.append, lambda _: "1")
    assert runtime.eval("1+2*3") == 7
    runtime.set("SCORE", 42)
    assert runtime.get("SC") == 42
    runtime.load("10 ON 2 GOTO 20,30\n20 END\n30 A=7:END")
    runtime.run()
    assert runtime.get("A") == 7
    runtime.set("Q$", "ABCDE")
    runtime.set("J", 2)
    assert runtime.call("MID$", ["ABCDE", 2, 2]) == "BC"
    assert runtime.eval("MID$(Q$,J,3)") == "BCD"
    runtime.load("10 DEF FNA(X)=X^2+1\n20 A=FNA(3):END")
    runtime.run()
    assert runtime.get("A") == 10
    assert runtime.call("LEFT$", ["ABCDE", 2]) == "AB"
    print("basic.py diagnostics: OK")


def repl(stdin: TextIO | None = None, stdout: TextIO | None = None,
         stderr: TextIO | None = None) -> None:
    """Run the line-oriented BASIC environment on explicit console streams."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    command_input = lambda prompt: read_stream(stdin, prompt, stdout)
    emit = lambda text: write_stream(stdout, text)
    runtime = BasicRuntime(stdin=stdin, stdout=stdout)
    source = ""
    while True:
        try:
            line = command_input("READY. ")
        except EOFError:
            return
        command = line.strip().upper()
        if command == "EXIT":
            return
        if command == "NEW":
            source = ""
            continue
        if command == "LIST":
            emit(source)
            continue
        if command.startswith("LOAD "):
            try:
                with open(line[5:].strip(), encoding="utf-8") as handle:
                    source = handle.read()
            except OSError as error:
                write_stream(stderr, "LOAD error: %s\n" % error)
            continue
        if command == "RUN":
            try:
                runtime.load(source)
                runtime.run()
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command == "CONTINUE":
            try:
                runtime.continue_run()
                emit((runtime.pause_reason or "program stopped") + "\n")
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command == "STEP":
            try:
                runtime.step()
                emit((runtime.pause_reason or "program stopped") + "\n")
                emit(runtime.debug_where() + "\n")
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command.startswith("BREAK"):
            argument = line[5:].strip()
            if not argument:
                emit("Breakpoints: %s\n" % sorted(runtime.breakpoints))
            elif argument.upper() == "CLEAR":
                runtime.breakpoints.clear()
                emit("Breakpoints cleared\n")
            else:
                try:
                    runtime.breakpoints.add(int(argument))
                    emit("Breakpoint set at %s\n" % argument)
                except ValueError as error:
                    write_stream(stderr, "BREAK error: %s\n" % error)
            continue
        if command == "WHERE":
            emit(runtime.debug_where() + "\n")
            continue
        if command == "VARS":
            emit(runtime.debug_vars() + "\n")
            continue
        if command == "ARRAYS":
            emit(runtime.debug_arrays() + "\n")
            continue
        if command == "DATA":
            emit(runtime.debug_data() + "\n")
            continue
        if command == "AST":
            emit(runtime.debug_ast() + "\n")
            continue
        if command.startswith("LIST"):
            argument = line[4:].strip()
            try:
                emit(runtime.debug_list(int(argument) if argument else None) + "\n")
            except ValueError as error:
                write_stream(stderr, "LIST error: %s\n" % error)
            continue
        if re.match(r"^\d+", line):
            source += line + "\n"
        else:
            try:
                runtime.execute(line, 0, 0)
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)


DEBUG_HELP = """Commands:
  STEP             execute one statement
  CONTINUE         resume until a breakpoint or stop
  BREAK [line]     set/list a line breakpoint
  BREAK CLEAR      clear all breakpoints
  WHERE            show current location and stacks
  VARS             show scalar variables
  ARRAYS           show arrays
  DATA             show DATA values and READ pointer
  SET target = expr set a scalar, array element, or DATA(n) value
  AST              show the current statement AST
  LIST [line]      show nearby source
  RESTART          reload and pause before the first statement
  HELP             show this help
  QUIT             leave the debugger
"""


def debug_cli(path: str, input_func: Callable[[str], str] | None = None,
              output: Callable[[str], None] | None = None,
              stdin: TextIO | None = None, stdout: TextIO | None = None,
              stderr: TextIO | None = None) -> None:
    """Run the debugger using explicit streams or injectable callbacks."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    emit = output or (lambda text: write_stream(stdout, text + "\n"))
    input_func = input_func or (lambda prompt: read_stream(stdin, prompt, stdout))
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    runtime_output = output or (lambda text: write_stream(stdout, text))
    runtime = BasicRuntime(output=runtime_output, input_func=input_func)

    def restart() -> None:
        runtime.load(source)
        runtime.paused = True
        runtime.pause_reason = "loaded; paused before first statement"

    restart()
    emit("Loaded %s" % path)
    emit(runtime.pause_reason)
    while True:
        try:
            line = input_func("DEBUG> ")
        except EOFError:
            emit("debugger exited")
            return
        command = line.strip().upper()
        if command in ("QUIT", "EXIT"):
            return
        if command == "HELP":
            emit(DEBUG_HELP.rstrip())
        elif command == "STEP":
            runtime.step()
            emit(runtime.pause_reason or "program stopped")
            emit(runtime.debug_where())
        elif command == "CONTINUE":
            runtime.continue_run()
            emit(runtime.pause_reason or "program stopped")
            emit(runtime.debug_where())
        elif command.startswith("BREAK"):
            argument = line[5:].strip()
            if not argument:
                emit("Breakpoints: %s" % sorted(runtime.breakpoints))
            elif argument.upper() == "CLEAR":
                runtime.breakpoints.clear()
                emit("Breakpoints cleared")
            else:
                try:
                    runtime.breakpoints.add(int(argument))
                    emit("Breakpoint set at %s" % argument)
                except ValueError as error:
                    write_stream(stderr, "BREAK error: %s\n" % error)
        elif command == "WHERE":
            emit(runtime.debug_where())
        elif command == "VARS":
            emit(runtime.debug_vars())
        elif command == "ARRAYS":
            emit(runtime.debug_arrays())
        elif command == "DATA":
            emit(runtime.debug_data())
        elif command.startswith("SET"):
            assignment = line[3:].strip()
            if "=" not in assignment:
                write_stream(stderr, "SET error: expected target = expression\n")
            else:
                target, expression = assignment.split("=", 1)
                try:
                    emit(runtime.debug_set(target, expression))
                except (IndexError, NameError, SyntaxError, ValueError) as error:
                    write_stream(stderr, "SET error: %s\n" % error)
        elif command == "AST":
            emit(runtime.debug_ast())
        elif command.startswith("LIST"):
            argument = line[4:].strip()
            try:
                emit(runtime.debug_list(int(argument) if argument else None))
            except ValueError as error:
                write_stream(stderr, "LIST error: %s\n" % error)
        elif command == "RESTART":
            restart()
            emit(runtime.pause_reason)
        else:
            emit("Unknown debugger command. Type HELP.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run classic Microsoft BASIC")
    parser.add_argument("file", nargs="?")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--debug", metavar="FILE")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args(argv)
    if args.test:
        diagnostics()
        return 0
    if args.debug:
        try:
            debug_cli(args.debug)
            return 0
        except Exception as error:
            write_stream(sys.stderr, "Error: %s\n" % error)
            return 1
    if not args.file:
        repl()
        return 0
    try:
        with open(args.file, encoding="utf-8") as handle:
            runtime = BasicRuntime()
            if args.seed is not None:
                runtime.rng.seed(args.seed)
            runtime.load(handle.read())
            runtime.run()
        return 0
    except Exception as error:
        write_stream(sys.stderr, "Error: %s\n" % error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
