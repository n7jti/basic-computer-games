"""Process extracted scan pages through non-destructive image-cleanup stages."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, overload

import cv2
import numpy as np
from PIL import Image
import tifffile


SCANS_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVE_DIR = SCANS_DIR / "archive"
DEFAULT_EXTRACTED_DIR = SCANS_DIR / "extracted"
DEFAULT_MASK_DIR = SCANS_DIR / "despeckle-masks"
DEFAULT_OVERLAY_DIR = SCANS_DIR / "despeckle-overlays"
STAGES = ("extract", "despeckle", "deskewed", "deshadowed", "black-and-white")


class ManifestError(ValueError):
    """Raised when the extraction manifest is invalid."""


@dataclass(frozen=True)
class PageRequest:
    source: Path
    source_name: str
    source_page: int
    output_page: int
    role: str


class ProcessingError(ValueError):
    """Raised when processing settings or image data are invalid."""


@dataclass
class StageWorkers:
    available_processors: int
    process_ids: set[int] = field(default_factory=set)


def available_logical_processors() -> int:
    process_count = getattr(os, "process_cpu_count", None)
    if process_count is not None:
        try:
            count = process_count()
            if count:
                return count
        except (OSError, NotImplementedError):
            pass
    affinity = getattr(os, "sched_getaffinity", None)
    if affinity is not None:
        try:
            count = len(affinity(0))
            if count:
                return count
        except (OSError, NotImplementedError):
            pass
    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            get_mask = kernel32.GetProcessAffinityMask
            get_mask.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)
            ]
            get_mask.restype = ctypes.c_int
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
            if get_mask(kernel32.GetCurrentProcess(), ctypes.byref(process_mask), ctypes.byref(system_mask)):
                count = process_mask.value.bit_count()
                if count:
                    return count
        except (AttributeError, OSError):
            pass
    return os.cpu_count() or 1


def select_worker_count(requested: int | None, pending: int, available: int) -> int:
    if requested is not None and requested < 1:
        raise ProcessingError("workers must be at least 1")
    if pending == 0:
        return 0
    limit = 61 if sys.platform == "win32" else pending
    return min(requested if requested is not None else available, pending, limit)


def default_stage_output_dir(input_dir: Path, stage: str) -> Path:
    directory_name = "despeckled" if stage == "despeckle" else stage
    return input_dir.parent / directory_name


def load_manifest(path: Path) -> list[PageRequest]:
    """Load and validate the ordered page list from a JSON manifest."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Unable to read manifest {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise ManifestError("Manifest must contain a 'segments' array")

    requests: list[PageRequest] = []
    for segment_number, segment in enumerate(data["segments"], start=1):
        if not isinstance(segment, dict):
            raise ManifestError(f"Segment {segment_number} must be an object")
        filename = segment.get("source")
        if not isinstance(filename, str) or not filename:
            raise ManifestError(f"Segment {segment_number} has no source filename")
        pages = segment.get("pages")
        role = segment.get("role", "interior")
        if role not in {"interior", "cover-front", "cover-back"}:
            raise ManifestError(f"Segment {segment_number} has invalid role {role!r}")
        if isinstance(pages, dict):
            start = pages.get("start")
            end = pages.get("end")
            if not isinstance(start, int) or not isinstance(end, int):
                raise ManifestError(
                    f"Segment {segment_number} range must have integer start and end"
                )
            page_numbers = range(start, end + 1)
        elif isinstance(pages, list) and all(isinstance(page, int) for page in pages):
            page_numbers = pages
        else:
            raise ManifestError(
                f"Segment {segment_number} pages must be a range or integer list"
            )
        for source_page in page_numbers:
            if source_page < 1:
                raise ManifestError(
                    f"Segment {segment_number} contains invalid page {source_page}"
                )
            requests.append(
                PageRequest(
                    source=Path(filename),
                    source_name=Path(filename).stem,
                    source_page=source_page,
                    output_page=len(requests) + 1,
                    role=role,
                )
            )
    if not requests:
        raise ManifestError("Manifest does not contain any pages")
    return requests


def output_name(request: PageRequest) -> str:
    if request.output_page > 999:
        raise ManifestError("Short page names support at most 999 pages")
    return f"page-{request.output_page:03d}.tif"


