"""A standard-library Mastermind player for the repository's BASIC game.

The player handles both roles in Mastermind II:

* it guesses the computer's hidden combination using feedback-driven search;
* it chooses a secret and scores the BASIC computer's guesses.

The solver is deliberately deterministic and explainable.  It keeps the set
of all secrets consistent with the observed black/white feedback, then uses a
minimax partition rule to choose a guess that makes the worst remaining
candidate set as small as possible.  Large configurations use a cheaper
candidate-only fallback so the program remains usable without third-party
libraries.
"""

from __future__ import annotations

import argparse
import itertools
import os
import random
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import TextIO


DEFAULT_COLORS = 6
DEFAULT_POSITIONS = 4
DEFAULT_ROUNDS = 1
COLOR_LETTERS = "BWRGOYPT"
MAX_MINIMAX_CODES = 5000
GUESS_PROMPT_SUFFIX = "GUESS ? "
FEEDBACK_PROMPT_SUFFIX = "  BLACKS, WHITES ? "
HIT_RETURN_PROMPT = "HIT RETURN WHEN READY:? "


@dataclass(frozen=True)
class SolverState:
    """Immutable information available before selecting a human guess."""

    candidates: tuple[str, ...]
    attempted: tuple[str, ...] = ()
    feedback: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class MoveDecision:
    """A guess plus the measurable rationale behind selecting it."""

    guess: str
    strategy: str
    candidate_count: int
    worst_partition: int | None
    reason: str


@dataclass(frozen=True)
class MoveRecord:
    """One visible move in either the human or computer phase."""

    phase: str
    move: int
    guess: str
    black: int
    white: int
    candidates_before: int | None
    candidates_after: int | None
    strategy: str
    worst_partition: int | None
    reason: str


def all_codes(colors: int, positions: int) -> tuple[str, ...]:
    """Generate every code in deterministic lexicographic order."""
    if not 1 <= colors <= len(COLOR_LETTERS):
        raise ValueError("colors must be between 1 and %d" % len(COLOR_LETTERS))
    if positions <= 0:
        raise ValueError("positions must be positive")
    return tuple(
        "".join(code)
        for code in itertools.product(COLOR_LETTERS[:colors], repeat=positions)
    )


def choose_secret(universe: tuple[str, ...],
                  generator: random.Random | None = None) -> str:
    """Choose the computer's hidden code, optionally from a seeded generator."""
    if not universe:
        raise ValueError("the code universe must not be empty")
    return (generator or random).choice(universe)


def score_guess(secret: str, guess: str) -> tuple[int, int]:
    """Return exact Mastermind black and white counts, including duplicates."""
    if len(secret) != len(guess):
        raise ValueError("secret and guess must have equal length")
    black = sum(left == right for left, right in zip(secret, guess))
    secret_remaining = [
        value for index, value in enumerate(secret)
        if value != guess[index]
    ]
    guess_remaining = [
        value for index, value in enumerate(guess)
        if value != secret[index]
    ]
    white = sum(
        min(guess_remaining.count(color), secret_remaining.count(color))
        for color in set(guess_remaining)
    )
    return black, white


def filter_candidates(
    candidates: tuple[str, ...], guess: str, feedback: tuple[int, int]
) -> tuple[str, ...]:
    """Keep only secrets that would produce the observed feedback."""
    return tuple(
        secret for secret in candidates
        if score_guess(secret, guess) == feedback
    )


def choose_guess(
    state: SolverState,
    universe: tuple[str, ...],
    max_minimax_codes: int = MAX_MINIMAX_CODES,
) -> MoveDecision:
    """Choose a deterministic minimax guess and explain the choice.

    For each possible guess, secrets are partitioned by the feedback they
    would produce.  Minimizing the largest partition protects against the
    least informative possible answer.  Ties prefer a guess still consistent
    with the secret candidates, then lexical order.
    """
    if not state.candidates:
        raise ValueError("no candidates remain")
    untried = [code for code in universe if code not in state.attempted]
    if len(universe) > max_minimax_codes:
        guess = next(
            (code for code in state.candidates if code not in state.attempted),
            state.candidates[0],
        )
        return MoveDecision(
            guess, "candidate-only fallback", len(state.candidates), None,
            "search space exceeds minimax safety limit",
        )

    best = None
    for guess in untried or list(universe):
        partitions = {}
        for secret in state.candidates:
            result = score_guess(secret, guess)
            partitions[result] = partitions.get(result, 0) + 1
        worst = max(partitions.values())
        key = (
            worst,
            0 if guess in state.candidates else 1,
            guess,
        )
        if best is None or key < best[0]:
            best = (key, guess, worst)
    assert best is not None
    return MoveDecision(
        best[1], "minimax partition", len(state.candidates), best[2],
        "minimizes the largest possible feedback partition",
    )


