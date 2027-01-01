"""A visible, standard-library-only AI player for the Acey Ducey BASIC game.

The player deliberately runs the real BASIC interpreter in a subprocess.  That
keeps the game, the AI, and the console boundary separate:

* the BASIC program remains unchanged and produces the visible transcript;
* this module supplies only the answers a human would type;
* stdout and stderr can still be piped, redirected, or watched by a caller.

The betting policy is intentionally transparent.  Acey Ducey deals the third
card uniformly from 2 through 14 and pays even money.  Therefore the exact
probability of winning is known from the two face-up cards, making a small
Kelly-style decision rule more useful and more teachable than trained model
weights.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import TextIO


CARD_NAMES = {"JACK": 11, "QUEEN": 12, "KING": 13, "ACE": 14}
CARD_LABELS = {value: name for name, value in CARD_NAMES.items()}
BETTING_PROMPT = "WHAT IS YOUR BET? "
REPLAY_PROMPT = "TRY AGAIN (YES OR NO)? "
REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__))
)))


@dataclass(frozen=True)
class GameState:
    """The complete information needed by the betting policy.

    Keeping this as a small immutable value makes ``choose_bet`` a pure
    function.  It can be unit-tested without starting a BASIC interpreter and
    can later be replaced by another policy without changing the console
    bridge.
    """

    bankroll: int
    low_card: int
    high_card: int
    target: int = 1000


@dataclass(frozen=True)
class RoundSummary:
    """The facts and calculations shown for one dealt hand."""

    round_number: int
    first_card: int
    second_card: int
    bet: int
    third_card: int | None
    result: str
    probability: float
    expected_change: float
    actual_change: int
    bank_start: int
    bank_end: int
    reason: str


def win_probability(low_card: int, high_card: int) -> float:
    """Return the exact probability that the third card lies strictly between."""
    if not 2 <= low_card < high_card <= 14:
        raise ValueError("cards must satisfy 2 <= low < high <= 14")
    return (high_card - low_card - 1) / 13.0


def choose_bet(state: GameState) -> int:
    """Choose a legal, conservative Kelly-style even-money wager.

    For an even-money wager, the full Kelly fraction is ``2p - 1``.  We use
    half Kelly to reduce volatility while still increasing the bankroll when
    the hand has positive expected value.  A positive edge wagers at least
    one dollar; a non-positive edge means betting zero and waiting.
    """
    if state.bankroll <= 0 or state.bankroll >= state.target:
        return 0
    probability = win_probability(state.low_card, state.high_card)
    edge = 2.0 * probability - 1.0
    if edge <= 0:
        return 0
    wager = int(state.bankroll * edge * 0.5)
    return max(1, min(wager, state.bankroll))


def card_value(text: str) -> int | None:
    """Convert one visible BASIC card label to its numeric value."""
    text = text.strip().upper()
    if text.isdigit():
        value = int(text)
        return value if 2 <= value <= 14 else None
    return CARD_NAMES.get(text)


def parse_hand(transcript: str) -> tuple[int, int]:
    """Extract the latest two face-up cards from visible game output."""
    marker = "HERE ARE YOUR NEXT TWO CARDS:"
    section = transcript.rsplit(marker, 1)[-1]
    cards = []
    for line in section.splitlines():
        value = card_value(line)
        if value is not None:
            cards.append(value)
    if len(cards) < 2:
        raise ValueError("could not parse two cards from game output")
    return cards[-2], cards[-1]


def parse_bankroll(transcript: str) -> int:
    """Extract the most recent displayed bankroll."""
    matches = re.findall(r"YOU NOW HAVE\s+(-?\d+)\s+DOLLARS\.", transcript)
    if not matches:
        raise ValueError("could not parse bankroll from game output")
    return int(matches[-1])


def card_label(value: int | None) -> str:
    """Format a numeric card as the BASIC listing displays it."""
    if value is None:
        return "--"
    return CARD_LABELS.get(value, str(value))


def parse_third_card(segment: str) -> int | None:
    """Find the third card printed after a non-zero wager."""
    cards = []
    for line in segment.splitlines():
        value = card_value(line)
        if value is not None:
            cards.append(value)
    return cards[-1] if cards else None


def summarize_round(round_number: int, state: GameState, bet: int,
                    segment: str, bank_end: int) -> RoundSummary:
    """Turn one visible hand and its outcome into a report record."""
    probability = win_probability(state.low_card, state.high_card)
    expected = bet * (2.0 * probability - 1.0)
    if bet == 0:
        result = "WAIT"
        third_card = None
        actual = 0
        reason = "NO POSITIVE EDGE"
    else:
        third_card = parse_third_card(segment)
        if "YOU WIN!!!" in segment:
            result, actual = "WIN", bet
        elif "SORRY, YOU LOSE" in segment:
            result, actual = "LOSS", -bet
        else:
            raise ValueError("could not determine round result")
        reason = "POSITIVE EDGE"
    return RoundSummary(
        round_number, state.low_card, state.high_card, bet, third_card,
        result, probability, expected, actual, state.bankroll, bank_end,
        reason,
    )


def format_report(rounds: list[RoundSummary]) -> str:
    """Return an aligned, learner-friendly table of all completed rounds."""
    if not rounds:
        return "\nNo completed rounds.\n"
    headers = [
        "Round", "First", "Second", "Bet", "Third", "Result", "P(win)",
        "Exp.change", "Actual", "Bank start", "Bank end", "Reason",
    ]
    rows = []
    for item in rounds:
        rows.append([
            str(item.round_number), card_label(item.first_card),
            card_label(item.second_card), str(item.bet),
            card_label(item.third_card), item.result,
            "%.3f" % item.probability, "%+.2f" % item.expected_change,
            "%+d" % item.actual_change, str(item.bank_start),
            str(item.bank_end), item.reason,
        ])
    widths = [
        max(len(headers[index]), *(len(row[index]) for row in rows))
        for index in range(len(headers))
    ]
    lines = [
        "Game summary",
        " ".join(header.ljust(widths[index])
                 for index, header in enumerate(headers)),
        " ".join("-" * width for width in widths),
    ]
    lines.extend(
        " ".join(value.ljust(widths[index])
                 for index, value in enumerate(row))
        for row in rows
    )
    return "\n" + "\n".join(lines) + "\n"


def read_until(stream: TextIO, output: TextIO, transcript: str,
               prompts: tuple[str, ...]) -> tuple[str, str | None]:
    """Forward child stdout character-by-character until a prompt or EOF."""
    while True:
        char = stream.read(1)
        if char == "":
            return transcript, None
        output.write(char)
        output.flush()
        transcript += char
        for prompt in prompts:
            if transcript.endswith(prompt):
                return transcript, prompt


def run_player(
    interpreter: str,
    game: str,
    target: int = 1000,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    """Run the AI at computer speed and return a process status."""
    if target <= 0:
        raise ValueError("target must be positive")

    command = [
        interpreter, os.path.join(REPOSITORY_ROOT, "interpreter", "basic.py"),
        game,
    ]
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, bufsize=1,
    )
    transcript = ""
    controlled_stop = False
    rounds = []
    pending = None
    pending_start = 0

    def forward_errors() -> None:
        for line in process.stderr:
            stderr.write(line)
            stderr.flush()

    error_thread = threading.Thread(target=forward_errors, daemon=True)
    error_thread.start()
    try:
        while True:
            transcript, prompt = read_until(
                process.stdout, stdout, transcript,
                (BETTING_PROMPT, REPLAY_PROMPT),
            )
            if prompt is None:
                break
            if pending is not None:
                segment = transcript[pending_start:]
                if re.search(r"YOU NOW HAVE\s+-?\d+\s+DOLLARS\.", segment):
                    end_bank = parse_bankroll(segment)
                elif pending[2] == 0:
                    end_bank = pending[1].bankroll
                else:
                    end_bank = 0 if "BLEW YOUR WAD" in segment else pending[1].bankroll
                rounds.append(summarize_round(
                    pending[0], pending[1], pending[2], segment, end_bank
                ))
                pending = None
            if prompt == REPLAY_PROMPT:
                process.stdin.write("NO\n")
                process.stdin.flush()
                continue

            bankroll = parse_bankroll(transcript)
            if bankroll >= target or bankroll <= 0:
                controlled_stop = True
                break
            low_card, high_card = parse_hand(transcript)
            state = GameState(
                bankroll=bankroll, low_card=low_card, high_card=high_card,
                target=target,
            )
            wager = choose_bet(state)
            process.stdin.write("%d\n" % wager)
            process.stdin.flush()
            pending = (len(rounds) + 1, state, wager)
            pending_start = len(transcript)
        if process.poll() is None:
            process.terminate()
        status = 0 if controlled_stop else process.wait()
        stdout.write(format_report(rounds))
        stdout.flush()
        return status
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Play Acey Ducey with an AI")
    parser.add_argument("--interpreter", default=sys.executable)
    parser.add_argument(
        "--game",
        default=os.path.join(
            REPOSITORY_ROOT, "games", "002-acey-ducey", "source", "aceyducey.bas"
        ),
    )
    parser.add_argument("--target", type=int, default=1000)
    args = parser.parse_args(argv)
    try:
        return run_player(
            args.interpreter, args.game, args.target,
            sys.stdout, sys.stderr,
        )
    except (OSError, ValueError, RuntimeError) as error:
        stderr = sys.stderr
        stderr.write("AI player error: %s\n" % error)
        stderr.flush()
        return 1


if __name__ == "__main__":
    sys.exit(main())