def extract_pages(
    archive_dir: Path,
    output_dir: Path,
    requests: list[PageRequest],
    *,
    overwrite: bool = False,
    dry_run: bool = False,
    verbose: bool = False,
    written_paths: list[Path] | None = None,
    skipped_paths: list[Path] | None = None,
    workers: int | None = 1,
    worker_stats: StageWorkers | None = None,
) -> list[Path]:
    """Extract manifest-ordered TIFF pages without modifying archive inputs."""
    if workers is not None and workers < 1:
        raise ProcessingError("workers must be at least 1")
    output_paths = [output_dir / output_name(request) for request in requests]
    archive_root = archive_dir.resolve()
    if output_dir.resolve().is_relative_to(archive_root):
        raise ManifestError("Extraction output directory must be outside the archive")
    pending = []
    for request, output_path in zip(requests, output_paths):
        if output_path.exists() and not overwrite:
            if skipped_paths is not None:
                skipped_paths.append(output_path)
            if verbose:
                print(f"skipped {output_path} (already exists)")
        else:
            pending.append((request, output_path))

    stats = worker_stats if worker_stats is not None else StageWorkers(available_logical_processors())
    worker_count = select_worker_count(workers, len(pending), stats.available_processors)
    if not dry_run and worker_count > 1 and len(pending) > 1:
        tasks = [(archive_dir, output_dir, request, overwrite) for request, _ in pending]
        with ProcessPoolExecutor(max_workers=min(worker_count, len(tasks))) as executor:
            for output_path, process_id in executor.map(_extract_one_page, tasks):
                stats.process_ids.add(process_id)
                if written_paths is not None:
                    written_paths.append(output_path)
        return output_paths

    open_images: dict[Path, Image.Image] = {}
    try:
        for request, output_path in pending:
            source_path = (archive_dir / request.source).resolve()
            try:
                source_path.relative_to(archive_root)
            except ValueError as exc:
                raise ManifestError(
                    f"Manifest source escapes archive directory: {request.source}"
                ) from exc
            if not source_path.is_file():
                raise FileNotFoundError(f"Archive TIFF not found: {source_path}")
            image = open_images.get(source_path)
            if image is None:
                image = Image.open(source_path)
                open_images[source_path] = image
            frame_count = getattr(image, "n_frames", 1)
            if request.source_page > frame_count:
                raise ManifestError(
                    f"{source_path} has {frame_count} pages; "
                    f"manifest requested page {request.source_page}"
                )
            if dry_run:
                if written_paths is not None:
                    written_paths.append(output_path)
                continue
            output_dir.mkdir(parents=True, exist_ok=True)
            image.seek(request.source_page - 1)
            page = image.copy()
            save_kwargs: dict[str, Any] = {"format": "TIFF", "compression": "tiff_lzw"}
            if "dpi" in image.info:
                save_kwargs["dpi"] = image.info["dpi"]
            page.save(output_path, **save_kwargs)
            page.close()
            stats.process_ids.add(os.getpid())
            if written_paths is not None:
                written_paths.append(output_path)
    finally:
        for image in open_images.values():
            image.close()
    return output_paths


def _extract_one_page(task: tuple[Path, Path, PageRequest, bool]) -> tuple[Path, int]:
    archive_dir, output_dir, request, overwrite = task
    return extract_pages(archive_dir, output_dir, [request], overwrite=overwrite)[0], os.getpid()


