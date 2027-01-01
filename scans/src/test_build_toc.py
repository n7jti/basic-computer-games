import unittest
import tempfile
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

import build_toc
from build_toc import TocError, TocLine, compute_ranges, find_columns, parse_lines, resolve_entries


def config(**extra):
    return {
        "front_matter": ["Introduction"],
        "index_entries": ["Index"],
        "page_offsets": {"arabic": 13, "roman": -1},
        "fuzzy_match_cutoff": 0.85,
        **extra,
    }


class FindColumnsTests(unittest.TestCase):
    layout = {
        "region": {"left": 0, "top": 0, "right": 1, "bottom": 1},
        "columns": 2,
        "min_gutter_pixels": 40,
        "max_gutter_ink_pixels": 5,
        "padding_pixels": 0,
    }

    def page(self):
        image = Image.new("L", (600, 200), 255)
        draw = ImageDraw.Draw(image)
        # Two columns of name and number, with a wide gap inside each.
        for x in (20, 130, 340, 450):
            draw.rectangle((x, 20, x + 49, 179), fill=0)
        draw.rectangle((255, 90, 258, 93), fill=0)
        return image

    def test_splits_at_gutter_despite_inner_gaps_and_specks(self):
        boxes = find_columns(self.page(), self.layout)
        self.assertEqual(boxes, [(20, 20, 180, 180), (340, 20, 500, 180)])

    def test_reports_missing_columns(self):
        with self.assertRaisesRegex(TocError, "expected 5"):
            find_columns(self.page(), {**self.layout, "columns": 5})


class ParseLinesTests(unittest.TestCase):
    def test_parses_wrapped_titles_noise_and_misread_roman_numerals(self):
        lines = parse_lines([
            "Introduction x", "Conversion To Other", "_ Basics , Xill", "Basketball . 12", "Depth Charge .55",
        ])
        self.assertEqual(
            [(line.title, line.printed_page) for line in lines],
            [
                ("Introduction", "X"), ("Conversion To Other Basics", "XIII"),
                ("Basketball", "12"), ("Depth Charge", "55"),
            ],
        )

    def test_rejects_trailing_title_without_page(self):
        with self.assertRaisesRegex(TocError, "Trap"):
            parse_lines(["Train 175", "Trap"])


class ResolveEntriesTests(unittest.TestCase):
    games = ["high-iq", "mastermind", "batnum"]

    def test_matches_punctuation_alias_and_near_misses(self):
        lines = [TocLine("High I-Q", "86"), TocLine("Master Mlnd®", "110"), TocLine("Bantum", "14")]
        with mock.patch("sys.stderr"):
            entries = resolve_entries(lines, self.games, config(aliases={"Bantum": "batnum"}))
        self.assertEqual([e.id for e in entries], ["high-iq", "mastermind", "batnum"])

    def test_reports_unmatched_and_missing_games(self):
        with self.assertRaises(TocError) as raised:
            resolve_entries([TocLine("Chess", "1")], ["batnum"], config())
        self.assertIn("'Chess' does not match", str(raised.exception))
        self.assertIn("'batnum' has no contents entry", str(raised.exception))


class GameDirectoriesTests(unittest.TestCase):
    def test_discovery_and_matching_preserve_numeric_game_ids(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("002-acey-ducey", "167-3-d-plot", "177-23-matches"):
                (root / name).mkdir()
            games = build_toc.discover_games(root)
            entries = resolve_entries(
                [TocLine("Acey Ducey", "2"), TocLine("3-D Plot", "167"),
                 TocLine("23 Matches", "177")],
                list(games), config(),
            )
            build_toc.validate_game_pages(entries, games)
            self.assertEqual(
                [entry.id for entry in entries],
                ["acey-ducey", "3-d-plot", "23-matches"],
            )

    def test_rejects_malformed_duplicate_and_mismatched_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "2-acey-ducey").mkdir()
            with self.assertRaisesRegex(TocError, "invalid game directory"):
                build_toc.discover_games(root)
            (root / "2-acey-ducey").rmdir()
            (root / "002-acey-ducey").mkdir()
            games = build_toc.discover_games(root)
            entries = resolve_entries([TocLine("Acey Ducey", "3")], list(games), config())
            with self.assertRaisesRegex(TocError, "does not match"):
                build_toc.validate_game_pages(entries, games)
            (root / "003-acey-ducey").mkdir()
            with self.assertRaisesRegex(TocError, "duplicate game ID"):
                build_toc.discover_games(root)


class ComputeRangesTests(unittest.TestCase):
    def entries(self, *pages):
        return [build_toc.Entry(str(i), str(i), "program", page) for i, page in enumerate(pages)]

    def test_offsets_and_overrides(self):
        entries = self.entries("X", "2", "3")
        compute_ranges(entries, config(range_overrides={"0": {"last": 10}}), 20)
        self.assertEqual([(e.first, e.last) for e in entries], [(9, 10), (15, 15), (16, 20)])

    def test_rejects_out_of_order_and_overlapping_pages(self):
        with self.assertRaisesRegex(TocError, "not increasing"):
            compute_ranges(self.entries("5", "3"), config(), 30)
        with self.assertRaisesRegex(TocError, "overlapping"):
            compute_ranges(self.entries("2", "3"), config(range_overrides={"0": {"last": 16}}), 30)


if __name__ == "__main__":
    unittest.main()
