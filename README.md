# 2D Mutator

A local Python CLI for 2D asset processing. Basic processing uses Pillow on
the CPU. An optional GPU-backed upscaling comparison can use locally supplied
model weights; no command downloads models automatically. AI image generation,
AI editing, and visual similarity search are not implemented yet.

## Setup

Requires Python 3.10 or newer. From this directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
source .venv/bin/activate
mutator --help
```

## Source protection

Every command requires `--source-root` and `--work-root`. Set the source root
to the **entire** corpus, not just the input file's immediate directory. The
roots must not overlap, inputs must be inside the source root, and outputs
must be inside the work root. Paths are resolved before checking, including
symlinks. Existing output files are not overwritten. The only exception to
writing exclusively under the work root is the explicit opt-in
`place-extractions` command described below. These checks assume the directory
structure is not changed concurrently while a command runs; use filesystem
read-only permissions for additional protection.

The examples below use:

```sh
SOURCE="/path/to/corpus"
WORK="/path/to/separate-work-directory"
```

## Catalog

```sh
mutator catalog "$SOURCE" "$WORK/catalog.sqlite" --source-root "$SOURCE" --work-root "$WORK"
```

The catalog is a new SQLite database. It records image paths, pack, byte size,
SHA-256, format, dimensions, image mode, and whether an alpha channel or
transparency metadata is present. PNG, JPEG, WebP, BMP, GIF, and TIFF
metadata are read with Pillow. SVG, SWF, AI, ASE, Aseprite, PSD, XCF, STEX,
and CTEX candidates are recorded and hashed, but their format is inferred
from the extension and their dimensions and alpha are not parsed. Other
formats are not cataloged. Categories are initially unset; hashes
identify exact byte-for-byte duplicates, not visually similar images. The
`archive_members` field is a JSON array with each ZIP member's name and entry
index, including nested ZIPs.

The scan excludes top-level `3D assets` and `Audio` directories, but images in
other mixed directories are candidates, not verified 2D art. It inspects ZIPs
without extracting them to disk. Images in the reserved
`.2d-mutator-conflicts` directory are indexed, but ZIPs there are not
reprocessed as independent archives. Symlinks and encrypted members are skipped.
The limits are 256 MiB per outer ZIP, 128 MiB per image or nested ZIP,
100,000 entries per ZIP, three nested ZIP levels, and 2 GiB of relevant
expanded members per outer ZIP. Limit violations, unreadable items, and other
skips are recorded in the `issues` table; an incomplete scan returns a nonzero
exit code and marks the database status `incomplete`. If a command aborts
unexpectedly, status remains `in_progress`. The catalog is not resumable;
choose a new output filename to run it again.

For example, inspect the database with Python:

```sh
python -c 'import sqlite3, sys; db = sqlite3.connect(sys.argv[1]); print(db.execute("SELECT COUNT(*) FROM assets").fetchone()[0]); print(*db.execute("SELECT source_path, archive_members, message FROM issues"), sep="\n")' "$WORK/catalog.sqlite"
```

For read-only queries, schema details, and agent-oriented examples, see the
[corpus database guide](CORPUS_DATABASE_GUIDE.md).

## Extract archives

```sh
mutator extract-archives "$SOURCE" "$WORK/extracted-v1" \
  --catalog "$WORK/catalog.sqlite" --updated-catalog "$WORK/catalog-with-extractions.sqlite" \
  --source-root "$SOURCE" --work-root "$WORK"
```

This extracts all files from ZIPs in the catalog's approved scope, including
non-image files and nested ZIPs. It does not execute extracted content.
Extraction uses a new directory and copies the original catalog to a new
database; neither source assets nor the existing catalog are changed.
Archive contents go into separate directories identified by an origin hash.
The new database's `extraction_archives` and `extracted_files` tables map
those directories and files back to source archives and member indices.
Supported image candidates link to their existing `assets` rows by origin and
SHA-256, or get new rows if they were absent. All extracted files have a hash
in `extracted_files`. The catalog is not otherwise refreshed from the corpus,
and mismatches against the original catalog are reported.

The same archive limits as cataloging apply, but the expanded-data limit
counts all files. Unsafe or nonportable paths, symlinks, encrypted entries,
collisions, limit violations, and read errors are skipped and recorded in
`extraction_issues`; any issue sets `extraction_status` to `incomplete` and
causes a nonzero exit code. Unexpected interruption leaves the status
`in_progress`. The operation is not resumable; use new output names to retry.

### Optional: place files beside their source ZIPs

This command intentionally creates files and directories **inside the source
corpus**. Use it only when that exception is explicitly desired:

```sh
mutator place-extractions "$SOURCE" "$WORK/catalog-with-placements.sqlite" \
  --catalog "$WORK/catalog-with-extractions.sqlite" --allow-source-writes \
  --source-root "$SOURCE" --work-root "$WORK"