def load_settings(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProcessingError(f"Unable to read settings {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("stages"), dict):
        raise ProcessingError("Settings must contain a 'stages' object")
    return data


def is_cover(path: Path, settings: dict[str, Any]) -> bool:
    cover_pages = settings.get("cover_pages", [])
    if not isinstance(cover_pages, list) or not all(isinstance(page, str) for page in cover_pages):
        raise ProcessingError("cover_pages must be a list of filenames")
    return path.name in cover_pages


def page_settings(settings: dict[str, Any], stage: str, filename: str) -> dict[str, Any]:
    stage_settings = settings["stages"].get(stage, {})
    if not isinstance(stage_settings, dict):
        raise ProcessingError(f"Settings for {stage} must be an object")
    result = {key: value for key, value in stage_settings.items() if key != "per_page"}
    per_page = stage_settings.get("per_page", {})
    if not isinstance(per_page, dict):
        raise ProcessingError(f"per_page settings for {stage} must be an object")
    override = per_page.get(filename, {})
    if not isinstance(override, dict):
        raise ProcessingError(f"Override for {filename} must be an object")
    result.update(override)
    return result


def estimate_skew(gray: np.ndarray, settings: dict[str, Any]) -> dict[str, Any]:
    """Find one longest page line and use it for one modest global rotation."""
    max_angle = float(settings.get("max_angle", 2.0))
    height, width = gray.shape[:2]
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 1800,
        threshold=100,
        minLineLength=max(100, int(max(height, width) * 0.25)),
        maxLineGap=30,
    )
    if lines is None:
        return {
            "angle": 0.0,
            "signal": "no-line",
            "measured_angle": None,
            "line_length": 0.0,
            "accepted": False,
            "max_angle": max_angle,
        }

    horizontal: list[tuple[float, float, tuple[int, int, int, int]]] = []
    vertical: list[tuple[float, float, tuple[int, int, int, int]]] = []
    for line in lines.reshape(-1, 4):
        x1, y1, x2, y2 = (int(value) for value in line)
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)
        if abs(dx) >= abs(dy):
            angle = math.degrees(math.atan2(dy, dx))
            if abs(angle) <= 10:
                horizontal.append((length, angle, (x1, y1, x2, y2)))
        else:
            angle = -math.degrees(math.atan2(dx, dy))
            if abs(angle) <= 10:
                vertical.append((length, angle, (x1, y1, x2, y2)))

    candidates = horizontal or vertical
    if not candidates:
        return {
            "angle": 0.0,
            "signal": "no-line",
            "measured_angle": None,
            "line_length": 0.0,
            "accepted": False,
            "max_angle": max_angle,
        }

    length, measured_angle, line = max(candidates, key=lambda candidate: candidate[0])
    accepted = abs(measured_angle) <= max_angle
    return {
        "angle": float(measured_angle if accepted else 0.0),
        "signal": "longest-horizontal-line" if horizontal else "longest-vertical-line",
        "measured_angle": float(measured_angle),
        "line_length": float(length),
        "line": line,
        "accepted": accepted,
        "max_angle": max_angle,
    }


def estimate_skew_angle(gray: np.ndarray, settings: dict[str, Any]) -> float:
    return float(estimate_skew(gray, settings)["angle"])


def rotate_for_deskew(image: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.01:
        return image
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), angle, 1.0)
    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255) if image.ndim == 3 else 255,
    )


