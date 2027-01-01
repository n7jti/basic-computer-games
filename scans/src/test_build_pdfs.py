import json
import tempfile
import unittest
from pathlib import Path

import pikepdf
from PIL import Image

import build_pdfs


def entry(identifier, title, first, last, kind="program", printed_page=None):
    return {
        "id": identifier,
        "title": title,
        "type": kind,
        "printed_page": str(first if printed_page is None else printed_page),
        "first_page": f"page-{first:03}.tif",
        "last_page": f"page-{last:03}.tif",
    }


class BuildPdfsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        pages = self.root / "scans" / "black-and-white"
        pages.mkdir(parents=True)
        (self.root / "scans" / "metadata").mkdir()
        for number in range(1, 4):
            Image.new("L", (100 * number, 100), 255).save(
                pages / f"page-{number:03}.tif", dpi=(300, 300)
            )
        for game in ("001-one", "002-two"):
            (self.root / "games" / game).mkdir(parents=True)
        self.write_entries(
            entry("intro", "Introduction", 1, 1, "front-matter"),
            entry("one", "Game One", 1, 1),
            entry("two", "Game Two", 2, 3),
        )

    def write_entries(self, *entries):
        (self.root / "scans" / "metadata" / "programs.json").write_text(
            json.dumps({"entries": entries}), encoding="utf-8"
        )

    def published(self):
        return sorted(
            path.relative_to(self.root).as_posix()
            for path in (self.root / "games").rglob("*.pdf")
        )

    def test_builds_ordered_pages_for_programs_only_and_is_repeatable(self):
        self.assertEqual(build_pdfs.main(["--root", str(self.root)]), 0)
        self.assertEqual(
            self.published(),
            ["games/001-one/scan/Game One.pdf", "games/002-two/scan/Game Two.pdf"],
        )
        output = self.root / "games" / "002-two" / "scan" / "Game Two.pdf"
        with pikepdf.open(output) as pdf:
            widths = [float(page.mediabox[2]) for page in pdf.pages]
        self.assertEqual(widths, [48.0, 72.0])
        first = output.read_bytes()
        build_pdfs.build_all(self.root, workers=1)
        self.assertEqual(output.read_bytes(), first)

    def test_missing_page_writes_nothing(self):
        self.write_entries(
            entry("one", "Game One", 1, 1),
            entry("two", "Game Two", 3, 4, printed_page=2),
        )
        with self.assertRaisesRegex(ValueError, "missing page-004.tif"):
            build_pdfs.build_all(self.root)
        self.assertEqual(self.published(), [])

    def test_unreadable_page_publishes_nothing(self):
        (self.root / "scans" / "black-and-white" / "page-002.tif").write_bytes(b"x")
        with self.assertRaisesRegex(RuntimeError, "002-two:"):
            build_pdfs.build_all(self.root)
        self.assertEqual(self.published(), [])

    def test_title_must_be_a_valid_file_name(self):
        self.write_entries(entry("one", "What?", 1, 1))
        with self.assertRaisesRegex(ValueError, "not a valid file name"):
            build_pdfs.build_all(self.root)

    def test_rejects_wrong_directory_page_and_invalid_printed_page(self):
        self.write_entries(entry("one", "Game One", 1, 1, printed_page=2))
        with self.assertRaisesRegex(ValueError, "no such game folder: 002-one"):
            build_pdfs.load_programs(self.root)
        self.write_entries(entry("one", "Game One", 1, 1, printed_page="X"))
        with self.assertRaisesRegex(ValueError, "invalid printed page"):
            build_pdfs.load_programs(self.root)

    def test_numeric_game_id_uses_printed_page_not_scan_page(self):
        (self.root / "games" / "167-3-d-plot").mkdir()
        self.write_entries(entry("3-d-plot", "3-D Plot", 1, 1, printed_page=167))
        self.assertEqual(build_pdfs.load_programs(self.root)[0][0], "167-3-d-plot")


if __name__ == "__main__":
    unittest.main()
