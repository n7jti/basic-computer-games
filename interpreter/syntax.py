"""Lexical and syntax helpers for the small Microsoft BASIC runtime.

The original BASIC listings are intentionally compact.  A colon can separate
several statements, commas can separate DATA or INPUT values, and punctuation
inside strings must not be mistaken for any of those separators.  Keeping
these rules together makes them easier to explain and prevents the runtime
from implementing subtly different versions of the same scan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


# These are documented here even though the current expression lexer leaves
# words as identifiers.  They are useful vocabulary for future parser work and
# make the supported dialect visible in one place.
KEYWORDS = {
    "AND", "OR", "NOT", "THEN", "ELSE", "TO", "STEP", "GOTO", "GOSUB",
    "RETURN", "IF", "FOR", "NEXT", "ON", "DATA", "READ", "RESTORE", "DIM",
    "DEF", "REM", "STOP", "END", "LET", "PRINT", "INPUT", "TAB", "SPC",
}


# One precedence table is shared by the debugger's AST renderer and the live
# expression evaluator.  Higher numbers bind more tightly.  Exponentiation
# is handled as right-associative by the parser.
PRECEDENCE = {
    "OR": 1, "AND": 2, "=": 3, "<>": 3, "><": 3,
    "<": 3, ">": 3, "<=": 3, "=<": 3, ">=": 3, "=>": 3,
    "+": 4, "-": 4, "*": 5, "/": 5, "^": 6,
}


@dataclass
class Token:
    """A small lexer token; BASIC has no need for a larger token hierarchy."""

    kind: str
    value: str


@dataclass
class AstNode:
    """A deliberately simple tree used by the debugger's AST display."""

    kind: str
    value: str = ""
    children: tuple["AstNode", ...] = ()

    def render(self, indent: str = "") -> str:
        label = self.kind + (":" + self.value if self.value else "")
        lines = [indent + label]
        for child in self.children:
            lines.append(child.render(indent + "  "))
        return "\n".join(lines)


def split_statements(text: str) -> list[str]:
    """Split a BASIC line at colons outside strings.

    A REM statement consumes the rest of its line, so colons in its comment
    text are never syntax.  This is why REM is recognized before scanning.
    """

    if re.match(r"\s*(?:REM\b|')", text, re.I):
        return [text.strip()]
    parts, start, quoted = [], 0, False
    for i, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            parts.append(text[start:i].strip())
            start = i + 1
    if quoted:
        raise SyntaxError("unterminated string in statement list")
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def split_csv(text: str) -> list[str]:
    """Split comma-separated BASIC text while respecting strings and calls."""

    parts, start, quoted, depth = [], 0, False, 0
    for i, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif not quoted and char == "(":
            depth += 1
        elif not quoted and char == ")":
            depth -= 1
            if depth < 0:
                raise SyntaxError("unexpected closing parenthesis")
        elif not quoted and char == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    if quoted:
        raise SyntaxError("unterminated string in comma-separated values")
    if depth:
        raise SyntaxError("unclosed parenthesis in comma-separated values")
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def lex(text: str) -> list[Token]:
    """Convert one expression into tokens without evaluating it."""

    tokens: list[Token] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if c == '"':
            j = i + 1
            while j < len(text) and text[j] != '"':
                j += 1
            if j == len(text):
                raise SyntaxError("unterminated string literal")
            tokens.append(Token("STRING", text[i + 1:j]))
            i = j + 1
            continue
        number = re.match(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?", text[i:])
        if number:
            tokens.append(Token("NUMBER", number.group(0)))
            i += len(number.group(0))
            continue
        ident = re.match(r"[A-Za-z][A-Za-z0-9]*\$?", text[i:])
        if ident:
            tokens.append(Token("IDENT", ident.group(0).upper()))
            i += len(ident.group(0))
            continue
        pair = text[i:i + 2]
        if pair in ("<>", "><", "<=", "=<", ">=", "=>"):
            tokens.append(Token("OP", pair))
            i += 2
            continue
        if c in "+-*/^=<>(),;":
            tokens.append(Token("OP", c))
            i += 1
            continue
        raise SyntaxError("unexpected character %r" % c)
    return tokens


def expression_ast(text: str) -> AstNode:
    """Build the same precedence-shaped tree used by the debugger."""

    tokens = lex(text)
    pos = 0

    def take(value: str | None = None) -> Token:
        nonlocal pos
        if pos >= len(tokens) or (value is not None and tokens[pos].value != value):
            raise SyntaxError("invalid expression AST")
        token = tokens[pos]
        pos += 1
        return token

    def parse(minimum: int = 0) -> AstNode:
        nonlocal pos
        token = take()
        if token.value in ("+", "-", "NOT"):
            left = AstNode("Unary", token.value, (parse(7),))
        elif token.kind in ("NUMBER", "STRING"):
            left = AstNode(token.kind.title(), token.value)
        elif token.value == "(":
            left = parse()
            take(")")
        elif token.kind == "IDENT":
            if pos < len(tokens) and tokens[pos].value == "(":
                take("(")
                args = []
                if pos < len(tokens) and tokens[pos].value != ")":
                    while True:
                        args.append(parse())
                        if pos >= len(tokens) or tokens[pos].value != ",":
                            break
                        take(",")
                take(")")
                left = AstNode("CallOrArray", token.value, tuple(args))
            else:
                left = AstNode("Variable", token.value)
        else:
            raise SyntaxError("invalid expression AST")
        while pos < len(tokens) and tokens[pos].value in PRECEDENCE:
            op = tokens[pos].value
            rank = PRECEDENCE[op]
            if rank < minimum:
                break
            take()
            right = parse(rank if op == "^" else rank + 1)
            left = AstNode("Binary", op, (left, right))
        return left

    tree = parse()
    if pos != len(tokens):
        raise SyntaxError("trailing expression in AST")
    return tree


def statement_ast(statement: str) -> AstNode:
    """Build a useful, intentionally compact AST for one debugger statement."""

    text = statement.strip()
    match = re.match(r"IF\s*(.*?)\s*THEN\s*(.*)$", text, re.I)
    if match:
        condition, action = match.groups()
        children = [expression_ast(condition)]
        try:
            children.append(expression_ast(action))
        except SyntaxError:
            children.append(AstNode("Statement", action.strip()))
        return AstNode("IF", children=tuple(children))
    if "=" in text and not text.upper().startswith(("IF ", "FOR ")):
        left, right = text.split("=", 1)
        try:
            right_node = expression_ast(right)
        except SyntaxError:
            right_node = AstNode("Expression", right.strip())
        return AstNode("Assignment", left.strip(), (right_node,))
    return AstNode("Statement", text)