def _detection_gray(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        gray = image
    elif image.ndim == 3 and image.shape[2] == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    else:
        raise ProcessingError("despeckle expects a grayscale or three-channel image")
    if gray.dtype == np.uint8:
        return gray
    if np.issubdtype(gray.dtype, np.integer):
        info = np.iinfo(gray.dtype)
        scaled = gray.astype(np.float32) / float(info.max)
    elif np.issubdtype(gray.dtype, np.floating):
        scaled = gray.astype(np.float32)
        if float(np.nanmax(scaled)) > 1.0:
            scaled /= 255.0
    else:
        raise ProcessingError(f"Unsupported despeckle dtype: {gray.dtype}")
    return np.clip(scaled * 255.0, 0, 255).astype(np.uint8)


def _component_is_compact(mask: np.ndarray, label: int, stats: np.ndarray) -> bool:
    x, y, width, height, area = (int(value) for value in stats[label])
    if min(width, height) == 0:
        return False
    aspect = max(width / height, height / width)
    if aspect > 3.0:
        return False
    component = np.uint8(mask[y:y + height, x:x + width] == label)
    contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return False
    contour_area = cv2.contourArea(max(contours, key=cv2.contourArea))
    hull_area = cv2.contourArea(cv2.convexHull(max(contours, key=cv2.contourArea)))
    solidity = contour_area / hull_area if hull_area else 0.0
    return solidity >= 0.55 and area / float(width * height) >= 0.35


def _dust_candidates(binary: np.ndarray, max_area: int, protection_radius: int) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    result = np.zeros(binary.shape, dtype=np.uint8)
    foreground = binary > 0
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < 1 or area > max_area or not _component_is_compact(labels, label, stats):
            continue
        x, y, width, height, _ = (int(value) for value in stats[label])
        x0 = max(0, x - protection_radius)
        y0 = max(0, y - protection_radius)
        x1 = min(binary.shape[1], x + width + protection_radius)
        y1 = min(binary.shape[0], y + height + protection_radius)
        local_labels = labels[y0:y1, x0:x1]
        component = local_labels == label
        neighborhood = cv2.dilate(
            np.uint8(component),
            np.ones((protection_radius * 2 + 1, protection_radius * 2 + 1), np.uint8),
        ) > 0
        nearby_foreground = np.count_nonzero(
            neighborhood & foreground[y0:y1, x0:x1] & ~component
        )
        if nearby_foreground:
            continue
        result[y0:y1, x0:x1][component] = 255
    return result


def _restore_inpainted_dtype(original: np.ndarray, mask: np.ndarray) -> np.ndarray:
    if original.dtype == np.uint8:
        return cv2.inpaint(original, mask, 3, cv2.INPAINT_TELEA)
    if np.issubdtype(original.dtype, np.integer):
        info = np.iinfo(original.dtype)
        working = np.clip(original.astype(np.float32) / info.max * 255.0, 0, 255).astype(np.uint8)
        repaired = cv2.inpaint(working, mask, 3, cv2.INPAINT_TELEA)
        converted = np.rint(repaired.astype(np.float32) / 255.0 * info.max).astype(original.dtype)
    elif np.issubdtype(original.dtype, np.floating):
        scale = 1.0 if float(np.nanmax(original)) <= 1.0 else 255.0
        working = np.clip(original / scale * 255.0, 0, 255).astype(np.uint8)
        repaired = cv2.inpaint(working, mask, 3, cv2.INPAINT_TELEA)
        converted = repaired.astype(np.float32) / 255.0 * scale
        converted = converted.astype(original.dtype)
    else:
        raise ProcessingError(f"Unsupported despeckle dtype: {original.dtype}")
    result = original.copy()
    result[mask > 0] = converted[mask > 0]
    return result


@overload
def despeckle_page(
    image: np.ndarray,
    dpi: int = 300,
    max_speckle_area: int | None = None,
    debug_mask: Literal[False] = False,
    protection_radius: int | None = None,
) -> np.ndarray:
    ...


@overload
def despeckle_page(
    image: np.ndarray,
    dpi: int = 300,
    max_speckle_area: int | None = None,
    debug_mask: Literal[True] = True,
    protection_radius: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    ...


def despeckle_page(
    image: np.ndarray,
    dpi: int = 300,
    max_speckle_area: int | None = None,
    debug_mask: bool = False,
    protection_radius: int | None = None,
) -> np.ndarray | tuple[np.ndarray, np.ndarray]:
    """Remove compact isolated dust while preserving the original image format."""
    if image.ndim not in (2, 3) or image.size == 0:
        raise ProcessingError("despeckle expects a non-empty 2D or 3D image")
    if dpi <= 0:
        raise ProcessingError("despeckle dpi must be positive")
    if max_speckle_area is not None and max_speckle_area < 1:
        raise ProcessingError("max_speckle_area must be positive")
    if protection_radius is not None and protection_radius < 1:
        raise ProcessingError("protection_radius must be positive")
    base_area = max_speckle_area if max_speckle_area is not None else 15
    base_radius = protection_radius if protection_radius is not None else 15
    scaled_area = max(1, int(round(base_area * (dpi / 300.0) ** 2)))
    gray = _detection_gray(image)
    block_size = max(15, int(round(31 * dpi / 300.0)))
    block_size += 1 - block_size % 2
    dark = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, 7
    )
    light = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block_size, 7
    )
    scaled_radius = max(1, int(round(base_radius * dpi / 300.0)))
    dust_mask = np.maximum(
        _dust_candidates(dark, scaled_area, scaled_radius),
        _dust_candidates(light, scaled_area, scaled_radius),
    )
    dust_mask = cv2.dilate(dust_mask, np.ones((3, 3), np.uint8), iterations=1)
    result = _restore_inpainted_dtype(image, dust_mask)
    return (result, dust_mask) if debug_mask else result