def read_until(stream: TextIO, output: TextIO, transcript: str,
               markers: tuple[str, ...]) -> tuple[str, str | None]:
    """Forward child output immediately until one marker or EOF appears."""
    while True:
        char = stream.read(1)
        if char == "":
            return transcript, None
        output.write(char)
        output.flush()
        transcript += char
        for marker in markers:
            if transcript.endswith(marker):
                return transcript, marker


def parse_feedback(text: str) -> tuple[int, int]:
    """Parse the BASIC feedback sentence from a visible transcript segment."""
    matches = re.findall(
        r"YOU HAVE\s+(\d+)\s+BLACKS AND\s+(\d+)\s+WHITES\.", text
    )
    if not matches:
        raise ValueError("could not parse human feedback")
    return tuple(int(value) for value in matches[-1])


def parse_computer_guess(text: str) -> str:
    """Parse the compact code printed after ``MY GUESS IS:``."""
    matches = re.findall(r"MY GUESS IS:\s*([A-Z]+)", text)
    if not matches:
        raise ValueError("could not parse computer guess")
    return matches[-1]


def format_report(
    human_moves: list[MoveRecord], computer_moves: list[MoveRecord],
    secret: str, computer_score: int | None, human_score: int | None,
) -> str:
    """Format all moves and final scores as a learner-friendly report."""
    lines = ["", "MASTERMIND AI REPORT", "Secret used for computer phase: %s" % secret]
    headers = [
        "Phase", "Move", "Guess", "Black", "White", "Cand.before",
        "Cand.after", "Strategy", "Worst", "Rationale",
    ]
    rows = []
    for item in human_moves + computer_moves:
        rows.append([
            item.phase, str(item.move), item.guess, str(item.black),
            str(item.white), str(item.candidates_before or "--"),
            str(item.candidates_after or "--"), item.strategy,
            str(item.worst_partition or "--"), item.reason,
        ])
    if rows:
        widths = [
            max(len(headers[index]), *(len(row[index]) for row in rows))
            for index in range(len(headers))
        ]
        lines.append(" ".join(
            header.ljust(widths[index])
            for index, header in enumerate(headers)
        ))
        lines.append(" ".join("-" * width for width in widths))
        lines.extend(
            " ".join(value.ljust(widths[index])
                     for index, value in enumerate(row))
            for row in rows
        )
    lines.extend([
        "",
        "FINAL SCORE",
        "  COMPUTER: %s" % ("--" if computer_score is None else computer_score),
        "  HUMAN:    %s" % ("--" if human_score is None else human_score),
    ])
    return "\n".join(lines) + "\n"


