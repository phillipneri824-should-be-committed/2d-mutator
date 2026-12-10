from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import zipfile
import zlib
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from PIL import Image

RASTER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
OPAQUE_EXTENSIONS = {".svg", ".swf", ".ai", ".ase", ".aseprite", ".psd", ".xcf", ".stex", ".ctex"}
IMAGE_EXTENSIONS = RASTER_EXTENSIONS | OPAQUE_EXTENSIONS
EXCLUDED_ROOTS = {"3D assets", "Audio"}
CONFLICT_DIRECTORY = ".2d-mutator-conflicts"
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
MAX_ENTRIES = 100_000
MAX_NESTING = 3
READ_ERRORS = (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error, Image.DecompressionBombError)


def digest(stream: BinaryIO, limit: int = MAX_MEMBER_BYTES) -> str:
    hasher = hashlib.sha256()
    total = 0
    while chunk := stream.read(1024 * 1024):
        total += len(chunk)
        if total > limit:
            raise ValueError(f"File exceeds {limit} byte limit")
        hasher.update(chunk)
    return hasher.hexdigest()


def image_metadata(stream: BinaryIO, suffix: str) -> tuple[str | None, int | None, int | None, str | None, int | None]:
    if suffix in OPAQUE_EXTENSIONS:
        return suffix[1:].upper(), None, None, None, None
    with Image.open(stream) as image:
        return image.format, image.width, image.height, image.mode, int("A" in image.getbands() or "transparency" in image.info)