def remove_edge_shadows(gray: np.ndarray, settings: dict[str, Any]) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Replace fixed page-edge margins with sampled blank-paper tone."""
    height, width = gray.shape
    margin = int(settings.get("margin_pixels", 75))
    if margin < 1 or margin * 2 >= min(height, width):
        raise ProcessingError("deshadow margin_pixels must fit within the page")

    interior = gray[margin:height - margin, margin:width - margin]
    if interior.size == 0:
        raise ProcessingError("deshadow has no interior area for paper sampling")
    paper_cutoff = np.percentile(interior, 75)
    paper_pixels = interior[interior >= paper_cutoff]
    fill_tone = int(round(float(np.median(paper_pixels))))

    skip_edges = set(settings.get("skip_edges", []))
    valid_edges = {"top", "bottom", "left", "right"}
    invalid_edges = skip_edges - valid_edges
    if invalid_edges:
        raise ProcessingError(f"Unknown deshadow skip_edges: {sorted(invalid_edges)}")

    mask = np.zeros(gray.shape, dtype=bool)
    edge_masks = {
        "top": (slice(0, margin), slice(None)),
        "bottom": (slice(height - margin, height), slice(None)),
        "left": (slice(None), slice(0, margin)),
        "right": (slice(None), slice(width - margin, width)),
    }
    replaced_edges: list[str] = []
    for edge, slices in edge_masks.items():
        if edge not in skip_edges:
            mask[slices] = True
            replaced_edges.append(edge)

    corrected = gray.copy()
    corrected[mask] = fill_tone
    return corrected, [{
        "status": "margin-replaced",
        "margin_pixels": margin,
        "fill_tone": fill_tone,
        "replaced_edges": replaced_edges,
        "skipped_edges": sorted(skip_edges),
        "changed_pixels": int(np.count_nonzero(mask & (gray != fill_tone))),
    }]


def to_black_and_white(gray: np.ndarray, settings: dict[str, Any]) -> np.ndarray:
    threshold_percent = settings.get("threshold_percent", 90)
    if (
        isinstance(threshold_percent, bool)
        or not isinstance(threshold_percent, (int, float))
        or threshold_percent < 0
        or threshold_percent > 100
    ):
        raise ProcessingError("black-and-white threshold_percent must be between 0 and 100")
    cutoff = int(round(float(threshold_percent) * 255.0 / 100.0))
    return np.where(gray < cutoff, 0, 255).astype(np.uint8)


def read_image(path: Path) -> tuple[np.ndarray, tuple[float, float] | None]:
    with Image.open(path) as image:
        return np.array(image), image.info.get("dpi")


def write_image(path: Path, array: np.ndarray, dpi: tuple[float, float] | None) -> None:
    kwargs: dict[str, Any] = {"compression": "deflate"}
    if dpi:
        kwargs["resolution"] = dpi
    tifffile.imwrite(path, array, **kwargs)


def despeckle_overlay(image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Return an RGB review image with corrected speckles highlighted in red."""
    if image.ndim == 2:
        overlay = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
    elif image.ndim == 3 and image.shape[2] == 3:
        overlay = image.copy()
    else:
        raise ProcessingError("despeckle overlay expects a grayscale or three-channel image")
    if overlay.dtype != np.uint8:
        if np.issubdtype(overlay.dtype, np.integer):
            max_value = np.iinfo(overlay.dtype).max
            overlay = np.rint(overlay.astype(np.float32) / max_value * 255).astype(np.uint8)
        else:
            scale = 1.0 if float(np.nanmax(overlay)) <= 1.0 else 255.0
            overlay = np.clip(overlay / scale * 255, 0, 255).astype(np.uint8)
    overlay[mask > 0] = (255, 0, 0)
    return overlay


def process_array(array: np.ndarray, stage: str, settings: dict[str, Any]) -> np.ndarray:
    if stage == "despeckle":
        result = despeckle_page(
            array,
            dpi=int(settings.get("dpi", 300)),
            max_speckle_area=settings.get("max_speckle_area"),
            protection_radius=settings.get("protection_radius"),
        )
        return result
    if stage == "deskewed":
        gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY) if array.ndim == 3 else array
        return rotate_for_deskew(array, estimate_skew_angle(gray, settings))
    gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY) if array.ndim == 3 else array
    if stage == "deshadowed":
        return remove_edge_shadows(gray, settings)[0]
    if stage == "black-and-white":
        return to_black_and_white(gray, settings)
    raise ProcessingError(f"Unknown stage: {stage}")


