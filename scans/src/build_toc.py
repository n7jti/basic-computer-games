"""Build program page-range metadata by OCR of the table of contents."""

from __future__ import annotations

import argparse
import csv
import difflib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from game_paths import parse_game_directory


DEFAULT_CONFIG = Path(__file__).resolve().with_name("toc.json")
ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}

Box = tuple[int, int, int, int]


class TocError(ValueError):
    """Raised when the configuration, OCR result, or metadata is invalid."""


@dataclass
class TocLine:
    title: str
    printed_page: str


@dataclass
class Entry:
    id: str
    title: str
    type: str
    printed_page: str
    first: int = 0
    last: int = 0


def normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def roman_to_int(text: str) -> int:
    total = 0
    previous = 0
    for letter in reversed(text.upper()):
        value = ROMAN_VALUES[letter]
        total += -value if value < previous else value
        previous = max(previous, value)
    return total


def find_columns(image: Image.Image, layout: dict[str, Any]) -> list[Box]:
    """Return pixel boxes for the text columns, left to right."""
    width, height = image.size
    if layout.get("column_boxes"):
        return [tuple(box) for box in layout["column_boxes"]]

    region = layout["region"]
    left, right = round(region["left"] * width), round(region["right"] * width)
    top, bottom = round(region["top"] * height), round(region["bottom"] * height)
    ink = np.asarray(image.convert("L").crop((left, top, right, bottom))) < 128

    # Small marks in a gutter contribute too few pixels to count as text.
    occupied = np.flatnonzero(ink.sum(axis=0) > layout["max_gutter_ink_pixels"])
    if occupied.size == 0:
        raise TocError("No text found in the search region")
    # Names and page numbers are also far apart, so take only the widest gaps.
    gaps = np.diff(occupied)
    candidates = np.flatnonzero(gaps > layout["min_gutter_pixels"])
    if candidates.size < layout["columns"] - 1:
        raise TocError(
            f"Detected {candidates.size + 1} columns, expected {layout['columns']}; "
            "adjust the layout settings or set column_boxes"
        )
    widest = candidates[np.argsort(gaps[candidates])[::-1]]
    breaks = np.sort(widest[:layout["columns"] - 1])
    starts = occupied[np.r_[0, breaks + 1]]
    ends = occupied[np.r_[breaks, occupied.size - 1]]

    pad = layout["padding_pixels"]
    boxes = []
    for start, end in zip(starts, ends):
        rows = np.flatnonzero(ink[:, start:end + 1].any(axis=1))
        boxes.append((
            max(left + int(start) - pad, 0),
            max(top + int(rows[0]) - pad, 0),
            min(left + int(end) + 1 + pad, width),
            min(top + int(rows[-1]) + 1 + pad, height),
        ))
    return boxes


def find_tesseract(configured: str | None) -> str:
    for candidate in (configured, "tesseract"):
        if candidate and (found := shutil.which(candidate)):
            return found
    raise TocError(
        "Tesseract was not found; install it with "
        "'winget install UB-Mannheim.TesseractOCR' or set ocr.tesseract"
    )


def ocr_lines(image: Image.Image, settings: dict[str, Any]) -> list[str]:
    """OCR an image and return its text lines from top to bottom."""
    scale = settings.get("upscale", 1)
    image = image.convert("L")
    image = image.resize((image.width * scale, image.height * scale), Image.Resampling.LANCZOS)
    bordered = Image.new("L", (image.width + 40, image.height + 40), 255)
    bordered.paste(image, (20, 20))
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "ocr.png"
        bordered.save(source, dpi=(300 * scale, 300 * scale))
        result = subprocess.run(
            [
                find_tesseract(settings.get("tesseract")), str(source), "stdout",
                "-l", settings.get("language", "eng"),
                "--psm", str(settings.get("psm", 6)), "tsv",
            ],
            capture_output=True, encoding="utf-8", check=False,
        )
    if result.returncode != 0:
        raise TocError(f"Tesseract failed: {result.stderr.strip()}")

    lines: dict[tuple[str, str, str], list[str]] = {}
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") == "5" and text:
            lines.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append(text)
    return [" ".join(words) for words in lines.values()]


