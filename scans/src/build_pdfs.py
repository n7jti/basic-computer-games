"""Build one PDF per program from the black-and-white pages.

PDFs are written to scans/pdf and, once every one has been built, copied to
games/<page>-<id>/scan/<program title>.pdf.
"""

import argparse
import io
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

import img2pdf
from PIL import Image

from game_paths import game_directory

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DPI = 300
MAX_WINDOWS_WORKERS = 61
PAGE_NAME = re.compile(r"page-(\d+)\.tif")
INVALID_NAME = re.compile(
    r'[<>:"/\\|?*\x00-\x1f]|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)(\.|$)',
    re.IGNORECASE,
)


def load_programs(root):
    """Return validated (game directory, title, page paths) tuples."""
    metadata = root / "scans" / "metadata" / "programs.json"
    pages_dir = root / "scans" / "black-and-white"
    entries = json.loads(metadata.read_text(encoding="utf-8"))["entries"]
    programs, errors, titles, directories = [], [], set(), set()
    for entry in entries:
        if entry["type"] != "program":
            continue
        game, title = entry["id"], entry["title"]
        try:
            directory = game_directory(game, entry["printed_page"])
        except (KeyError, ValueError) as error:
            errors.append(f"{game}: {error}")
            continue
        if directory in directories:
            errors.append(f"{game}: duplicate game directory {directory!r}")
        directories.add(directory)
        if not title or INVALID_NAME.search(title):
            errors.append(f"{game}: title {title!r} is not a valid file name")
        if title.casefold() in titles:
            errors.append(f"{game}: duplicate title {title!r}")
        titles.add(title.casefold())
        if not (root / "games" / directory).is_dir():
            errors.append(f"{game}: no such game folder: {directory}")
        first = PAGE_NAME.fullmatch(entry["first_page"])
        last = PAGE_NAME.fullmatch(entry["last_page"])
        if not first or not last or int(first[1]) > int(last[1]):
            errors.append(f"{game}: invalid page range")
            continue
        width = len(first[1])
        pages = [
            pages_dir / f"page-{number:0{width}}.tif"
            for number in range(int(first[1]), int(last[1]) + 1)
        ]
        errors.extend(
            f"{game}: missing {page.name}" for page in pages if not page.is_file()
        )
        programs.append((directory, title, pages))
    if not programs:
        errors.append("no programs found")
    if errors:
        raise ValueError("\n".join(errors))
    return programs


def build_pdf(pages, output):
    """Write the pages to a lossless 1-bit (CCITT Group 4) PDF."""
    images = []
    for page in pages:
        buffer = io.BytesIO()
        with Image.open(page) as image:
            image.convert("1", dither=Image.Dither.NONE).save(
                buffer, "TIFF", compression="group4", dpi=(DPI, DPI)
            )
        images.append(buffer.getvalue())
    # No timestamps or ids, so unchanged pages give byte-identical PDFs.
    data = img2pdf.convert(images, nodate=True, engine=img2pdf.Engine.internal)
    partial = output.with_name(output.name + ".tmp")
    partial.write_bytes(data)
    os.replace(partial, output)
    return len(data)


def build_all(root, workers=None):
    """Build and publish every program PDF; return (count, bytes, workers)."""
    programs = load_programs(root)
    pdf_dir = root / "scans" / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    workers = min(workers or os.cpu_count() or 1, len(programs))
    if sys.platform == "win32":
        workers = min(workers, MAX_WINDOWS_WORKERS)

    total, failures = 0, []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        # Longest programs first keeps the workers evenly loaded.
        futures = {
            pool.submit(build_pdf, pages, pdf_dir / f"{title}.pdf"): game
            for game, title, pages in sorted(
                programs, key=lambda program: len(program[2]), reverse=True
            )
        }
        for future in as_completed(futures):
            try:
                total += future.result()
            except Exception as error:
                failures.append(f"{futures[future]}: {error}")
    if failures:
        raise RuntimeError(
            "no PDFs were copied to the games:\n" + "\n".join(sorted(failures))
        )

    def publish(program):
        game, title, _ = program
        scan_dir = root / "games" / game / "scan"
        scan_dir.mkdir(exist_ok=True)
        name = f"{title}.pdf"
        shutil.copyfile(pdf_dir / name, scan_dir / name)
        return [path for path in scan_dir.glob("*.pdf") if path.name != name]

    with ThreadPoolExecutor() as pool:
        for extras in pool.map(publish, programs):
            for extra in extras:
                print(f"warning: unexpected PDF {extra}", file=sys.stderr)
    return len(programs), total, workers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=REPOSITORY_ROOT, help="repository root"
    )
    parser.add_argument(
        "--workers", type=int, help="processes to use (default: all processors)"
    )
    args = parser.parse_args(argv)
    if args.workers is not None and args.workers < 1:
        parser.error("--workers must be at least 1")

    started = time.perf_counter()
    try:
        count, size, workers = build_all(args.root.resolve(), args.workers)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(
        f"wrote {count} PDF(s), {size / 1e6:.1f} MB, "
        f"in {time.perf_counter() - started:.2f} s with {workers} worker(s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