def process_stage(
    input_dir: Path,
    output_dir: Path,
    stage: str,
    settings: dict[str, Any],
    *,
    overwrite: bool = False,
    dry_run: bool = False,
    diagnostics_path: Path | None = None,
    preview_dir: Path | None = None,
    debug_mask_dir: Path | None = None,
    debug_overlay_dir: Path | None = None,
    page_range: tuple[int, int] | None = None,
    verbose: bool = False,
    written_paths: list[Path] | None = None,
    skipped_paths: list[Path] | None = None,
    workers: int | None = 1,
    archive_dir: Path = DEFAULT_ARCHIVE_DIR,
    worker_stats: StageWorkers | None = None,
    input_paths: list[Path] | None = None,
    force_filenames: set[str] | None = None,
) -> list[Path]:
    if workers is not None and workers < 1:
        raise ProcessingError("workers must be at least 1")
    if stage not in STAGES or stage == "extract":
        raise ProcessingError(f"Stage must be one of: {', '.join(STAGES)}")
    archive_root = archive_dir.resolve()
    for path in (output_dir, diagnostics_path, preview_dir, debug_mask_dir, debug_overlay_dir):
        if path is not None and path.resolve().is_relative_to(archive_root):
            raise ProcessingError(f"Output must be outside the archive: {path}")
    inputs = sorted(input_dir.glob("*.tif") if input_paths is None else input_paths)
    forced = force_filenames or set()
    if page_range is not None:
        start_page, end_page = page_range
        inputs = [
            path for path in inputs
            if path.stem.startswith("page-")
            and path.stem[5:].isdigit()
            and start_page <= int(path.stem[5:]) <= end_page
        ]
    if not inputs:
        raise FileNotFoundError(f"No TIFF pages found in {input_dir}")
    outputs = [output_dir / path.name for path in inputs]
    if dry_run:
        for output_path in outputs:
            if output_path.exists() and not overwrite and output_path.name not in forced:
                if skipped_paths is not None:
                    skipped_paths.append(output_path)
            elif written_paths is not None:
                written_paths.append(output_path)
        return outputs

    output_dir.mkdir(parents=True, exist_ok=True)
    diagnostics: list[dict[str, Any]] = []
    pending = []
    for input_path, output_path in zip(inputs, outputs):
        if output_path.exists() and not overwrite and output_path.name not in forced:
            if skipped_paths is not None:
                skipped_paths.append(output_path)
            if verbose:
                print(f"skipped {output_path} (already exists)")
            continue
        pending.append((input_path, output_path))

    args = [
        (input_path, output_path, stage, settings, preview_dir, debug_mask_dir, debug_overlay_dir)
        for input_path, output_path in pending
    ]
    stats = worker_stats if worker_stats is not None else StageWorkers(available_logical_processors())
    worker_count = select_worker_count(workers, len(args), stats.available_processors)
    if worker_count > 1 and len(args) > 1:
        with ProcessPoolExecutor(
            max_workers=min(worker_count, len(args)), initializer=_initialize_worker
        ) as executor:
            results = executor.map(_process_one_page, args)
            for output_path, page_diagnostics, process_id in results:
                diagnostics.extend(page_diagnostics)
                stats.process_ids.add(process_id)
                if written_paths is not None:
                    written_paths.append(output_path)
    else:
        for task in args:
            output_path, page_diagnostics, process_id = _process_one_page(task)
            diagnostics.extend(page_diagnostics)
            stats.process_ids.add(process_id)
            if written_paths is not None:
                written_paths.append(output_path)
    if diagnostics_path is not None and stage in ("deskewed", "deshadowed"):
        diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
        diagnostics_path.write_text(json.dumps(diagnostics, indent=2) + "\n", encoding="utf-8")
    return outputs


def _initialize_worker() -> None:
    cv2.setNumThreads(1)