def parse_lines(lines: list[str], join_wrapped: bool = True) -> list[TocLine]:
    """Split lines into title and page number, joining wrapped titles."""
    parsed: list[TocLine] = []
    pending: list[str] = []
    for line in lines:
        words = [word for word in line.split() if any(char.isalnum() for char in word)]
        if not words:
            continue
        number = words[-1].strip(".,:;'\"`_-~()[]*")
        # OCR often reads the roman numeral I as l, i, 1 or |.
        if re.fullmatch(r"[XVIxvi][XVIxvil1|]*", number):
            number = re.sub(r"[il1|]", "I", number).upper()
        if len(words) > 1 and re.fullmatch(r"\d{1,3}|[IVXL]+", number):
            parsed.append(TocLine(" ".join(pending + words[:-1]).rstrip(" .,"), number))
            pending = []
        elif join_wrapped:
            pending += words
    if pending:
        raise TocError(f"No page number found for: {' '.join(pending)}")
    return parsed


def apply_corrections(lines: list[TocLine], corrections: dict[str, Any]) -> None:
    for line in lines:
        fix = corrections.get(line.title, {})
        line.title = fix.get("title", line.title)
        line.printed_page = str(fix.get("printed_page", line.printed_page))


def match_game(title: str, games: dict[str, str], config: dict[str, Any]) -> str | None:
    """Match a title to a games folder: exact, alias, then unambiguous fuzzy."""
    key = normalize(title)
    for alias, folder in config.get("aliases", {}).items():
        if normalize(alias) == key:
            key = normalize(folder)
    if key in games:
        return games[key]
    close = difflib.get_close_matches(key, games, n=2, cutoff=config["fuzzy_match_cutoff"])
    if len(close) == 1:
        print(f"warning: matched '{title}' to '{games[close[0]]}' approximately", file=sys.stderr)
        return games[close[0]]
    return None


def resolve_entries(lines: list[TocLine], game_ids: list[str], config: dict[str, Any]) -> list[Entry]:
    games = {normalize(name): name for name in game_ids}
    special = {normalize(t): (t, "front-matter") for t in config.get("front_matter", [])}
    special.update({normalize(t): (t, "index") for t in config.get("index_entries", [])})

    entries: list[Entry] = []
    errors: list[str] = []
    for line in lines:
        title = re.sub(r"\s*[®©°]+", "", line.title).strip()
        if normalize(title) in special:
            title, kind = special[normalize(title)]
            identifier = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        else:
            kind = "program"
            identifier = match_game(title, games, config)
            if identifier is None:
                errors.append(f"'{line.title}' does not match a game folder")
                continue
        entries.append(Entry(identifier, title, kind, line.printed_page))

    found = [entry.id for entry in entries]
    errors += [f"'{i}' appears more than once" for i in sorted(set(found)) if found.count(i) > 1]
    errors += [f"game '{i}' has no contents entry" for i in sorted(set(game_ids) - set(found))]
    if errors:
        raise TocError("\n".join(errors))
    return entries


def discover_games(games_dir: Path) -> dict[str, int]:
    games: dict[str, int] = {}
    for path in sorted(games_dir.iterdir()):
        if not path.is_dir() or path.name == "__pycache__":
            continue
        try:
            identifier, page = parse_game_directory(path.name)
        except ValueError as exc:
            raise TocError(str(exc)) from exc
        if identifier in games:
            raise TocError(f"duplicate game ID: {identifier}")
        games[identifier] = page
    return games


def validate_game_pages(entries: list[Entry], games: dict[str, int]) -> None:
    for entry in entries:
        if entry.type != "program":
            continue
        if not entry.printed_page.isdigit() or int(entry.printed_page) != games[entry.id]:
            raise TocError(
                f"{entry.id}: directory page {games[entry.id]} does not match "
                f"contents page {entry.printed_page}"
            )


