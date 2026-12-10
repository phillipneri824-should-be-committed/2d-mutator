import contextlib
import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from mutator.catalog import build_catalog
from mutator.cli import main


def png(color):
    buffer = io.BytesIO()
    Image.new("RGBA", (3, 3), color).save(buffer, format="PNG")
    return buffer.getvalue()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "corpus"
        self.source.mkdir()
        self.work = Path(self.temp.name) / "work"
        self.pack = self.source / "2D assets" / "Pack"
        self.pack.mkdir(parents=True)

    def update(self, name):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main(["update-corpus", str(self.source), str(self.work / name),
                           "--source-root", str(self.source), "--work-root", str(self.work),
                           "--allow-source-writes"])
        return result, stderr.getvalue()

    def test_update_preserves_conflicts_and_is_repeatable(self):
        nested_bytes = io.BytesIO()
        with zipfile.ZipFile(nested_bytes, "w") as nested:
            nested.writestr("nested.png", png("green"))
        archive_path = self.pack / "assets.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("frames/", "")
            archive.writestr("frames/a.png", png("red"))
            archive.writestr("conflict.png", png("red"))
            archive.writestr("sub/nested.zip", nested_bytes.getvalue())
        (self.pack / "conflict.png").write_bytes(png("blue"))
        zip_before = archive_path.read_bytes()

        self.assertEqual(self.update("v1.sqlite"), (0, ""))
        self.assertEqual((self.pack / "conflict.png").read_bytes(), png("blue"))
        self.assertEqual((self.pack / "frames/a.png").read_bytes(), png("red"))
        self.assertEqual((self.pack / "sub/nested.png").read_bytes(), png("green"))
        self.assertEqual(archive_path.read_bytes(), zip_before)
        with sqlite3.connect(self.work / "v1.sqlite") as db:
            conflict = db.execute("SELECT materialized_path, disposition FROM materialized_files WHERE disposition='conflict_created'").fetchone()
            self.assertIsNotNone(conflict)
            self.assertEqual((self.source / conflict[0]).read_bytes(), png("red"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM materialized_files WHERE filesystem_asset_id IS NOT NULL AND archive_asset_id IS NOT NULL").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='update_status'").fetchone()[0], "complete")

        self.assertEqual(self.update("v2.sqlite"), (0, ""))
        with sqlite3.connect(self.work / "v2.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM materialized_files WHERE disposition='conflict_existing'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='update_status'").fetchone()[0], "complete")
        archive_path.unlink()
        self.assertEqual(self.update("v3.sqlite")[0], 0)
        with sqlite3.connect(self.work / "v3.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM assets WHERE source_path = ? AND archive_members = '[]'", (conflict[0],)).fetchone()[0], 1)

    def test_unsafe_members_are_reported_without_writes_outside_corpus(self):
        with zipfile.ZipFile(self.pack / "assets.zip", "w") as archive:
            archive.writestr("../outside.txt", "bad")
            archive.writestr("safe.txt", "good")
        result, error = self.update("v1.sqlite")
        self.assertEqual(result, 1)
        self.assertIn("incomplete", error)
        self.assertFalse((self.source / "2D assets" / "outside.txt").exists())
        self.assertEqual((self.pack / "safe.txt").read_text(), "good")
        with sqlite3.connect(self.work / "v1.sqlite") as db:
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='update_status'").fetchone()[0], "incomplete")
            self.assertIn("Unsafe", db.execute("SELECT message FROM update_issues").fetchone()[0])

    def test_archive_changed_after_scan_is_not_extracted(self):
        archive_path = self.pack / "assets.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("original.txt", "original")

        def mutate_after_catalog(source, output):
            result = build_catalog(source, output)
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("new.txt", "new")
            return result

        with patch("mutator.update.build_catalog", side_effect=mutate_after_catalog):
            result, _ = self.update("v1.sqlite")
        self.assertEqual(result, 1)
        self.assertFalse((self.pack / "new.txt").exists())
        with sqlite3.connect(self.work / "v1.sqlite") as db:
            self.assertIn("changed", db.execute("SELECT message FROM update_issues").fetchone()[0])

    def test_fresh_output_catalog_is_required(self):
        with zipfile.ZipFile(self.pack / "assets.zip", "w") as archive:
            archive.writestr("asset.txt", "one")
        self.assertEqual(self.update("v1.sqlite")[0], 0)
        original_catalog = (self.work / "v1.sqlite").read_bytes()
        self.assertEqual(self.update("v1.sqlite")[0], 1)
        self.assertEqual((self.work / "v1.sqlite").read_bytes(), original_catalog)

    def test_conflict_versions_are_preserved_when_archive_changes(self):
        archive_path = self.pack / "assets.zip"
        (self.pack / "item.png").write_bytes(png("blue"))
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("item.png", png("red"))
        self.assertEqual(self.update("v1.sqlite")[0], 0)
        with sqlite3.connect(self.work / "v1.sqlite") as db:
            first = db.execute("SELECT materialized_path FROM materialized_files").fetchone()[0]
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("item.png", png("green"))
        self.assertEqual(self.update("v2.sqlite")[0], 0)
        with sqlite3.connect(self.work / "v2.sqlite") as db:
            second = db.execute("SELECT materialized_path FROM materialized_files").fetchone()[0]
            self.assertEqual(db.execute("SELECT count(*) FROM assets WHERE source_path = ? AND archive_members = '[]'", (first,)).fetchone()[0], 1)
        self.assertNotEqual(first, second)
        self.assertEqual((self.source / first).read_bytes(), png("red"))
        self.assertEqual((self.source / second).read_bytes(), png("green"))
        self.assertEqual((self.pack / "item.png").read_bytes(), png("blue"))

    def test_member_size_limit_is_reported(self):
        with zipfile.ZipFile(self.pack / "assets.zip", "w") as archive:
            archive.writestr("asset.txt", "too large")
        with patch("mutator.update.MAX_MEMBER_BYTES", 1):
            self.assertEqual(self.update("v1.sqlite")[0], 1)
        self.assertFalse((self.pack / "asset.txt").exists())
        with sqlite3.connect(self.work / "v1.sqlite") as db:
            self.assertIn("limit", db.execute("SELECT message FROM update_issues").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
