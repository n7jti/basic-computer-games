# Usage

From the repository root, run all pages through every stage:

```powershell
scans\src\.venv\Scripts\python.exe scans\src\process_pages.py
```

Existing output files are skipped unless an earlier stage regenerated that
page, in which case all later stages regenerate it too. Set up the virtual
environment with `scans\src\setup.ps1` first if needed. Use `--stage` to run
only one stage, or `--page-range 1-10` to run a subset through every stage.
`--input-dir`, `--output-dir`, and `--diagnostics` require `--stage`.

## Scan page extraction

`process_pages.py --stage extract` reads multi-page TIFFs from `scans/archive/`
and writes one lossless TIFF per page to `scans/extracted/`. It never writes to
the archive.
Generated pages use the short names `page-001.tif` through `page-200.tif`;
their number is the manifest-defined book order.

The ordered page list is data-driven by `manifest.json`. Put segments in book
order and use an explicit page list when pages within a source are out of
order. The current manifest describes *Basic Compuer Games Microcompuer
Edition*, edited by David H. Ahl: timestamp scan page 1 is the front cover,
the four numbered scans contain the interior pages, and timestamp scan pages
2-4 finish the book. Segment roles are `cover-front`, `interior`, or
`cover-back`; later processing must keep the two cover roles in color.

Run the validation without writing files:

```powershell
scans\src\.venv\Scripts\python.exe scans\src\process_pages.py --stage extract --dry-run
```

Extract pages:

```powershell
scans\src\.venv\Scripts\python.exe scans\src\process_pages.py --stage extract
```

Existing output files are skipped to make reruns and spot-regeneration safe;
missing files are generated normally. Use `--overwrite` to force replacement
of existing files, and `--verbose` to print skipped-file messages. This stage does not threshold,
denoise, or create PDFs; later stages should consume these intermediate TIFFs.

## Cleanup pipeline

The cleanup pipeline retains every intermediate result:

```text
scans/extracted
  -> scans/despeckled
  -> scans/deskewed
  -> scans/deshadowed
  -> scans/black-and-white
```

Create or refresh the processing virtual environment with:

```powershell
scans\src\setup.ps1
```

The setup script installs the packages listed in `requirements.txt`:
NumPy, Pillow, OpenCV, and tifffile. Tune the defaults or add filename-specific settings
in `processing.json`; no source or prior-stage files are changed.

By default, stages use up to the number of logical processors available to
the process, capped by pending pages and the platform's process-pool limit.
Pass `--workers 1` for sequential processing or `--workers N` to override the
automatic count. Extraction workers open independent archive readers. Worker
memory use grows with the number of pages processed concurrently.

On one Windows system, processing pages 2-10 with debug masks and overlays
took 2.424 seconds with one worker and 1.629 seconds with four. The local
despeckle detection optimization reduced a separate two-page run from 4.903
to 0.407 seconds. Actual timings depend on scans, hardware, and storage.

Run one stage at a time:

```powershell
$python = "scans\src\.venv\Scripts\python.exe"
& $python scans\src\process_pages.py --stage extract
& $python scans\src\process_pages.py --stage despeckle --page-range 1-10 `
  --debug-mask-dir scans\despeckle-masks `
  --debug-overlay-dir scans\despeckle-overlays
& $python scans\src\process_pages.py --stage deskewed --input-dir scans\despeckled
& $python scans\src\process_pages.py --stage deshadowed --input-dir scans\deskewed
& $python scans\src\process_pages.py --stage black-and-white --input-dir scans\deshadowed
```

For processing stages, omitting `--input-dir` uses `scans\extracted`. The
despeckle debug directories default to `scans\despeckle-masks` and
`scans\despeckle-overlays`, so those options are optional. Use `--manifest`
and `--settings` as separate files; the manifest and processing configuration
are intentionally not combined.

