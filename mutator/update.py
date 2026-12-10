from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .catalog import (
    CONFLICT_DIRECTORY,
    IMAGE_EXTENSIONS,
    MAX_ARCHIVE_BYTES,
    MAX_ENTRIES,
    MAX_EXPANDED_BYTES,
    MAX_MEMBER_BYTES,
    MAX_NESTING,
    READ_ERRORS,
    build_catalog,
    digest,
    image_metadata,
)
from .extraction import safe_member_path
from .placement import ensure_safe_parents, file_hash, placement_path


def update_corpus(source: Path, output: Path) -> tuple[int, int, int, int]:
    source = source.resolve()
    _, catalog_issues = build_catalog(source, output)
    if catalog_issues:
        raise ValueError(f"Catalog scan has {catalog_issues} issues; inspect the issues table before updating")

    created = existing = conflicts = issues = 0
    with sqlite3.connect(output) as db:
        db.executescript("""
            CREATE INDEX assets_origin ON assets (source_path, archive_members);
            CREATE TABLE materialized_files (
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                materialized_path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                disposition TEXT NOT NULL,
                archive_asset_id INTEGER REFERENCES assets(id),
                filesystem_asset_id INTEGER REFERENCES assets(id),
                PRIMARY KEY (source_path, archive_members)
            );
            CREATE TABLE update_issues (
                id INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                message TEXT NOT NULL
            );
        """)
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("update_status", "in_progress"),
            ("update_started_at", datetime.now(timezone.utc).isoformat()),
        ])
        db.commit()

        def encoded(members: list[dict[str, object]]) -> str:
            return json.dumps(members, ensure_ascii=False)

        def issue(origin: str, members: list[dict[str, object]], message: str) -> None:
            nonlocal issues
            db.execute("INSERT INTO update_issues (source_path, archive_members, message) VALUES (?, ?, ?)",
                       (origin, encoded(members), message))
            issues += 1

        def existing_file(path: Path, sha256: str, size: int) -> bool:
            ensure_safe_parents(source, path)
            if path.is_symlink():
                raise ValueError(f"Existing destination is a symlink: {path}")
            if path.exists():
                if not path.is_file():
                    raise ValueError(f"Existing destination is not a file: {path}")
                return path.stat().st_size == size and file_hash(path) == sha256
            return False

        def filesystem_asset(path: Path, sha256: str, size: int, archive_asset: tuple | None,
                             origin: str, members: list[dict[str, object]]) -> int | None:
            if path.suffix.lower() not in IMAGE_EXTENSIONS:
                return None
            relative = path.relative_to(source).as_posix()
            row = db.execute("SELECT id, sha256 FROM assets WHERE source_path = ? AND archive_members = '[]'",
                             (relative,)).fetchone()
            if row:
                if row[1] != sha256:
                    raise ValueError(f"Filesystem asset changed since catalog scan: {relative}")
                return row[0]
            if archive_asset:
                properties = archive_asset[2:]
            else:
                with path.open("rb") as stream:
                    properties = image_metadata(stream, path.suffix.lower())
            parts = Path(origin).parts
            pack = "/".join(parts[:2]) if len(parts) >= 3 else parts[0]
            cursor = db.execute(
                "INSERT INTO assets (source_path, archive_members, pack, size_bytes, sha256, format, width, height, mode, has_alpha) VALUES (?, '[]', ?, ?, ?, ?, ?, ?, ?, ?)",
                (relative, pack, size, sha256, *properties),
            )
            return cursor.lastrowid

        def process_archive(archive: zipfile.ZipFile, origin: str, members: list[dict[str, object]],
                            depth: int, budget: list[int]) -> None:
            nonlocal created, existing, conflicts
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                issue(origin, members, f"ZIP exceeds {MAX_ENTRIES} entry limit")
                return
            for index, entry in enumerate(entries):
                chain = members + [{"name": entry.filename, "index": index}]
                try:
                    if stat.S_ISLNK(entry.external_attr >> 16):
                        raise ValueError("ZIP symlink skipped")
                    relative = safe_member_path(entry.filename, entry.is_dir())
                    placement_chain = chain[:-1] + [{"name": relative.as_posix()}]
                    desired = placement_path(source, origin, placement_chain)
                    if entry.is_dir():
                        ensure_safe_parents(source, desired)
                        if desired.is_symlink():
                            raise ValueError(f"Directory destination is a symlink: {desired}")
                        desired.mkdir(exist_ok=True)
                        continue
                    if entry.flag_bits & 1:
                        raise ValueError("Encrypted ZIP member skipped")
                    if entry.file_size > MAX_MEMBER_BYTES:
                        raise ValueError(f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                    if budget[0] + entry.file_size > MAX_EXPANDED_BYTES:
                        raise ValueError(f"ZIP exceeds {MAX_EXPANDED_BYTES} byte expanded-data limit")
                    budget[0] += entry.file_size
                    with archive.open(entry) as stream:
                        sha256 = digest(stream)
                    asset = db.execute(
                        "SELECT id, sha256, format, width, height, mode, has_alpha FROM assets WHERE source_path = ? AND archive_members = ?",
                        (origin, encoded(chain)),
                    ).fetchone()
                    if asset and asset[1] != sha256:
                        raise ValueError("Archive member changed since catalog scan")
                    match = existing_file(desired, sha256, entry.file_size)
                    target = desired
                    if desired.exists() and not match:
                        identifier = hashlib.sha256(
                            json.dumps([origin, chain, sha256], ensure_ascii=False).encode("utf-8")
                        ).hexdigest()
                        target = source / CONFLICT_DIRECTORY / identifier / desired.name
                        match = existing_file(target, sha256, entry.file_size)
                        if target.exists() and not match:
                            raise ValueError(f"Conflict destination already contains different data: {target}")
                        conflicts += 1
                    if match:
                        disposition = "conflict_existing" if target != desired else "existing"
                        existing += 1
                    else:
                        written = 0
                        hasher = hashlib.sha256()
                        with archive.open(entry) as reader, target.open("xb") as writer:
                            while chunk := reader.read(1024 * 1024):
                                written += len(chunk)
                                if written > MAX_MEMBER_BYTES:
                                    raise ValueError(f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                                hasher.update(chunk)
                                writer.write(chunk)
                        if written != entry.file_size or hasher.hexdigest() != sha256:
                            raise ValueError(f"Archive member changed while writing; output may be incomplete: {target}")
                        disposition = "conflict_created" if target != desired else "created"
                        created += 1
                    asset_id = filesystem_asset(target, sha256, entry.file_size, asset, origin, chain)
                    db.execute(
                        "INSERT INTO materialized_files VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (origin, encoded(chain), target.relative_to(source).as_posix(), entry.file_size, sha256,
                         disposition, asset[0] if asset else None, asset_id),
                    )
                    if Path(entry.filename).suffix.lower() == ".zip":
                        if depth >= MAX_NESTING:
                            raise ValueError(f"ZIP exceeds nesting limit of {MAX_NESTING}")
                        with archive.open(entry) as stream:
                            nested_data = stream.read(MAX_MEMBER_BYTES + 1)
                        if len(nested_data) > MAX_MEMBER_BYTES:
                            raise ValueError(f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                        with zipfile.ZipFile(io.BytesIO(nested_data)) as nested:
                            process_archive(nested, origin, chain, depth + 1, budget)
                except READ_ERRORS as error:
                    issue(origin, chain, str(error))

        archives = db.execute("SELECT source_path, sha256 FROM source_archives ORDER BY source_path").fetchall()
        for origin, expected in archives:
            path = source / origin
            try:
                with path.open("rb") as stream:
                    if digest(stream, MAX_ARCHIVE_BYTES) != expected:
                        raise ValueError("ZIP changed since catalog scan")
                with zipfile.ZipFile(path) as archive:
                    process_archive(archive, origin, [], 0, [0])
                with path.open("rb") as stream:
                    if digest(stream, MAX_ARCHIVE_BYTES) != expected:
                        raise ValueError("ZIP changed during update")
            except READ_ERRORS as error:
                issue(origin, [], str(error))
        db.execute("UPDATE metadata SET value = ? WHERE key = 'update_status'",
                   ("complete" if not issues else "incomplete",))
        db.execute("INSERT INTO metadata VALUES (?, ?)", ("update_finished_at", datetime.now(timezone.utc).isoformat()))
        db.commit()
    return created, existing, conflicts, issues