def run_player(
    interpreter: str,
    game: str,
    colors: int = DEFAULT_COLORS,
    positions: int = DEFAULT_POSITIONS,
    rounds: int = DEFAULT_ROUNDS,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
    seed: int | None = None,
) -> int:
    """Play one supported round through the real BASIC subprocess."""
    if rounds != 1:
        raise ValueError(
            "the Mastermind AI currently supports exactly one round"
        )
    repository = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )))
    basic = os.path.join(repository, "interpreter", "basic.py")
    universe = all_codes(colors, positions)
    generator = random.Random(seed)
    command = [interpreter, basic]
    if seed is not None:
        command.extend(["--seed", str(seed)])
    command.append(game)
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, bufsize=1,
    )
    transcript = ""
    human_moves = []
    computer_moves = []
    human_state = SolverState(universe)
    secret = choose_secret(universe, generator)
    human_move_number = 0
    computer_move_number = 0
    segment_start = 0

    def forward_errors() -> None:
        for line in process.stderr:
            stderr.write(line)
            stderr.flush()

    threading.Thread(target=forward_errors, daemon=True).start()

    def send(value: str) -> None:
        process.stdin.write(value + "\n")
        process.stdin.flush()

    def record_human(segment: str, feedback: tuple[int, int],
                     decision: MoveDecision) -> None:
        nonlocal human_state
        after = filter_candidates(
            human_state.candidates, decision.guess, feedback
        )
        human_moves.append(MoveRecord(
            "HUMAN", human_move_number, decision.guess, feedback[0],
            feedback[1], len(human_state.candidates), len(after),
            decision.strategy, decision.worst_partition, decision.reason,
        ))
        human_state = SolverState(
            after, human_state.attempted + (decision.guess,),
            human_state.feedback + (feedback,),
        )

    try:
        for value in (colors, positions, rounds):
            transcript, _ = read_until(
                process.stdout, stdout, transcript,
                ("? ",),
            )
            send(str(value))

        transcript, marker = read_until(
            process.stdout, stdout, transcript,
            (GUESS_PROMPT_SUFFIX, HIT_RETURN_PROMPT),
        )
        while marker == GUESS_PROMPT_SUFFIX:
            segment_start = len(transcript)
            human_move_number += 1
            decision = choose_guess(human_state, universe)
            send(decision.guess)
            transcript, marker = read_until(
                process.stdout, stdout, transcript,
                (GUESS_PROMPT_SUFFIX, HIT_RETURN_PROMPT),
            )
            segment = transcript[segment_start:]
            if "YOU GUESSED IT IN" in segment:
                human_moves.append(MoveRecord(
                    "HUMAN", human_move_number, decision.guess,
                    positions, 0, len(human_state.candidates), 1,
                    decision.strategy, decision.worst_partition,
                    decision.reason,
                ))
                break
            record_human(segment, parse_feedback(segment), decision)

        segment_start = len(transcript)
        send("")
        human_state = SolverState(universe)
        transcript, marker = read_until(
            process.stdout, stdout, transcript, (FEEDBACK_PROMPT_SUFFIX,)
        )
        while marker == FEEDBACK_PROMPT_SUFFIX:
            segment = transcript[segment_start:]
            guess = parse_computer_guess(segment)
            feedback = score_guess(secret, guess)
            computer_move_number += 1
            computer_moves.append(MoveRecord(
                "COMPUTER", computer_move_number, guess, feedback[0],
                feedback[1], None, None, "known-secret scoring", None,
                "feedback calculated from the selected secret",
            ))
            send("%d,%d" % feedback)
            segment_start = len(transcript)
            transcript, marker = read_until(
                process.stdout, stdout, transcript,
                (FEEDBACK_PROMPT_SUFFIX, "GAME OVER", "I USED UP ALL MY MOVES!"),
            )

        computer_score_match = re.findall(
            r"COMPUTER\s+(-?\d+)", transcript
        )
        human_score_match = re.findall(r"HUMAN\s+(-?\d+)", transcript)
        report = format_report(
            human_moves, computer_moves, secret,
            int(computer_score_match[-1]) if computer_score_match else None,
            int(human_score_match[-1]) if human_score_match else None,
        )
        stdout.write(report)
        stdout.flush()
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Play Mastermind with an AI")
    parser.add_argument("--interpreter", default=sys.executable)
    parser.add_argument(
        "--game",
        default=os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "source", "mastermind.bas"
        ),
    )
    parser.add_argument("--colors", type=int, default=DEFAULT_COLORS)
    parser.add_argument("--positions", type=int, default=DEFAULT_POSITIONS)
    parser.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="optional random seed for a reproducible complete run",
    )
    args = parser.parse_args(argv)
    try:
        return run_player(
            args.interpreter, args.game, args.colors, args.positions,
            args.rounds, sys.stdout, sys.stderr, seed=args.seed,
        )
    except (OSError, ValueError, RuntimeError) as error:
        sys.stderr.write("Mastermind AI error: %s\n" % error)
        sys.stderr.flush()
        return 1


if __name__ == "__main__":
    sys.exit(main())