def _process_one_page(
    task: tuple[Path, Path, str, dict[str, Any], Path | None, Path | None, Path | None]
) -> tuple[Path, list[dict[str, Any]], int]:
    input_path, output_path, stage, settings, preview_dir, debug_mask_dir, debug_overlay_dir = task
    diagnostics: list[dict[str, Any]] = []
    if is_cover(input_path, settings):
        shutil.copy2(input_path, output_path)
        if debug_mask_dir is not None and stage == "despeckle":
            array, cover_dpi = read_image(input_path)
            debug_mask_dir.mkdir(parents=True, exist_ok=True)
            write_image(
                debug_mask_dir / input_path.name,
                np.zeros(array.shape[:2], dtype=np.uint8),
                cover_dpi,
            )
            if debug_overlay_dir is not None:
                debug_overlay_dir.mkdir(parents=True, exist_ok=True)
                write_image(
                    debug_overlay_dir / input_path.name,
                    despeckle_overlay(array, np.zeros(array.shape[:2], dtype=np.uint8)),
                    cover_dpi,
                )
        if stage == "deskewed":
            diagnostics.append({"file": input_path.name, "signal": "cover-preserved", "accepted": False})
        return output_path, diagnostics, os.getpid()
    array, dpi = read_image(input_path)
    options = page_settings(settings, stage, input_path.name)
    if stage == "deskewed":
        gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY) if array.ndim == 3 else array
        deskew = estimate_skew(gray, options)
        processed = rotate_for_deskew(array, deskew["angle"])
        if preview_dir is not None:
            preview = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
            if deskew.get("line") is not None:
                x1, y1, x2, y2 = deskew["line"]
                cv2.line(preview, (x1, y1), (x2, y2), (0, 0, 255), 3)
            preview_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray(preview).save(preview_dir / f"{input_path.stem}.png")
        diagnostics.append({"file": input_path.name, **deskew})
    else:
        if stage == "despeckle":
            options.setdefault("dpi", round(dpi[0]) if dpi else 300)
            processed, mask = despeckle_page(
                array,
                dpi=int(options["dpi"]),
                max_speckle_area=options.get("max_speckle_area"),
                protection_radius=options.get("protection_radius"),
                debug_mask=True,
            )
            if debug_mask_dir is not None:
                debug_mask_dir.mkdir(parents=True, exist_ok=True)
                write_image(debug_mask_dir / input_path.name, mask, dpi)
            if debug_overlay_dir is not None:
                debug_overlay_dir.mkdir(parents=True, exist_ok=True)
                write_image(
                    debug_overlay_dir / input_path.name,
                    despeckle_overlay(processed, mask),
                    dpi,
                )
            diagnostics.append({
                "file": input_path.name,
                "stage": "despeckle",
                "max_speckle_area": options.get("max_speckle_area"),
                "protection_radius": options.get("protection_radius"),
                "mask_pixels": int(np.count_nonzero(mask)),
            })
        elif stage == "deshadowed":
            gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY) if array.ndim == 3 else array
            processed, shadow_diagnostics = remove_edge_shadows(gray, options)
            diagnostics.extend({"file": input_path.name, **item} for item in shadow_diagnostics)
        else:
            processed = process_array(array, stage, options)
    write_image(output_path, processed, dpi)
    return output_path, diagnostics, os.getpid()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--settings", type=Path, default=Path(__file__).with_name("processing.json"))
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("manifest.json"))
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--stage", choices=STAGES, help="run one stage (default: all stages)")
    parser.add_argument("--diagnostics", type=Path)
    parser.add_argument("--preview-dir", type=Path)
    parser.add_argument("--debug-mask-dir", type=Path, default=DEFAULT_MASK_DIR)
    parser.add_argument("--debug-overlay-dir", type=Path, default=DEFAULT_OVERLAY_DIR)
    parser.add_argument("--page-range", type=str, metavar="START-END")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--workers", type=int, help="number of page workers (default: available logical processors)")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def parse_page_range(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    parts = value.split("-", 1)
    if len(parts) != 2:
        raise ProcessingError("page range must use START-END")
    try:
        start_page, end_page = (int(part) for part in parts)
    except ValueError as exc:
        raise ProcessingError("page range must use numeric START-END values") from exc
    if start_page < 1 or end_page < start_page:
        raise ProcessingError("page range must be positive and ordered")
    return start_page, end_page


def format_run_summary(
    action: str,
    written_count: int,
    skipped_count: int,
    elapsed_seconds: float,
    output_dir: Path,
    available_processors: int = 1,
    workers_used: int = 0,
) -> str:
    average = elapsed_seconds / written_count if written_count else 0.0
    return (
        f"{action} {written_count} file(s), skipped {skipped_count} file(s) "
        f"in {elapsed_seconds:.3f} seconds "
        f"(average {average:.3f} seconds/file) to {output_dir}; "
        f"available logical processors: {available_processors}, workers used: {workers_used}"
    )


def select_requests(
    requests: list[PageRequest], page_range: tuple[int, int] | None
) -> list[PageRequest]:
    if page_range is not None:
        start, end = page_range
        requests = [request for request in requests if start <= request.output_page <= end]
    if not requests:
        raise ProcessingError("No pages found in the selected page range")
    return requests