def compute_ranges(entries: list[Entry], config: dict[str, Any], page_count: int) -> None:
    offsets = config["page_offsets"]
    for entry in entries:
        if entry.printed_page.isdigit():
            entry.first = int(entry.printed_page) + offsets["arabic"]
        else:
            entry.first = roman_to_int(entry.printed_page) + offsets["roman"]

    for previous, entry in zip(entries, entries[1:]):
        if entry.first <= previous.first:
            raise TocError(
                f"Page numbers are not increasing: {previous.title} {previous.printed_page}, "
                f"{entry.title} {entry.printed_page}"
            )
    for entry, following in zip(entries, entries[1:]):
        entry.last = following.first - 1
    if entries:
        entries[-1].last = page_count

    overrides = {normalize(k): v for k, v in config.get("range_overrides", {}).items()}
    for entry in entries:
        override = overrides.get(normalize(entry.title), {})
        entry.first = override.get("first", entry.first)
        entry.last = override.get("last", entry.last)

    previous_last = 0
    for entry in entries:
        if not previous_last < entry.first <= entry.last <= page_count:
            raise TocError(f"Invalid or overlapping range for {entry.title}: {entry.first}-{entry.last}")
        previous_last = entry.last


def check_index(entries: list[Entry], lines: list[TocLine], config: dict[str, Any]) -> list[str]:
    games = {normalize(e.id): e.id for e in entries if e.type == "program"}
    pages = {e.id: e.printed_page for e in entries}
    seen: set[str] = set()
    warnings = []
    for line in lines:
        title = re.sub(r"\(.*?\)|[®©°*]", "", line.title).replace("|", "I").strip()
        identifier = match_game(title, games, config)
        if identifier is None:
            warnings.append(f"index entry '{line.title}' does not match a program")
            continue
        seen.add(identifier)
        if pages[identifier] != line.printed_page:
            warnings.append(
                f"index gives {line.title} page {line.printed_page}, contents gives {pages[identifier]}"
            )
    missing = sorted(set(games.values()) - seen)
    if missing:
        warnings.append(f"not confirmed by the index: {', '.join(missing)}")
    return warnings


def crop_fraction(image: Image.Image, region: dict[str, float]) -> Image.Image:
    return image.crop((
        round(region["left"] * image.width), round(region["top"] * image.height),
        round(region["right"] * image.width), round(region["bottom"] * image.height),
    ))


class Book:
    def __init__(self, config: dict[str, Any], base: Path) -> None:
        self.config = config
        self.pages_dir = (base / config["pages_dir"]).resolve()

    def path(self, number: int) -> Path:
        return self.pages_dir / self.config["page_name"].format(number)

    def page(self, number: int) -> Image.Image:
        try:
            with Image.open(self.path(number)) as image:
                return image.convert("L")
        except OSError as exc:
            raise TocError(f"Unable to read page image {self.path(number)}: {exc}") from exc

    def page_count(self) -> int:
        number = 0
        while self.path(number + 1).is_file():
            number += 1
        return number

    def read_columns(
        self, number: int, layout: dict[str, Any], debug_dir: Path | None, join_wrapped: bool,
        ocr: dict[str, Any] | None = None,
    ) -> list[TocLine]:
        image = self.page(number)
        boxes = find_columns(image, layout)
        if debug_dir:
            debug_dir.mkdir(parents=True, exist_ok=True)
            overlay = image.convert("RGB")
            draw = ImageDraw.Draw(overlay)
            for column, box in enumerate(boxes, start=1):
                draw.rectangle(box, outline=(255, 0, 0), width=4)
                image.crop(box).save(debug_dir / f"page-{number:03d}-column-{column}.png")
            overlay.save(debug_dir / f"page-{number:03d}-columns.png")
        lines: list[str] = []
        for box in boxes:
            lines += ocr_lines(image.crop(box), ocr or self.config["ocr"])
        return parse_lines(lines, join_wrapped)


