import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from process_pages import (
    ManifestError,
    StageWorkers,
    extract_pages,
    load_manifest,
)


class ExtractTiffPagesTests(unittest.TestCase):
    def make_source(self, directory: Path) -> Path:
        source = directory / "source.tif"
        pages = [
            Image.new("RGB", (20, 20), color=(255, 0, 0)),
            Image.new("RGB", (20, 20), color=(0, 255, 0)),
            Image.new("RGB", (20, 20), color=(0, 0, 255)),
        ]
        pages[0].save(source, save_all=True, append_images=pages[1:], dpi=(300, 300))
        for page in pages:
            page.close()
        return source

    def test_manifest_order_and_metadata_are_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "archive"
            archive.mkdir()
            source = self.make_source(archive)
            source_size = source.stat().st_size
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "segments": [
                            {
                                "source": source.name,
                                "pages": [3, 1, 2],
                                "role": "interior",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            requests = load_manifest(manifest)
            output = root / "pages"
            stats = StageWorkers(available_processors=2)
            paths = extract_pages(archive, output, requests, workers=2, worker_stats=stats)

            self.assertEqual(paths[0].name, "page-001.tif")
            self.assertEqual(paths[-1].name, "page-003.tif")
            self.assertGreaterEqual(len(stats.process_ids), 1)
            self.assertLessEqual(len(stats.process_ids), 2)
            with Image.open(paths[0]) as page:
                self.assertEqual(page.getpixel((0, 0)), (0, 0, 255))
                self.assertEqual(page.info["dpi"], (300.0, 300.0))
            self.assertEqual(source.stat().st_size, source_size)
            skipped_stats = StageWorkers(available_processors=2)
            extract_pages(archive, output, requests, workers=2, worker_stats=skipped_stats)
            self.assertEqual(len(skipped_stats.process_ids), 0)
            dry_stats = StageWorkers(available_processors=2)
            extract_pages(archive, output, requests, workers=2, overwrite=True, dry_run=True, worker_stats=dry_stats)
            self.assertEqual(len(dry_stats.process_ids), 0)

    def test_existing_output_is_skipped_and_can_be_forced(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "archive"
            archive.mkdir()
            source = self.make_source(archive)
            requests = [
                type(
                    "Request",
                    (),
                    {
                        "source": Path(source.name),
                        "source_name": source.stem,
                        "source_page": 1,
                        "output_page": 1,
                        "role": "interior",
                    },
                )()
            ]
            output = root / "pages"
            output.mkdir()
            output_path = output / "page-001.tif"
            output_path.write_bytes(b"existing")
            extract_pages(archive, output, requests)
            self.assertEqual(output_path.read_bytes(), b"existing")
            extract_pages(archive, output, requests, overwrite=True)
            with Image.open(output_path) as page:
                self.assertEqual(page.getpixel((0, 0)), (255, 0, 0))

    def test_extract_rejects_output_inside_archive(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = self.make_source(root)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"segments": [{"source": source.name, "pages": [1]}]}))
            with self.assertRaises(ManifestError):
                extract_pages(root, root / "output", load_manifest(manifest))

    def test_invalid_manifest_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text('{"segments": [{"source": "x.tif", "pages": [0]}]}')
            with self.assertRaises(ManifestError):
                load_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
