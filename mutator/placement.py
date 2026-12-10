from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .extraction import safe_member_path


def file_hash(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def placement_path(source: Path, source_path: str, members: list[dict[str, object]]) -> Path:
    archive_path = Path(source_path)
    if archive_path.is_absolute() or not archive_path.parts or ".." in archive_path.parts or not members:
        raise ValueError("Invalid archive origin")
    parent = source / archive_path.parent
    for member in members[:-1]:
        parent = (parent / safe_member_path(str(member["name"]), False)).parent
    return parent / safe_member_path(str(members[-1]["name"]), False)


def ensure_safe_parents(root: Path, target: Path) -> None:
    relative = target.relative_to(root)
    parent = root
    for part in relative.parts[:-1]:
        parent = parent / part
        if parent.is_symlink():
            raise ValueError(f"Symlink directory in placement path: {parent}")
        parent.mkdir(exist_ok=True)
        if not parent.is_dir():
            raise ValueError(f"Placement parent is not a directory: {parent}")


def place_extractions(source: Path, work: Path, catalog: Path, output: Path) -> tuple[int, int, int, int]:
    source = source.resolve()
    work = work.resolve()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Updated catalog already exists: {output}")
    with sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True) as original:
        metadata = dict(original.execute("SELECT key, value FROM metadata"))
        if metadata.get("source_root") != str(source) or metadata.get("extraction_status") != "complete":
            raise ValueError("Catalog must contain a complete extraction for this source root")
        if "placement_status" in metadata:
            raise ValueError("Catalog already contains a placement run")
        extraction_root = Path(metadata["extraction_root"]).resolve()
        if not extraction_root.is_relative_to(work) or not extraction_root.is_dir():
            raise ValueError("Extraction root must be a directory inside the working root")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb"):
            pass
        with sqlite3.connect(output) as copy:
            original.backup(copy)

    created = identical = conflicts = issues = 0
    with sqlite3.connect(output) as db:
        db.executescript("""
            CREATE TABLE placement_files (
                source_path TEXT NOT NULL,
                archive_members TEXT NOT NULL,
                placement_path TEXT,
                status TEXT NOT NULL,
                message TEXT,
                PRIMARY KEY (source_path, archive_members),
                FOREIGN KEY (source_path, archive_members) REFERENCES extracted_files(source_path, archive_members)
            );
        """)
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("placement_status", "in_progress"),
            ("placement_base_catalog", str(catalog.resolve())),
            ("placement_started_at", datetime.now(timezone.utc).isoformat()),
        ])
        db.commit()
        rows = db.execute(
            "SELECT source_path, archive_members, output_path, sha256 FROM extracted_files ORDER BY source_path, archive_members"
        ).fetchall()
        for origin, chain, extracted_path, expected in rows:
            relative = None
            message = None
            try:
                target = placement_path(source, origin, json.loads(chain))
                relative = target.relative_to(source).as_posix()
                extracted = (extraction_root / extracted_path).resolve()
                if not extracted.is_relative_to(extraction_root) or not extracted.is_file():
                    raise ValueError("Extracted file is missing or outside the extraction root")
                if file_hash(extracted) != expected:
                    raise ValueError("Extracted file does not match its catalog hash")
                ensure_safe_parents(source, target)
                if target.is_symlink():
                    raise ValueError("Existing destination is a symlink")
                if target.exists():
                    if not target.is_file():
                        raise ValueError("Existing destination is not a file")
                    if file_hash(target) == expected:
                        status = "existing_identical"
                        identical += 1
                    else:
                        status = "collision_different"
                        message = "Existing destination differs; not overwritten"
                        conflicts += 1
                else:
                    hasher = hashlib.sha256()
                    with extracted.open("rb") as reader, target.open("xb") as writer:
                        while chunk := reader.read(1024 * 1024):
                            hasher.update(chunk)
                            writer.write(chunk)
                    if hasher.hexdigest() != expected:
                        raise ValueError("Extracted file changed during placement; new output may be incomplete")
                    status = "created"
                    created += 1
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
                status = "error"
                message = str(error)
                issues += 1
            db.execute("INSERT INTO placement_files VALUES (?, ?, ?, ?, ?)",
                       (origin, chain, relative, status, message))
        db.execute("UPDATE metadata SET value = ? WHERE key = 'placement_status'",
                   ("complete" if not conflicts and not issues else "incomplete",))
        db.execute("INSERT INTO metadata VALUES (?, ?)",
                   ("placement_finished_at", datetime.now(timezone.utc).isoformat()))
        db.commit()
    return created, identical, conflicts, issues