def footer_crops(image: Image.Image, footer: dict[str, Any]) -> list[Image.Image]:
    """Cut out the short marks on the lowest text line, where the page number is."""
    area = crop_fraction(image, footer["region"])
    ink = np.asarray(area) < 128
    rows = np.flatnonzero(ink.any(axis=1))
    if rows.size == 0:
        return []
    lines = np.split(rows, np.flatnonzero(np.diff(rows) > 6) + 1)
    lines = [line for line in lines if line.size >= footer["min_height_pixels"]]
    if not lines:
        return []
    top, bottom = int(lines[-1][0]), int(lines[-1][-1]) + 1
    columns = np.flatnonzero(ink[top:bottom].any(axis=0))
    words = np.split(columns, np.flatnonzero(np.diff(columns) > footer["word_gap_pixels"]) + 1)
    return [
        area.crop((int(word[0]), top, int(word[-1]) + 1, bottom))
        for word in words
        if word[-1] - word[0] < footer["max_width_pixels"]
    ]


def check_footers(book: Book, entries: list[Entry], footer: dict[str, Any]) -> list[str]:
    settings = {**book.config["ocr"], **footer.get("ocr", {})}
    warnings = []
    unread = []
    for entry in entries:
        if not entry.printed_page.isdigit():
            continue
        numbers = []
        for crop in footer_crops(book.page(entry.first), footer):
            numbers += re.findall(r"\d+", " ".join(ocr_lines(crop, settings)))
        if not numbers:
            unread.append(entry.id)
        elif entry.printed_page not in numbers:
            warnings.append(
                f"{book.path(entry.first).name} footer reads {', '.join(numbers)}, "
                f"expected {entry.printed_page} ({entry.title})"
            )
    if unread:
        warnings.append(f"footer not readable on the first page of: {', '.join(unread)}")
    return warnings


def build(config_path: Path, debug_dir: Path | None = None, checks: bool = True) -> tuple[Path, dict]:
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TocError(f"Unable to read config {config_path}: {exc}") from exc
    base = config_path.resolve().parent
    book = Book(config, base)
    games_dir = (base / config["games_dir"]).resolve()
    if not games_dir.is_dir():
        raise TocError(f"Games directory not found: {games_dir}")
    games = discover_games(games_dir)

    lines = book.read_columns(config["toc_page"], config["layout"], debug_dir, True)
    apply_corrections(lines, config.get("corrections", {}))
    entries = resolve_entries(lines, list(games), config)
    validate_game_pages(entries, games)
    page_count = book.page_count()
    compute_ranges(entries, config, page_count)

    if checks:
        warnings: list[str] = []
        check = config.get("checks", {})
        if "index" in check:
            index = check["index"]
            index_lines = book.read_columns(
                index["page"], index["layout"], debug_dir, False,
                {**config["ocr"], **index.get("ocr", {})},
            )
            warnings += check_index(entries, index_lines, config)
        if "footer" in check:
            warnings += check_footers(book, entries, check["footer"])
        for warning in warnings:
            print(f"warning: {warning}", file=sys.stderr)

    metadata = {
        "version": 1,
        "source": {"toc_page": book.path(config["toc_page"]).name},
        "entries": [
            {
                "id": e.id,
                "title": e.title,
                "type": e.type,
                "printed_page": e.printed_page,
                "first_page": book.path(e.first).name,
                "last_page": book.path(e.last).name,
            }
            for e in entries
        ],
    }
    return (base / config["output"]).resolve(), metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, help="override the configured output file")
    parser.add_argument("--debug-dir", type=Path, help="write column overlays and crops")
    parser.add_argument("--no-checks", action="store_true", help="skip index and footer cross-checks")
    parser.add_argument("--dry-run", action="store_true", help="print JSON without writing it")
    args = parser.parse_args(argv)

    try:
        output, metadata = build(args.config, args.debug_dir, not args.no_checks)
    except TocError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(metadata, indent=2) + "\n"
    if args.dry_run:
        print(text, end="")
        return 0
    output = args.output or output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print(f"wrote {len(metadata['entries'])} entries to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
