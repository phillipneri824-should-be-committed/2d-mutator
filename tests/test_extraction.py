import contextlib
import io
import sqlite3
import stat
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from PIL import Image

from mutator.cli import main


def image_bytes(color="red"):
    buffer = io.BytesIO()
    Image.new("RGBA", (2, 3), color).save(buffer, format="PNG")
    return buffer.getvalue()


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "corpus"
        self.work = Path(self.temp.name) / "work"
        self.root.mkdir()
        self.archive = self.root / "2D assets" / "Pack" / "assets.zip"
        self.archive.parent.mkdir(parents=True)

    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main([str(arg) for arg in args] + [
                "--source-root", str(self.root), "--work-root", str(self.work)
            ])
        return result, stderr.getvalue()

    def build_catalog(self):
        self.assertEqual(self.run_cli("catalog", self.root, self.work / "base.sqlite")[0], 0)

    def extract(self):
        return self.run_cli("extract-archives", self.root, self.work / "extracted",
                            "--catalog", self.work / "base.sqlite",
                            "--updated-catalog", self.work / "updated.sqlite")

    def place(self):
        return self.run_cli("place-extractions", self.root, self.work / "placed.sqlite",
                            "--catalog", self.work / "updated.sqlite", "--allow-source-writes")

    def test_extracts_all_files_and_nested_zip_with_catalog_links(self):
        nested_bytes = io.BytesIO()
        with zipfile.ZipFile(nested_bytes, "w") as nested:
            nested.writestr("nested.png", image_bytes())
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("sprites/frame.png", image_bytes())
            archive.writestr("license.txt", "license")
            archive.writestr("nested.zip", nested_bytes.getvalue())
        excluded = self.root / "Audio"
        excluded.mkdir()
        with zipfile.ZipFile(excluded / "sounds.zip", "w") as archive:
            archive.writestr("sound.txt", "sound")
        original_zip = self.archive.read_bytes()
        self.build_catalog()
        base_bytes = (self.work / "base.sqlite").read_bytes()
        self.assertEqual(self.extract(), (0, ""))
        with sqlite3.connect(self.work / "updated.sqlite") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extraction_archives").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extracted_files").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extracted_files WHERE asset_id IS NOT NULL").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='extraction_status'").fetchone()[0], "complete")
            files = db.execute("SELECT output_path, size_bytes FROM extracted_files").fetchall()
            self.assertTrue(all((self.work / "extracted" / path).stat().st_size == size for path, size in files))
        self.assertEqual(self.archive.read_bytes(), original_zip)
        self.assertEqual((self.work / "base.sqlite").read_bytes(), base_bytes)

    def test_unsafe_paths_and_symlinks_are_reported_not_extracted(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("../escape.txt", "bad")
            archive.writestr("C:/escape.txt", "bad")
            link = zipfile.ZipInfo("link")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "../escape.txt")
            archive.writestr("good.txt", "good")
        self.build_catalog()
        result, error = self.extract()
        self.assertEqual(result, 1)
        self.assertIn("incomplete", error)
        self.assertFalse((self.work / "escape.txt").exists())
        with sqlite3.connect(self.work / "updated.sqlite") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extraction_issues").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extracted_files").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='extraction_status'").fetchone()[0], "incomplete")

    def test_changed_archive_image_does_not_link_to_stale_catalog_asset(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("sprite.png", image_bytes("red"))
        self.build_catalog()
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("sprite.png", image_bytes("blue"))
        result, error = self.extract()
        self.assertEqual(result, 1)
        self.assertIn("incomplete", error)
        with sqlite3.connect(self.work / "updated.sqlite") as db:
            self.assertIsNone(db.execute("SELECT asset_id FROM extracted_files").fetchone()[0])
            self.assertIn("differs", db.execute("SELECT message FROM extraction_issues").fetchone()[0])

    def test_rejects_existing_output_before_overwriting(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("a.txt", "a")
        self.build_catalog()
        (self.work / "extracted").mkdir()
        self.assertEqual(self.extract()[0], 1)
        self.assertFalse((self.work / "updated.sqlite").exists())

    def test_duplicate_member_name_never_overwrites(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("same.txt", "first")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr("same.txt", "second")
        self.build_catalog()
        self.assertEqual(self.extract()[0], 1)
        with sqlite3.connect(self.work / "updated.sqlite") as db:
            path = db.execute("SELECT output_path FROM extracted_files").fetchone()[0]
            self.assertEqual((self.work / "extracted" / path).read_text(), "first")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM extraction_issues").fetchone()[0], 1)

    def test_places_nested_files_without_overwriting_existing_files(self):
        nested_bytes = io.BytesIO()
        with zipfile.ZipFile(nested_bytes, "w") as nested:
            nested.writestr("art/new.png", image_bytes())
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("sub/nested.zip", nested_bytes.getvalue())
            archive.writestr("same.txt", "same")
            archive.writestr("conflict.txt", "archive")
        (self.archive.parent / "same.txt").write_text("same")
        (self.archive.parent / "conflict.txt").write_text("original")
        original_zip = self.archive.read_bytes()
        self.build_catalog()
        self.assertEqual(self.extract()[0], 0)
        old_catalog = (self.work / "updated.sqlite").read_bytes()
        result, error = self.place()
        self.assertEqual(result, 1)
        self.assertIn("skipped", error)
        self.assertEqual((self.archive.parent / "sub/art/new.png").read_bytes(), image_bytes())
        self.assertEqual((self.archive.parent / "conflict.txt").read_text(), "original")
        self.assertEqual(self.archive.read_bytes(), original_zip)
        self.assertEqual((self.work / "updated.sqlite").read_bytes(), old_catalog)
        with sqlite3.connect(self.work / "placed.sqlite") as db:
            statuses = dict(db.execute("SELECT status, COUNT(*) FROM placement_files GROUP BY status"))
            self.assertEqual(statuses, {"collision_different": 1, "created": 2, "existing_identical": 1})
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='placement_status'").fetchone()[0], "incomplete")

    def test_placement_refuses_symlink_directories(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("link/new.txt", "new")
        self.build_catalog()
        self.assertEqual(self.extract()[0], 0)
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (self.archive.parent / "link").symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.place()[0], 1)
        self.assertFalse((outside / "new.txt").exists())
        with sqlite3.connect(self.work / "placed.sqlite") as db:
            self.assertIn("Symlink", db.execute("SELECT message FROM placement_files").fetchone()[0])

    def test_placement_requires_explicit_source_write_flag(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
            self.run_cli("place-extractions", self.root, self.work / "placed.sqlite",
                         "--catalog", self.work / "updated.sqlite")
        self.assertEqual(result.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