def run_full_pipeline(args: argparse.Namespace, page_range: tuple[int, int] | None) -> None:
    if args.input_dir is not None or args.output_dir is not None:
        raise ProcessingError("--input-dir and --output-dir require --stage")
    if args.diagnostics is not None:
        raise ProcessingError("--diagnostics requires --stage")

    requests = select_requests(load_manifest(args.manifest), page_range)
    settings = load_settings(args.settings)
    available = available_logical_processors()
    action = "would write" if args.dry_run else "wrote"

    def report(stage: str, output_dir: Path, written: list[Path], skipped: list[Path],
               stats: StageWorkers, start: float) -> None:
        print(f"{stage}: " + format_run_summary(
            action, len(written), len(skipped), time.perf_counter() - start,
            output_dir, available, len(stats.process_ids),
        ))
        if args.verbose:
            for path in written:
                print(f"output {path}")

    start = time.perf_counter()
    written: list[Path] = []
    skipped: list[Path] = []
    stats = StageWorkers(available)
    outputs = extract_pages(
        args.archive_dir, DEFAULT_EXTRACTED_DIR, requests,
        overwrite=args.overwrite, dry_run=args.dry_run, verbose=args.verbose,
        written_paths=written, skipped_paths=skipped, workers=args.workers,
        worker_stats=stats,
    )
    report("extract", DEFAULT_EXTRACTED_DIR, written, skipped, stats, start)
    forced = {path.name for path in written}
    input_dir = DEFAULT_EXTRACTED_DIR
    for stage in STAGES[1:]:
        start = time.perf_counter()
        output_dir = default_stage_output_dir(DEFAULT_EXTRACTED_DIR, stage)
        written, skipped = [], []
        stats = StageWorkers(available)
        outputs = process_stage(
            input_dir, output_dir, stage, settings,
            overwrite=args.overwrite, dry_run=args.dry_run,
            preview_dir=args.preview_dir, debug_mask_dir=args.debug_mask_dir,
            debug_overlay_dir=args.debug_overlay_dir, page_range=page_range,
            verbose=args.verbose, written_paths=written, skipped_paths=skipped,
            workers=args.workers, archive_dir=args.archive_dir, worker_stats=stats,
            input_paths=outputs, force_filenames=forced,
        )
        report(stage, output_dir, written, skipped, stats, start)
        forced = {path.name for path in written}
        input_dir = output_dir


def main() -> int:
    args = parse_args()
    try:
        if args.workers is not None and args.workers < 1:
            raise ProcessingError("workers must be at least 1")
        page_range = parse_page_range(args.page_range)
        if args.stage is None:
            run_full_pipeline(args, page_range)
            return 0
        worker_stats = StageWorkers(available_logical_processors())
        stage_start = time.perf_counter()
        if args.stage == "extract":
            output_dir = args.output_dir or DEFAULT_EXTRACTED_DIR
            requests = select_requests(load_manifest(args.manifest), page_range)
            written_paths: list[Path] = []
            skipped_paths: list[Path] = []
            outputs = extract_pages(
                args.archive_dir,
                output_dir,
                requests,
                overwrite=args.overwrite,
                dry_run=args.dry_run,
                verbose=args.verbose,
                written_paths=written_paths,
                skipped_paths=skipped_paths,
                workers=args.workers,
                worker_stats=worker_stats,
            )
            action = "would write" if args.dry_run else "wrote"
            print(format_run_summary(
                action,
                len(written_paths),
                len(skipped_paths),
                time.perf_counter() - stage_start,
                output_dir,
                worker_stats.available_processors,
                len(worker_stats.process_ids),
            ))
            if args.verbose:
                for path in written_paths:
                    print(f"output {path}")
            if args.dry_run and outputs:
                print(f"first: {outputs[0].name}")
                print(f"last:  {outputs[-1].name}")
            return 0

        input_dir = args.input_dir or DEFAULT_EXTRACTED_DIR
        output_dir = args.output_dir or default_stage_output_dir(input_dir, args.stage)
        written_paths = []
        skipped_paths = []
        outputs = process_stage(
            input_dir, output_dir, args.stage, load_settings(args.settings),
            overwrite=args.overwrite,
            dry_run=args.dry_run,
            diagnostics_path=args.diagnostics,
            preview_dir=args.preview_dir,
            debug_mask_dir=args.debug_mask_dir,
            debug_overlay_dir=args.debug_overlay_dir,
            page_range=page_range,
            verbose=args.verbose,
            written_paths=written_paths,
            skipped_paths=skipped_paths,
            workers=args.workers,
            archive_dir=args.archive_dir,
            worker_stats=worker_stats,
        )
        action = "would write" if args.dry_run else "wrote"
        print(format_run_summary(
            action,
            len(written_paths),
            len(skipped_paths),
            time.perf_counter() - stage_start,
            output_dir,
            worker_stats.available_processors,
            len(worker_stats.process_ids),
        ))
        if args.verbose:
            for path in written_paths:
                print(f"output {path}")
    except (FileExistsError, FileNotFoundError, ManifestError, OSError, ProcessingError, BrokenProcessPool) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