```

Each extracted member is placed relative to its original ZIP's directory;
nested ZIPs are treated the same way. The command checks extracted-file hashes,
refuses symlink directories, and never overwrites an existing destination.
Identical existing files and different-content conflicts are recorded
separately. The new catalog's `placement_files` table links each placement
and its status to the original archive member. Conflicts and errors make the
placement status `incomplete` and produce a nonzero exit code. Unexpected
interruption leaves the status `in_progress`. If writing fails, a newly
created partial file may remain; pre-existing files are never removed.
The source directory structure must not change concurrently.

## Updating the corpus

For future updates, use a **new catalog filename**:

```sh
mutator update-corpus "$SOURCE" "$WORK/catalog-next.sqlite" \
  --allow-source-writes --source-root "$SOURCE" --work-root "$WORK"
```

This performs a fresh scan of the approved scope, checks archive hashes, and
creates new files beside their original ZIPs, including nested ZIPs. It never
overwrites existing files. When an existing file has different content, the
archive version is preserved under `.2d-mutator-conflicts` in a deterministic
origin-and-content-specific directory. The `materialized_files` table links
each archive member to its actual corpus path, content hash, and corresponding
asset records. It does not depend on the old temporary extraction directory.

The update is repeatable and records issues in `update_issues`. Check both
`metadata.status` and `metadata.update_status`: both must be `complete`.
Issues produce an `incomplete` status and a nonzero exit code. A crash can
leave new files and an incomplete catalog; retry using a new catalog filename.
Old catalog versions are not modified or deleted. Keep the corpus unchanged
by other processes during an update: the scan is not an atomic filesystem
snapshot, and a failed write can leave a newly created partial file. Archive
and member size and nesting limits are the same as for extraction above.

## Resize, upscale, and convert

```sh
mutator resize "$SOURCE/input.png" "$WORK/output.webp" --width 1024 --source-root "$SOURCE" --work-root "$WORK"
mutator resize "$SOURCE/input.png" "$WORK/output.jpg" --source-root "$SOURCE" --work-root "$WORK"
mutator resize "$SOURCE/sprites" "$WORK/resized" --width 128 --height 128 --filter nearest --format png --source-root "$SOURCE" --work-root "$WORK"
```

Omit dimensions to convert without resizing. Set either dimension to preserve
aspect ratio, or both to set the exact size
(which can distort the image). Upscaling uses conventional interpolation, not
AI. Choose `nearest` for pixel art; the default is `lanczos`. A single image's
output format is determined by the output file extension. Batch mode processes
supported image files in the input directory, without recursion, and defaults
to PNG. JPEG output composites transparency against white. Existing outputs are
never overwritten; batch filename collisions are reported before processing.

## Experimental AI upscaling comparison

Install the optional dependencies with `.venv/bin/python -m pip install -e
'.[ai]'`. A CUDA-enabled PyTorch build and NVIDIA GPU are required; the
comparison does not silently fall back to CPU. Supply a 4× RGB PyTorch model
in the working directory. Weights are loaded with PyTorch's restricted
`weights_only` mode. Check each model's license and training provenance
separately.

```sh
mutator compare-upscale "$SOURCE/path/to/16px-tiles" "$WORK/comparison" \
  --model "$WORK/models/model.pth" --source-root "$SOURCE" --work-root "$WORK"
```

Inputs must be 16×16 images. The command creates a new directory containing:

- `nearest/`: exact nearest-neighbor 2× baseline.
- `ai/`: 4× model output reduced to 2× with nearest-neighbor sampling.
- `ai-source-palette/`: the same AI output snapped to the input's visible RGB
  palette.
- `manifest.json`: source and model paths and SHA-256 hashes.

Transparent RGB pixels are filled from their nearest visible source pixel
before inference; output alpha is nearest-neighbor 2×. This preserves the
original alpha silhouette rather than inventing new silhouette detail.
Independently processed tiles may not join seamlessly, and the 4×→2×
reduction can discard or distort detail. Review results before use. If a
comparison fails, a partial output directory may remain; use a new name to
retry.

## Spritesheets and animation

```sh
mutator spritesheet "$SOURCE/frames" "$WORK/sheet.png" --columns 4 --source-root "$SOURCE" --work-root "$WORK"
mutator animate "$SOURCE/character.png" "$WORK/idle.png" --motion bob --amount 6 --frames 12 --duration 100 --source-root "$SOURCE" --work-root "$WORK"
mutator animate "$SOURCE/character.png" "$WORK/sway.png" --motion sway --amount 10 --source-root "$SOURCE" --work-root "$WORK"
mutator animate "$SOURCE/character.png" "$WORK/spin.png" --motion spin --source-root "$SOURCE" --work-root "$WORK"
```

Spritesheets arrange input files in lexicographic filename order, centered in
equally sized cells, and preserve transparency. Number frames with leading
zeroes when order matters. Animation creates a looping animated PNG (APNG).
Bob translates the whole sprite, sway rotates it back and forth, and spin
rotates it continuously; these are simple whole-image transforms, not
articulated character animation. `--amount` is pixels for bob and degrees for
sway; it has no effect on spin. `--duration` is milliseconds per frame.

All commands write new files only and report errors on stderr. If processing
fails, already written outputs or a partially written output may be left behind.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests
```
