# Querying the corpus database

This guide is for agents inspecting a local 2D Mutator catalog. A catalog is
a SQLite file produced by `mutator catalog`, `extract-archives`,
`place-extractions`, or `update-corpus`. There is no separate query service
or natural-language query command: translate the question into SQL and run it
locally. Do not send the database, paths, or assets to an external service
without authorization.

## Find and check the catalog

Ask for the catalog path if it is not known. Catalogs live in a separate work
root, and different files may represent different runs; do not assume that the
newest filename is the intended or most complete catalog. If none exists,
see [Catalog](README.md#catalog) for how to create one without modifying the
corpus.

The examples use Python 3.10+ and its standard-library SQLite module:

```sh
export CATALOG="/path/to/work/catalog.sqlite"
python3 - "$CATALOG" <<'PY'
import sqlite3
import sys
from pathlib import Path

uri = Path(sys.argv[1]).resolve().as_uri() + "?mode=ro"
with sqlite3.connect(uri, uri=True) as db:
    db.row_factory = sqlite3.Row
    for row in db.execute("SELECT key, value FROM metadata ORDER BY key"):
        print(dict(row))
    print("Tables:", [row["name"] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
    )])
PY
```

`mode=ro` prevents accidental writes and fails if the file is missing instead
of creating an empty database. Check `schema_version`, `source_root`,
timestamps, and `status` before interpreting results. `status` is `complete`,
`incomplete`, or `in_progress`; the latter two mean the inventory cannot be
treated as complete. Inspect `issues` for details. Extraction, placement, and
update runs add their own `extraction_status`, `placement_status`, or
`update_status` and timestamps. Check the relevant status as well as the
base `status`; a missing status or table means that stage is not recorded,
not that it completed successfully. An update can abort before creating its
update tables if the initial scan has issues.

The `source_root` is the cataloged input directory, not necessarily the
machine's current corpus location. Catalogs describe a scan in time, not a
live or atomic filesystem snapshot. Files can have changed or disappeared
since then. Confirm paths and hashes before acting on an asset.

## What is recorded

Base tables:

| Table | Contents |
| --- | --- |
| `metadata` | Key/value schema version, source root, run statuses, timestamps, and stage-specific paths. |
| `assets` | One row per indexed image candidate at a filesystem or ZIP-member origin. Includes `id`, `source_path`, `archive_members`, `pack`, `size_bytes`, `sha256`, `format`, `width`, `height`, `mode`, `has_alpha`, and `category`. |
| `source_archives` | Successfully scanned outer ZIPs: `source_path`, `size_bytes`, and `sha256`. |
| `issues` | Scan problems: `id`, `source_path`, `archive_members`, and `message`. |

`source_path` is normally relative to `metadata.source_root`. For a loose
file, `archive_members` is `[]`. For a ZIP member, `source_path` identifies
the outer ZIP and `archive_members` is a JSON array, in traversal order, of
objects such as `{"name": "sprites/hero.png", "index": 4}`. Each index is
the entry's position in its containing ZIP; names alone need not be unique.
Some walk errors may report an absolute path in an issue row. Do not treat
an archive member's `source_path` alone as the path to the image.

`pack` is a path-derived grouping, not a semantic classification: normally
the first two source-path components for paths with at least three
components, otherwise the first component. `category` starts as NULL and
is not automatically classified. `has_alpha` is 1 when an alpha channel or
transparency metadata is present, 0 when neither is present, and NULL when
unknown; it does not prove that any pixel is transparent. Dimensions, mode,
format, and alpha may be NULL after a metadata read failure. For SVG, SWF,
AI, ASE, Aseprite, PSD, XCF, STEX, and CTEX candidates, the format is inferred
from the extension and dimensions, mode, and alpha are not parsed.

The base scan inventories supported image candidates, including inside ZIPs,
not every file or verified 2D artwork. Top-level `3D assets` and `Audio` are
excluded; symlinks, encrypted members, limits, and read errors can also
affect coverage. Exact SHA-256 matches indicate identical bytes, not visual
similarity. No semantic search, image descriptions, tags, or automatic
visual similarity index is provided. See [Catalog](README.md#catalog) for
supported formats and scan limits.

Optional tables, present only in catalogs produced by the corresponding
stage:

| Stage | Tables and useful fields |
| --- | --- |
| Extraction | `extraction_archives` maps an archive origin to an `output_directory` and status; `extracted_files` maps each member to `output_path`, size, hash, and nullable `asset_id`; `extraction_issues` records problems. Paths are relative to `metadata.extraction_root`. Extraction also records non-image files. |
| Placement | `placement_files` maps member origins to `placement_path`, `status`, and `message`. Paths are relative to `source_root`; statuses include `created`, `existing_identical`, `collision_different`, and `error`. A collision is not a successful placement of that member's bytes. |
| Update | `materialized_files` maps members to `materialized_path`, size, hash, `disposition`, and nullable `archive_asset_id` and `filesystem_asset_id` references to `assets.id`. Paths are relative to `source_root`; dispositions are `created`, `existing`, `conflict_created`, or `conflict_existing`. `update_issues` records problems. |

Member origins are identified by the pair `(source_path, archive_members)`.
Do not join on member name alone. An extracted or materialized non-image file
may have no linked asset row. An update can record both an archive image and
its filesystem copy as separate asset rows, so asset counts are origin counts,
not counts of unique images.

## Running questions

Use the following runner with any SQL example below: replace the SQL inside
the triple quotes and run the entire block. It outputs one JSON object per
row, including explicit `null` values.

```sh
python3 - "$CATALOG" <<'PY'
import json
import sqlite3
import sys
from pathlib import Path

uri = Path(sys.argv[1]).resolve().as_uri() + "?mode=ro"
with sqlite3.connect(uri, uri=True) as db:
    db.row_factory = sqlite3.Row
    sql = """
        SELECT COUNT(*) AS asset_origins FROM assets
    """
    for row in db.execute(sql):
        print(json.dumps(dict(row), ensure_ascii=False))
PY
```

Use `LIMIT` when exploring, and report the catalog path, status, filters,
and any important gaps alongside answers. `PRAGMA table_info(assets)` and
the `sqlite_master` query above help inspect the actual schema before using
an optional table.

### Inventory and find candidates

```sql
-- How many asset origins are recorded by format?
SELECT COALESCE(format, '(unknown)') AS format, COUNT(*) AS origins
FROM assets GROUP BY format ORDER BY origins DESC, format;
```

```sql
-- Find small PNG candidates with an alpha channel or transparency metadata.
SELECT id, source_path, archive_members, width, height, size_bytes, sha256
FROM assets
WHERE format = 'PNG' AND width <= 64 AND height <= 64 AND has_alpha = 1
ORDER BY source_path, archive_members LIMIT 100;
```

NULL dimensions and alpha do not satisfy these filters. A filename or pack
search finds text, not the visual content of an image. Bind user-supplied
values rather than interpolating SQL:

```python
term = "hero"
rows = db.execute(
    "SELECT source_path, archive_members FROM assets "
    "WHERE instr(lower(source_path || ' ' || archive_members), lower(?)) > 0 "
    "ORDER BY source_path, archive_members LIMIT 100",
    (term,),
)
for row in rows:
    print(dict(row))
```

Place this snippet inside the runner's `with` block instead of its `sql` and
loop. It searches outer paths and the JSON text of member chains.

### Exact duplicates and coverage

```sql
-- Which byte-identical contents have more than one recorded origin?
SELECT sha256, COUNT(*) AS origins
FROM assets GROUP BY sha256 HAVING COUNT(*) > 1
ORDER BY origins DESC, sha256 LIMIT 100;
```

```sql
-- Which scan problems may make the inventory incomplete?
SELECT source_path, archive_members, message
FROM issues ORDER BY id LIMIT 100;
```

Use the hash to retrieve the individual origins with a parameterized
`WHERE sha256 = ?`. Inspect all relevant issue rows, not just the first 100,
before making completeness claims.

### Find a usable file for an archive image

For a catalog with an extraction stage, first check `extraction_status` and
that the tables exist. This query connects extracted image files to their
asset records:

```sql
SELECT a.id, a.source_path, a.archive_members, e.output_path, e.sha256
FROM assets AS a
JOIN extracted_files AS e ON e.asset_id = a.id
ORDER BY a.source_path, a.archive_members LIMIT 100;
```

Resolve `output_path` under `metadata.extraction_root`, then verify the file
and its hash. For an update catalog, use the actual corpus location instead:

```sql
SELECT m.source_path, m.archive_members, m.materialized_path, m.disposition,
       m.sha256, m.archive_asset_id, m.filesystem_asset_id
FROM materialized_files AS m
ORDER BY m.source_path, m.archive_members LIMIT 100;
```

Resolve `materialized_path` under `metadata.source_root`, including conflict
paths. For placement catalogs, inspect `placement_files` and use
`placement_path` only when the status confirms the desired bytes were
created or already identical. Check `extraction_issues`, `update_issues`,
or non-successful `placement_files` rows when those stages are incomplete.
These paths are observations, not permission to modify source assets.
