import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from PIL import Image

from process_pages import (
    StageWorkers,
    _component_is_compact,
    _dust_candidates,
    available_logical_processors,
    despeckle_page,
    estimate_skew,
    format_run_summary,
    main,
    process_array,
    process_stage,
    parse_page_range,
    remove_edge_shadows,
    select_worker_count,
)


class ProcessPagesTests(unittest.TestCase):
    def settings(self):
        return {
            "stages": {
                "deskewed": {"max_angle": 2.0},
                "deshadowed": {"margin_pixels": 75, "per_page": {}},
                "black-and-white": {"threshold_percent": 90, "per_page": {}},
            },
            "cover_pages": ["page-001.tif", "page-200.tif"],
        }

    def test_black_and_white_uses_percentage_threshold(self):
        image = np.array([[229, 230, 231]], dtype=np.uint8)
        result = process_array(
            image, "black-and-white", self.settings()["stages"]["black-and-white"]
        )
        np.testing.assert_array_equal(result, [[0, 255, 255]])

    def test_black_and_white_rejects_invalid_percentage(self):
        with self.assertRaises(ValueError):
            process_array(
                np.zeros((4, 4), dtype=np.uint8),
                "black-and-white",
                {"threshold_percent": 101},
            )

    def test_despeckle_removes_compact_dark_speck_and_returns_mask(self):
        image = np.full((100, 100), 255, dtype=np.uint8)
        image[49:51, 49:51] = 0
        result, mask = despeckle_page(image, debug_mask=True)
        self.assertEqual(result.dtype, image.dtype)
        self.assertEqual(result.shape, image.shape)
        self.assertGreater(np.count_nonzero(mask), 0)
        self.assertEqual(int(result[50, 50]), 255)
        self.assertEqual(int(result[10, 10]), int(image[10, 10]))

    def test_despeckle_removes_larger_compact_dust(self):
        image = np.full((100, 100), 255, dtype=np.uint8)
        image[48:51, 48:51] = 0
        result, mask = despeckle_page(image, debug_mask=True)
        self.assertGreater(np.count_nonzero(mask), 0)
        self.assertEqual(int(result[49, 49]), 255)

    def test_despeckle_protects_dust_near_punctuation(self):
        image = np.full((120, 120), 255, dtype=np.uint8)
        image[60:62, 60:62] = 0
        image[55:66, 66] = 0
        result, mask = despeckle_page(image, debug_mask=True)
        self.assertEqual(np.count_nonzero(mask), 0)
        np.testing.assert_array_equal(result, image)

    def test_despeckle_area_threshold_scales_with_dpi(self):
        image = np.full((200, 200), 255, dtype=np.uint8)
        image[98:102, 98:102] = 0
        _, mask_at_300 = despeckle_page(
            image, dpi=300, max_speckle_area=12, debug_mask=True
        )
        _, mask_at_600 = despeckle_page(
            image, dpi=600, max_speckle_area=12, debug_mask=True
        )
        self.assertEqual(np.count_nonzero(mask_at_300), 0)
        self.assertGreater(np.count_nonzero(mask_at_600), 0)

    def test_despeckle_rejects_elongated_mark(self):
        image = np.full((100, 100), 255, dtype=np.uint8)
        image[50, 45:53] = 0
        result, mask = despeckle_page(image, debug_mask=True)
        self.assertEqual(np.count_nonzero(mask), 0)
        np.testing.assert_array_equal(result, image)

    def test_despeckle_preserves_rgb_uint16_shape_and_dtype(self):
        image = np.full((50, 50, 3), 65535, dtype=np.uint16)
        image[24:26, 24:26] = 0
        result = despeckle_page(image)
        self.assertEqual(result.dtype, image.dtype)
        self.assertEqual(result.shape, image.shape)
        self.assertEqual(int(result[25, 25, 0]), 65535)

    def test_local_dust_detection_matches_full_page_neighborhoods(self):
        rng = np.random.default_rng(42)
        for radius in (1, 5, 15):
            image = np.zeros((80, 90), dtype=np.uint8)
            for _ in range(70):
                y, x = rng.integers(0, 79), rng.integers(0, 89)
                image[y:y + 2, x:x + 2] = 255
            image[0:2, 0:2] = 255
            image[-2:, -2:] = 255
            count, labels, stats, _ = cv2.connectedComponentsWithStats(image, 8)
            expected = np.zeros_like(image)
            for label in range(1, count):
                if stats[label, cv2.CC_STAT_AREA] > 15 or not _component_is_compact(labels, label, stats):
                    continue
                component = labels == label
                neighborhood = cv2.dilate(
                    component.astype(np.uint8),
                    np.ones((radius * 2 + 1, radius * 2 + 1), np.uint8),
                ).astype(bool)
                if not np.any(neighborhood & (image > 0) & ~component):
                    expected[component] = 255
            np.testing.assert_array_equal(_dust_candidates(image, 15, radius), expected)

    def test_parallel_outputs_match_serial_and_skip_existing_pages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = root / "inputs"
            inputs.mkdir()
            for page in range(1, 4):
                image = np.full((100, 100, 3), 255, dtype=np.uint8)
                image[40:42, 40:42] = 0
                Image.fromarray(image).save(inputs / f"page-{page:03}.tif", dpi=(300, 300))
            for workers in (1, 2):
                out = root / f"out{workers}"
                masks = root / f"masks{workers}"
                overlays = root / f"overlays{workers}"
                written = []
                stats = StageWorkers(available_processors=2)
                process_stage(
                    inputs, out, "despeckle", self.settings(),
                    debug_mask_dir=masks, debug_overlay_dir=overlays,
                    workers=workers, written_paths=written, worker_stats=stats,
                )
                self.assertEqual([p.name for p in written], [f"page-{n:03}.tif" for n in range(1, 4)])
                self.assertGreaterEqual(len(stats.process_ids), 1)
                self.assertLessEqual(len(stats.process_ids), workers)
                skipped_stats = StageWorkers(available_processors=2)
                skipped = []
                process_stage(
                    inputs, out, "despeckle", self.settings(), workers=workers,
                    skipped_paths=skipped, worker_stats=skipped_stats,
                )
                self.assertEqual(len(skipped), 3)
                self.assertEqual(len(skipped_stats.process_ids), 0)
                dry_stats = StageWorkers(available_processors=2)
                process_stage(
                    inputs, out, "despeckle", self.settings(), workers=workers,
                    overwrite=True, dry_run=True, worker_stats=dry_stats,
                )
                self.assertEqual(len(dry_stats.process_ids), 0)
            for kind in ("out", "masks", "overlays"):
                for page in range(1, 4):
                    name = f"page-{page:03}.tif"
                    with Image.open(root / f"{kind}1" / name) as serial, Image.open(root / f"{kind}2" / name) as parallel:
                        np.testing.assert_array_equal(np.asarray(serial), np.asarray(parallel))
                        self.assertEqual(serial.info.get("dpi"), parallel.info.get("dpi"))

    def test_invalid_worker_count_rejected(self):
        with self.assertRaisesRegex(ValueError, "workers"):
            process_stage(Path("."), Path("."), "despeckle", self.settings(), workers=0)

    def test_worker_selection_obeys_available_processors_overrides_and_limits(self):
        self.assertEqual(select_worker_count(None, 30, 20), 20)
        self.assertEqual(select_worker_count(None, 3, 20), 3)
        self.assertEqual(select_worker_count(None, 0, 20), 0)
        self.assertEqual(select_worker_count(7, 10, 4), 7)
        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(select_worker_count(None, 100, 100), 61)
            self.assertEqual(select_worker_count(100, 100, 20), 61)
        with self.assertRaises(ValueError):
            select_worker_count(0, 2, 20)

    def test_available_processors_prefers_process_count_then_affinity_then_cpu_count(self):
        with (
            mock.patch.object(os, "process_cpu_count", return_value=6, create=True),
            mock.patch.object(os, "sched_getaffinity", return_value={0, 1, 2}, create=True),
            mock.patch.object(os, "cpu_count", return_value=12),
            mock.patch.object(sys, "platform", "linux"),
        ):
            self.assertEqual(available_logical_processors(), 6)
            with mock.patch.object(os, "process_cpu_count", return_value=None, create=True):
                self.assertEqual(available_logical_processors(), 3)
                with mock.patch.object(os, "sched_getaffinity", side_effect=OSError, create=True):
                    self.assertEqual(available_logical_processors(), 12)
                    with mock.patch.object(os, "cpu_count", return_value=None):
                        self.assertEqual(available_logical_processors(), 1)

    def test_processing_rejects_output_inside_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "archive"
            archive.mkdir()
            with self.assertRaisesRegex(ValueError, "outside the archive"):
                process_stage(
                    root, archive / "output", "despeckle", self.settings(),
                    archive_dir=archive,
                )

    def test_parallel_failure_does_not_count_failed_page(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = root / "inputs"
            inputs.mkdir()
            (inputs / "page-002.tif").write_bytes(b"not a tiff")
            Image.new("L", (20, 20), 255).save(inputs / "page-003.tif")
            written = []
            with self.assertRaises(OSError):
                process_stage(
                    inputs, root / "output", "black-and-white", self.settings(),
                    workers=2, written_paths=written,
                )
            self.assertNotIn(root / "output" / "page-002.tif", written)

    def test_page_range_is_inclusive_and_validated(self):
        self.assertEqual(parse_page_range("2-10"), (2, 10))
        self.assertIsNone(parse_page_range(None))
        with self.assertRaises(ValueError):
            parse_page_range("10-2")

    def test_run_summary_reports_average_for_processed_files(self):
        summary = format_run_summary("wrote", 2, 3, 1.0, Path("output"), 20, 2)
        self.assertIn("wrote 2 file(s), skipped 3 file(s)", summary)
        self.assertIn("average 0.500 seconds/file", summary)
        self.assertIn("available logical processors: 20, workers used: 2", summary)

    def test_run_summary_uses_zero_average_when_all_files_are_skipped(self):
        summary = format_run_summary("wrote", 0, 4, 1.0, Path("output"))
        self.assertIn("average 0.000 seconds/file", summary)

    def test_cli_summaries_report_worker_usage_for_extract_and_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "archive"
            archive.mkdir()
            Image.new("L", (20, 20), 255).save(archive / "source.tif")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"segments": [{"source": "source.tif", "pages": [1]}]}))
            extracted = root / "extracted"
            settings = root / "processing.json"
            settings.write_text(json.dumps(self.settings()))
            commands = (
                ["process_pages.py", "--stage", "extract", "--archive-dir", str(archive),
                 "--manifest", str(manifest), "--output-dir", str(extracted), "--workers", "1"],
                ["process_pages.py", "--stage", "black-and-white", "--archive-dir", str(archive),
                 "--settings", str(settings), "--input-dir", str(extracted),
                 "--output-dir", str(root / "output"), "--workers", "1"],
            )
            for command in commands:
                output = io.StringIO()
                with (mock.patch.object(sys, "argv", command),
                      mock.patch("process_pages.available_logical_processors", return_value=8),
                      redirect_stdout(output)):
                    self.assertEqual(main(), 0)
                self.assertIn("available logical processors: 8, workers used: 1", output.getvalue())

    def test_longest_line_estimates_simple_skew(self):
        image = np.full((200, 300), 255, dtype=np.uint8)
        cv2.line(image, (20, 20), (280, 23), 0, 2)
        result = estimate_skew(image, {"max_angle": 2.0})
        self.assertEqual(result["signal"], "longest-horizontal-line")
        self.assertGreater(result["angle"], 0.3)

    def test_global_correction_respects_conservative_cap(self):
        image = np.full((300, 400), 255, dtype=np.uint8)
        cv2.line(image, (20, 75), (380, 100), 0, 2)
        result = estimate_skew(image, {"max_angle": 2.0})
        self.assertLessEqual(abs(result["angle"]), 2.0)

    def test_no_edges_or_text_means_no_signal(self):
        image = np.full((200, 300), 255, dtype=np.uint8)
        result = estimate_skew(image, {"max_angle": 2.0})
        self.assertEqual(result["signal"], "no-line")
        self.assertEqual(result["angle"], 0.0)

    def test_deshadow_replaces_all_four_edge_margins(self):
        options = {"margin_pixels": 30}
        image = np.full((200, 240), 245, dtype=np.uint8)
        image[:30, :] = 20
        image[-30:, :] = 30
        image[:, :30] = 40
        image[:, -30:] = 50
        result, diagnostics = remove_edge_shadows(image, options)
        self.assertEqual(diagnostics[0]["status"], "margin-replaced")
        self.assertEqual(diagnostics[0]["replaced_edges"], ["top", "bottom", "left", "right"])
        self.assertTrue(np.all(result[:30, :] == 245))
        self.assertTrue(np.all(result[-30:, :] == 245))
        self.assertTrue(np.all(result[:, :30] == 245))
        self.assertTrue(np.all(result[:, -30:] == 245))
        self.assertTrue(np.all(result[30:-30, 30:-30] == 245))

    def test_deshadow_configured_exception_skips_page_0086_top(self):
        image = np.full((200, 240), 245, dtype=np.uint8)
        image[:30, :] = 20
        result, diagnostics = remove_edge_shadows(
            image,
            {"margin_pixels": 30, "skip_edges": ["top"]},
        )
        self.assertEqual(diagnostics[0]["skipped_edges"], ["top"])
        self.assertTrue(np.all(result[:30, 30:-30] == 20))
        self.assertTrue(np.all(result[:30, :30] == 245))
        self.assertTrue(np.all(result[-30:, :] == 245))

    def test_deshadow_uses_interior_paper_tone_and_preserves_interior_content(self):
        image = np.full((200, 240), 220, dtype=np.uint8)
        image[90:110, 100:140] = 20
        image[:30, :] = 30
        result, diagnostics = remove_edge_shadows(image, {"margin_pixels": 30})
        self.assertEqual(diagnostics[0]["fill_tone"], 220)
        self.assertTrue(np.all(result[:30, :] == 220))
        self.assertTrue(np.all(result[90:110, 100:140] == 20))

    def test_covers_are_copied_and_interior_is_processed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_dir = root / "pages"
            output_dir = root / "black-and-white"
            input_dir.mkdir()
            cover = np.zeros((20, 20, 3), dtype=np.uint8)
            cover[:, :, 0] = 100
            Image.fromarray(cover).save(input_dir / "page-001.tif")
            interior = np.full((20, 20), 255, dtype=np.uint8)
            interior[10, 10] = 0
            Image.fromarray(interior).save(input_dir / "page-002.tif")

            process_stage(input_dir, output_dir, "black-and-white", self.settings())

            with Image.open(output_dir / "page-001.tif") as image:
                self.assertEqual(image.mode, "RGB")
            with Image.open(output_dir / "page-002.tif") as image:
                self.assertEqual(image.mode, "L")

    def test_existing_stage_output_is_skipped_and_can_be_forced(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_dir = root / "pages"
            output_dir = root / "black-and-white"
            input_dir.mkdir()
            Image.new("L", (10, 10), 255).save(input_dir / "page-002.tif")
            Image.new("L", (10, 10), 0).save(input_dir / "page-003.tif")
            output_dir.mkdir()
            output_path = output_dir / "page-002.tif"
            output_path.write_bytes(b"existing")
            quiet = io.StringIO()
            written = []
            skipped = []
            with redirect_stdout(quiet):
                process_stage(
                    input_dir,
                    output_dir,
                    "black-and-white",
                    self.settings(),
                    written_paths=written,
                    skipped_paths=skipped,
                )
            self.assertEqual(quiet.getvalue(), "")
            self.assertEqual(output_path.read_bytes(), b"existing")
            self.assertTrue((output_dir / "page-003.tif").is_file())
            self.assertEqual([path.name for path in written], ["page-003.tif"])
            self.assertEqual([path.name for path in skipped], ["page-002.tif"])

            verbose = io.StringIO()
            with redirect_stdout(verbose):
                process_stage(
                    input_dir,
                    output_dir,
                    "black-and-white",
                    self.settings(),
                    verbose=True,
                )
            self.assertIn("skipped", verbose.getvalue())
            self.assertEqual(output_path.read_bytes(), b"existing")

            process_stage(
                input_dir,
                output_dir,
                "black-and-white",
                self.settings(),
                overwrite=True,
            )
            with Image.open(output_path) as image:
                self.assertEqual(image.mode, "L")


class FullPipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "archive"
        self.archive.mkdir()
        pages = [Image.new("RGB", (200, 200), (240, 240, 240)) for _ in range(3)]
        pages[0].save(
            self.archive / "source.tif",
            save_all=True,
            append_images=pages[1:],
            dpi=(300, 300),
        )
        for page in pages:
            page.close()
        self.archive_bytes = (self.archive / "source.tif").read_bytes()
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({
            "segments": [{"source": "source.tif", "pages": [1, 2, 3]}]
        }))
        self.settings_path = self.root / "processing.json"
        self.settings_path.write_text(json.dumps({
            "cover_pages": ["page-001.tif"],
            "stages": {
                "despeckle": {"max_speckle_area": 15, "protection_radius": 15},
                "deskewed": {"max_angle": 2},
                "deshadowed": {"margin_pixels": 20},
                "black-and-white": {"threshold_percent": 90},
            },
        }))
        self.extracted = self.root / "extracted"
        self.command = [
            "process_pages.py", "--archive-dir", str(self.archive),
            "--manifest", str(self.manifest), "--settings", str(self.settings_path),
            "--debug-mask-dir", str(self.root / "masks"),
            "--debug-overlay-dir", str(self.root / "overlays"),
            "--workers", "1",
        ]

    def run_cli(self, *args):
        output, error = io.StringIO(), io.StringIO()
        with (mock.patch.object(sys, "argv", self.command + list(args)),
              mock.patch("process_pages.DEFAULT_EXTRACTED_DIR", self.extracted),
              redirect_stdout(output), redirect_stderr(error)):
            result = main()
        self.assertEqual((self.archive / "source.tif").read_bytes(), self.archive_bytes)
        return result, output.getvalue(), error.getvalue()

    def test_full_pipeline_skips_and_regenerates_downstream_pages(self):
        result, output, error = self.run_cli()
        self.assertEqual((result, error), (0, ""))
        for stage in ("extract", "despeckle", "deskewed", "deshadowed", "black-and-white"):
            self.assertIn(f"{stage}: wrote 3 file(s), skipped 0", output)
        for directory in ("extracted", "despeckled", "deskewed", "deshadowed", "black-and-white"):
            self.assertEqual(len(list((self.root / directory).glob("*.tif"))), 3)

        result, output, _ = self.run_cli()
        self.assertEqual(result, 0)
        self.assertEqual(output.count("wrote 0 file(s), skipped 3"), 5)

        unchanged = (self.root / "black-and-white" / "page-003.tif").read_bytes()
        (self.root / "despeckled" / "page-002.tif").unlink()
        for directory in ("deskewed", "deshadowed", "black-and-white"):
            (self.root / directory / "page-002.tif").write_bytes(b"stale")
        result, output, _ = self.run_cli()
        self.assertEqual(result, 0)
        self.assertIn("extract: wrote 0 file(s), skipped 3", output)
        for stage in ("despeckle", "deskewed", "deshadowed", "black-and-white"):
            self.assertIn(f"{stage}: wrote 1 file(s), skipped 2", output)
        for directory in ("deskewed", "deshadowed", "black-and-white"):
            with Image.open(self.root / directory / "page-002.tif") as page:
                self.assertEqual(page.size, (200, 200))
        self.assertEqual((self.root / "black-and-white" / "page-003.tif").read_bytes(), unchanged)

        result, output, _ = self.run_cli("--overwrite")
        self.assertEqual(result, 0)
        self.assertEqual(output.count("wrote 3 file(s), skipped 0"), 5)

    def test_full_dry_run_plans_missing_intermediates_without_writing(self):
        result, output, error = self.run_cli("--dry-run", "--page-range", "2-3")
        self.assertEqual((result, error), (0, ""))
        self.assertEqual(output.count("would write 2 file(s), skipped 0"), 5)
        for directory in ("extracted", "despeckled", "deskewed", "deshadowed", "black-and-white", "masks", "overlays"):
            self.assertFalse((self.root / directory).exists())

    def test_page_range_applies_to_extraction_and_full_pipeline(self):
        result, output, error = self.run_cli("--page-range", "2-2", "--workers", "2")
        self.assertEqual((result, error), (0, ""))
        self.assertEqual(output.count("wrote 1 file(s), skipped 0"), 5)
        for directory in ("extracted", "despeckled", "deskewed", "deshadowed", "black-and-white"):
            self.assertEqual([p.name for p in (self.root / directory).glob("*.tif")], ["page-002.tif"])
        result, output, error = self.run_cli("--stage", "extract", "--page-range", "3-3")
        self.assertEqual((result, error), (0, ""))
        self.assertIn("wrote 1 file(s), skipped 0", output)
        self.assertTrue((self.extracted / "page-003.tif").is_file())
        self.assertFalse((self.extracted / "page-001.tif").exists())

    def test_full_pipeline_supports_parallel_workers(self):
        result, output, error = self.run_cli("--page-range", "2-3", "--workers", "2")
        self.assertEqual((result, error), (0, ""))
        self.assertEqual(output.count("wrote 2 file(s), skipped 0"), 5)
        self.assertTrue((self.root / "black-and-white" / "page-002.tif").is_file())
        self.assertTrue((self.root / "black-and-white" / "page-003.tif").is_file())

    def test_full_pipeline_stops_on_stage_failure(self):
        settings = json.loads(self.settings_path.read_text())
        settings["stages"]["deshadowed"]["margin_pixels"] = 100
        self.settings_path.write_text(json.dumps(settings))
        result, output, error = self.run_cli()
        self.assertEqual(result, 1)
        self.assertIn("deshadow margin_pixels", error)
        self.assertIn("deskewed: wrote 3 file(s)", output)
        self.assertNotIn("black-and-white:", output)
        self.assertFalse((self.root / "black-and-white").exists())

    def test_full_pipeline_rejects_ambiguous_stage_paths(self):
        for option in ("--input-dir", "--output-dir", "--diagnostics"):
            with self.subTest(option=option):
                result, _, error = self.run_cli(option, str(self.root / "custom"))
                self.assertEqual(result, 1)
                self.assertIn("require", error)
                self.assertFalse(self.extracted.exists())


if __name__ == "__main__":
    unittest.main()