Use `--dry-run` to validate the inputs and output set without writing files.
All stages skip existing output files before opening or processing their input.
Delete an individual output and rerun to regenerate it; a full-pipeline run
also refreshes that page in every subsequent stage. Add `--overwrite` to
force processing of existing outputs; add
`--verbose` to report which files were skipped and list each file newly
written. Every run ends with a stage summary such as `wrote 3 file(s), skipped
7 file(s)` plus total elapsed time and average seconds per newly processed
file; dry runs use `would write` instead. Skipped files are excluded from the
average, and an all-skipped run reports a `0.000` seconds/file average. The
summary also reports available logical processors and workers that actually
processed files; dry runs and all-skipped runs report zero workers used.
For deskew measurements, add `--diagnostics scans\deskewed\deskew.json`; the
JSON records the single selected line, its measured angle and length, the
configured cap, and whether the one global rotation was accepted. For
deshadowing, use a separate diagnostics path such as
`--diagnostics scans\deshadowed\deshadow.json`; it records the selected edge,
margin width, sampled paper tone, replaced/skipped edges, and changed-pixel
count. Deskew has one fixed
longest-line detector and a 2-degree maximum; pages with no eligible line or
an angle over the cap are copied without rotation. There are no
height-dependent corrections, fallback detectors, or deskew parameter sets.
Pages `page-001.tif` and `page-200.tif` are configured as covers and are
copied through each stage unchanged in color; only interior pages are
despeckled, deskewed, deshadowed, and thresholded.

The `despeckle` stage detects compact, isolated dark or light components in a
temporary adaptive-threshold image. Elongated components and candidates near
other foreground pixels are rejected to protect punctuation and text. Accepted
components are dilated by one pixel and removed with a small Telea inpaint.
The original dtype and channel count are preserved, and only masked pixels can
change. Pass `--debug-mask-dir` to write one binary mask TIFF per page and
`--debug-overlay-dir` to write an RGB TIFF with the accepted mask highlighted
in red. At 300 DPI, compact candidates up to 15 pixels are considered, while
foreground within a 15-pixel protection radius prevents removal near
punctuation and i/j dots. Both values scale with DPI. The normal output, mask,
and overlay use the same page filename.
`--page-range START-END` selects an inclusive subset for any stage.

The `black-and-white` stage converts each interior page to 8-bit grayscale and
then applies `threshold_percent` from `processing.json`. The default is 90:
pixels darker than 90% brightness become black (`0`), while pixels at or above
90% remain white (`255`). Covers pass through unchanged in color.

Deshadowing replaces the 75-pixel (quarter-inch at 300 DPI) top, bottom, left,
and right edge margins with a robustly sampled interior paper tone. This is
intentionally blunt: content in those bands is removed. Page 0086 is
configured to skip only its top band because printing reaches that edge. The
whole page is never background-divided or globally whitened.

## Program page ranges

`build_toc.py` reads the table of contents with OCR and writes
`scans/metadata/programs.json`, which maps each program, the front matter, and
the index to a `first_page`/`last_page` range in `scans/black-and-white`. It
requires the processed pages and Tesseract 5:

```powershell
winget install UB-Mannheim.TesseractOCR
scans\src\.venv\Scripts\python.exe scans\src\build_toc.py
```

Program IDs are unprefixed game names; each `games` folder adds the printed
starting page as a three-digit prefix, such as `002-acey-ducey`. The run fails
without writing output if a page number is unreadable or out of order, if a
folder prefix disagrees with the contents, or if contents entries and game
folders do not match one to one. It also compares the result with the
index page and printed page footers; differences are only warnings because
small text is sometimes misread. Use `--dry-run` to print the JSON,
`--debug-dir DIR` to inspect the detected columns, and `--no-checks` to skip
the cross-checks.

All book-specific settings are in `toc.json`; its paths are relative to that
file. Columns are found automatically from the widest blank gutters, or can be
given as `layout.column_boxes` (`[left, top, right, bottom]` pixels). Printed
page numbers are converted with `page_offsets`; an entry ends before the next
one starts unless `range_overrides` says otherwise. Use `aliases` for titles
that differ from their folder name and `corrections` to fix a misread entry,
for example `{"OCR title": {"title": "Right Title", "printed_page": "12"}}`.

## Program PDFs

`build_pdfs.py` makes one PDF per `program` entry in
`scans/metadata/programs.json` from the pages in `scans/black-and-white`:

```powershell
scans\src\.venv\Scripts\python.exe scans\src\build_pdfs.py
```

PDFs are built in parallel in `scans/pdf/` (ignored by git). Only when all of
them succeed is each copied to `games/<page>-<id>/scan/<title>.pdf`, replacing the
previous copy. Pages are stored losslessly as 1-bit CCITT Group 4 at 300 DPI,
and unchanged pages give byte-identical files. Front matter and the index are
not exported. Use `--workers N` to limit the process count.

If a title changes, the old PDF is not deleted; the script warns about any
other PDF in a game's `scan/` directory.