def build_catalog(source: Path, output: Path) -> tuple[int, int]:
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"Corpus is not a directory: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb"):
        pass
    with sqlite3.connect(output) as db:
        db.executescript("""
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE assets (
                id INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                pack TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                format TEXT,
                width INTEGER,
                height INTEGER,
                mode TEXT,
                has_alpha INTEGER,
                category TEXT
            );
            CREATE INDEX assets_sha256 ON assets (sha256);
            CREATE TABLE source_archives (
                source_path TEXT PRIMARY KEY,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL
            );
            CREATE TABLE issues (
                id INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                message TEXT NOT NULL
            );
        """)
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("schema_version", "1"),
            ("source_root", str(source)),
            ("started_at", datetime.now(timezone.utc).isoformat()),
            ("status", "in_progress"),
        ])
        db.commit()
        asset_count = issue_count = 0

        def location(path: Path, members: list[dict[str, object]]) -> tuple[str, str]:
            return path.relative_to(source).as_posix(), json.dumps(members, ensure_ascii=False)

        def issue(path: Path, members: list[dict[str, object]], message: str) -> None:
            nonlocal issue_count
            db.execute("INSERT INTO issues (source_path, archive_members, message) VALUES (?, ?, ?)",
                       (*location(path, members), message))
            issue_count += 1

        def asset(path: Path, members: list[dict[str, object]], size: int, suffix: str,
                  opener: Callable[[], BinaryIO]) -> None:
            nonlocal asset_count
            if size > MAX_MEMBER_BYTES:
                issue(path, members, f"Image exceeds {MAX_MEMBER_BYTES} byte limit")
                return
            try:
                with opener() as stream:
                    sha256 = digest(stream)
                try:
                    with opener() as stream:
                        metadata = image_metadata(stream, suffix)
                except READ_ERRORS as error:
                    issue(path, members, f"Image metadata: {error}")
                    metadata = (None, None, None, None, None)
                relative, member_json = location(path, members)
                parts = Path(relative).parts
                pack = "/".join(parts[:2]) if len(parts) >= 3 else parts[0]
                db.execute(
                    "INSERT INTO assets (source_path, archive_members, pack, size_bytes, sha256, format, width, height, mode, has_alpha) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (relative, member_json, pack, size, sha256, *metadata),
                )
                asset_count += 1
            except READ_ERRORS as error:
                issue(path, members, f"Image read: {error}")

        def scan_zip(path: Path, archive: zipfile.ZipFile, members: list[dict[str, object]],
                     depth: int, budget: list[int]) -> None:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                issue(path, members, f"ZIP exceeds {MAX_ENTRIES} entry limit")
                return
            for index, entry in enumerate(entries):
                if entry.is_dir():
                    continue
                suffix = Path(entry.filename).suffix.lower()
                if suffix not in IMAGE_EXTENSIONS and suffix != ".zip":
                    continue
                chain = members + [{"name": entry.filename, "index": index}]
                if entry.flag_bits & 1:
                    issue(path, chain, "Encrypted ZIP member skipped")
                    continue
                if entry.file_size > MAX_MEMBER_BYTES:
                    issue(path, chain, f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                    continue
                if budget[0] + entry.file_size > MAX_EXPANDED_BYTES:
                    issue(path, chain, f"ZIP exceeds {MAX_EXPANDED_BYTES} byte expanded-data limit")
                    continue
                budget[0] += entry.file_size
                if suffix in IMAGE_EXTENSIONS:
                    asset(path, chain, entry.file_size, suffix, lambda: archive.open(entry))
                elif depth >= MAX_NESTING:
                    issue(path, chain, f"ZIP exceeds nesting limit of {MAX_NESTING}")
                else:
                    try:
                        with archive.open(entry) as stream:
                            nested_data = stream.read(MAX_MEMBER_BYTES + 1)
                        if len(nested_data) > MAX_MEMBER_BYTES:
                            issue(path, chain, f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                            continue
                        with zipfile.ZipFile(io.BytesIO(nested_data)) as nested:
                            scan_zip(path, nested, chain, depth + 1, budget)
                    except READ_ERRORS as error:
                        issue(path, chain, f"ZIP read: {error}")

        def walk_error(error: OSError) -> None:
            nonlocal issue_count
            db.execute("INSERT INTO issues (source_path, archive_members, message) VALUES (?, ?, ?)",
                       (str(error.filename or source), "[]", str(error)))
            issue_count += 1

        for folder, dirs, files in os.walk(source, followlinks=False, onerror=walk_error):
            folder_path = Path(folder)
            for name in list(dirs):
                directory = folder_path / name
                if folder_path == source and name in EXCLUDED_ROOTS:
                    dirs.remove(name)
                elif directory.is_symlink():
                    issue(directory, [], "Symlink directory skipped")
                    dirs.remove(name)
            dirs.sort()
            for name in sorted(files):
                path = folder_path / name
                suffix = path.suffix.lower()
                if suffix not in IMAGE_EXTENSIONS and suffix != ".zip":
                    continue
                if suffix == ".zip" and CONFLICT_DIRECTORY in path.relative_to(source).parts[:-1]:
                    continue
                if path.is_symlink():
                    issue(path, [], "Symlink file skipped")
                    continue
                try:
                    file_stat = path.stat()
                    size = file_stat.st_size
                    if suffix in IMAGE_EXTENSIONS:
                        asset(path, [], size, suffix, lambda: path.open("rb"))
                    elif size > MAX_ARCHIVE_BYTES:
                        issue(path, [], f"ZIP exceeds {MAX_ARCHIVE_BYTES} byte archive limit")
                    else:
                        with path.open("rb") as stream:
                            archive_hash = digest(stream, MAX_ARCHIVE_BYTES)
                        with zipfile.ZipFile(path) as archive:
                            scan_zip(path, archive, [], 0, [0])
                        after = path.stat()
                        if (after.st_size, after.st_mtime_ns) != (file_stat.st_size, file_stat.st_mtime_ns):
                            issue(path, [], "ZIP changed during catalog scan")
                        db.execute("INSERT INTO source_archives VALUES (?, ?, ?)",
                                   (path.relative_to(source).as_posix(), size, archive_hash))
                except READ_ERRORS as error:
                    issue(path, [], f"File read: {error}")
        db.execute("UPDATE metadata SET value = ? WHERE key = 'status'",
                   ("complete" if not issue_count else "incomplete",))
        db.execute("INSERT INTO metadata VALUES (?, ?)", ("finished_at", datetime.now(timezone.utc).isoformat()))
        db.commit()
        return asset_count, issue_count
