from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .catalog import (
    CONFLICT_DIRECTORY,
    EXCLUDED_ROOTS,
    IMAGE_EXTENSIONS,
    MAX_ARCHIVE_BYTES,
    MAX_ENTRIES,
    MAX_EXPANDED_BYTES,
    MAX_MEMBER_BYTES,
    MAX_NESTING,
    READ_ERRORS,
    image_metadata,
)

WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
}


def safe_member_path(name: str, directory: bool) -> Path:
    if directory and name.endswith("/"):
        name = name[:-1]
    parts = name.split("/")
    if not name or "\\" in name or any(
        not part or part in (".", "..") or part.endswith((" ", "."))
        or part.split(".")[0].upper() in WINDOWS_RESERVED
        or any(ord(char) < 32 or char in '<>:"|?*' for char in part)
        for part in parts
    ):
        raise ValueError(f"Unsafe or nonportable ZIP member path: {name!r}")
    return Path(*parts)


def extract_archives(source: Path, destination: Path, base_catalog: Path,
                     updated_catalog: Path) -> tuple[int, int, int]:
    source = source.resolve()
    destination = destination.resolve()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Extraction directory already exists: {destination}")
    if updated_catalog.exists() or updated_catalog.is_symlink():
        raise FileExistsError(f"Updated catalog already exists: {updated_catalog}")
    with sqlite3.connect(base_catalog.resolve().as_uri() + "?mode=ro", uri=True) as original:
        metadata = dict(original.execute("SELECT key, value FROM metadata"))
        if metadata.get("source_root") != str(source) or metadata.get("status") != "complete":
            raise ValueError("Base catalog must be complete and match the source root")
        if "extraction_status" in metadata:
            raise ValueError("Base catalog already contains an extraction run")
        updated_catalog.parent.mkdir(parents=True, exist_ok=True)
        with updated_catalog.open("xb"):
            pass
        with sqlite3.connect(updated_catalog) as copy:
            original.backup(copy)

    destination.mkdir(parents=True, exist_ok=False)
    with sqlite3.connect(updated_catalog) as db:
        db.executescript("""
            CREATE INDEX assets_origin ON assets (source_path, archive_members);
            CREATE TABLE extraction_archives (
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                output_directory TEXT NOT NULL,
                status TEXT NOT NULL,
                PRIMARY KEY (source_path, archive_members)
            );
            CREATE TABLE extracted_files (
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                output_path TEXT NOT NULL UNIQUE,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                asset_id INTEGER REFERENCES assets(id),
                PRIMARY KEY (source_path, archive_members)
            );
            CREATE TABLE extraction_issues (
                id INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                message TEXT NOT NULL
            );
        """)
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("extraction_status", "in_progress"),
            ("extraction_root", str(destination)),
            ("extraction_base_catalog", str(base_catalog.resolve())),
            ("extraction_started_at", datetime.now(timezone.utc).isoformat()),
        ])
        db.commit()
        archive_count = file_count = issue_count = 0

        def encoded(members: list[dict[str, object]]) -> str:
            return json.dumps(members, ensure_ascii=False)

        def issue(source_path: str, members: list[dict[str, object]], message: str) -> None:
            nonlocal issue_count
            db.execute("INSERT INTO extraction_issues (source_path, archive_members, message) VALUES (?, ?, ?)",
                       (source_path, encoded(members), message))
            issue_count += 1

        def scan_archive(archive_path: Path, source_path: str, members: list[dict[str, object]],
                         depth: int, budget: list[int]) -> None:
            nonlocal archive_count, file_count
            archive_id = hashlib.sha256(json.dumps([source_path, members], ensure_ascii=False).encode("utf-8")).hexdigest()
            archive_dir = destination / archive_id
            start_issues = issue_count
            try:
                with zipfile.ZipFile(archive_path) as archive:
                    entries = archive.infolist()
                    if len(entries) > MAX_ENTRIES:
                        raise ValueError(f"ZIP exceeds {MAX_ENTRIES} entry limit")
                    archive_dir.mkdir(exist_ok=False)
                    archive_count += 1
                    for index, entry in enumerate(entries):
                        chain = members + [{"name": entry.filename, "index": index}]
                        try:
                            if stat.S_ISLNK(entry.external_attr >> 16):
                                raise ValueError("ZIP symlink skipped")
                            relative = safe_member_path(entry.filename, entry.is_dir())
                            target = archive_dir / relative
                            if entry.is_dir():
                                target.mkdir(parents=True, exist_ok=True)
                                continue
                            if entry.flag_bits & 1:
                                raise ValueError("Encrypted ZIP member skipped")
                            if entry.file_size > MAX_MEMBER_BYTES:
                                raise ValueError(f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                            if budget[0] + entry.file_size > MAX_EXPANDED_BYTES:
                                raise ValueError(f"ZIP exceeds {MAX_EXPANDED_BYTES} byte expanded-data limit")
                            budget[0] += entry.file_size
                            target.parent.mkdir(parents=True, exist_ok=True)
                            hasher = hashlib.sha256()
                            written = 0
                            with archive.open(entry) as reader, target.open("xb") as writer:
                                try:
                                    while chunk := reader.read(1024 * 1024):
                                        written += len(chunk)
                                        if written > MAX_MEMBER_BYTES:
                                            raise ValueError(f"ZIP member exceeds {MAX_MEMBER_BYTES} byte limit")
                                        hasher.update(chunk)
                                        writer.write(chunk)
                                    if written != entry.file_size:
                                        raise ValueError("ZIP member size does not match its directory entry")
                                except READ_ERRORS:
                                    writer.close()
                                    target.unlink()
                                    raise
                            sha256 = hasher.hexdigest()
                            asset_id = None
                            suffix = target.suffix.lower()
                            if suffix in IMAGE_EXTENSIONS:
                                existing = db.execute(
                                    "SELECT id, sha256 FROM assets WHERE source_path = ? AND archive_members = ?",
                                    (source_path, encoded(chain)),
                                ).fetchone()
                                if existing:
                                    if existing[1] != sha256:
                                        issue(source_path, chain, "Extracted content differs from base catalog")
                                    else:
                                        asset_id = existing[0]
                                else:
                                    try:
                                        with target.open("rb") as stream:
                                            properties = image_metadata(stream, suffix)
                                    except READ_ERRORS as error:
                                        issue(source_path, chain, f"Image metadata: {error}")
                                        properties = (None, None, None, None, None)
                                    parts = Path(source_path).parts
                                    pack = "/".join(parts[:2]) if len(parts) >= 3 else parts[0]
                                    cursor = db.execute(
                                        "INSERT INTO assets (source_path, archive_members, pack, size_bytes, sha256, format, width, height, mode, has_alpha) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                        (source_path, encoded(chain), pack, written, sha256, *properties),
                                    )
                                    asset_id = cursor.lastrowid
                            db.execute(
                                "INSERT INTO extracted_files (source_path, archive_members, output_path, size_bytes, sha256, asset_id) VALUES (?, ?, ?, ?, ?, ?)",
                                (source_path, encoded(chain), target.relative_to(destination).as_posix(), written, sha256, asset_id),
                            )
                            file_count += 1
                            if suffix == ".zip":
                                if depth >= MAX_NESTING:
                                    issue(source_path, chain, f"ZIP exceeds nesting limit of {MAX_NESTING}")
                                else:
                                    scan_archive(target, source_path, chain, depth + 1, budget)
                        except READ_ERRORS as error:
                            issue(source_path, chain, str(error))
                db.execute(
                    "INSERT INTO extraction_archives VALUES (?, ?, ?, ?)",
                    (source_path, encoded(members), archive_dir.relative_to(destination).as_posix(),
                     "complete" if issue_count == start_issues else "incomplete"),
                )
            except READ_ERRORS as error:
                issue(source_path, members, f"ZIP read: {error}")

        def walk_error(error: OSError) -> None:
            issue(str(error.filename or source), [], str(error))

        for folder, dirs, files in os.walk(source, followlinks=False, onerror=walk_error):
            folder_path = Path(folder)
            for name in list(dirs):
                path = folder_path / name
                if (folder_path == source and name in EXCLUDED_ROOTS) or name == CONFLICT_DIRECTORY:
                    dirs.remove(name)
                elif path.is_symlink():
                    issue(path.relative_to(source).as_posix(), [], "Symlink directory skipped")
                    dirs.remove(name)
            dirs.sort()
            for name in sorted(files):
                path = folder_path / name
                if path.suffix.lower() != ".zip":
                    continue
                relative = path.relative_to(source).as_posix()
                try:
                    if path.is_symlink():
                        issue(relative, [], "Symlink ZIP skipped")
                    elif path.stat().st_size > MAX_ARCHIVE_BYTES:
                        issue(relative, [], f"ZIP exceeds {MAX_ARCHIVE_BYTES} byte archive limit")
                    else:
                        scan_archive(path, relative, [], 0, [0])
                except READ_ERRORS as error:
                    issue(relative, [], str(error))
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("extraction_finished_at", datetime.now(timezone.utc).isoformat()),
        ])
        db.execute("UPDATE metadata SET value = ? WHERE key = 'extraction_status'",
                   ("complete" if not issue_count else "incomplete",))
        db.commit()
        return archive_count, file_count, issue_count
