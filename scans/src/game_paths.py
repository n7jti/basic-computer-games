"""Names of game directories derived from stable program IDs and book pages."""

import re


GAME_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
DIRECTORY = re.compile(r"([0-9]{3})-(.+)")


def game_directory(identifier, printed_page):
    if not isinstance(identifier, str) or not GAME_ID.fullmatch(identifier):
        raise ValueError(f"invalid game ID: {identifier!r}")
    if not isinstance(printed_page, str) or not re.fullmatch(r"[0-9]+", printed_page):
        raise ValueError(f"{identifier}: invalid printed page: {printed_page!r}")
    page = int(printed_page)
    if not 1 <= page <= 999:
        raise ValueError(f"{identifier}: invalid printed page: {printed_page!r}")
    return f"{page:03d}-{identifier}"


def parse_game_directory(name):
    match = DIRECTORY.fullmatch(name)
    if not match:
        raise ValueError(f"invalid game directory: {name!r}")
    page, identifier = match.groups()
    if game_directory(identifier, page) != name:
        raise ValueError(f"invalid game directory: {name!r}")
    return identifier, int(page)
