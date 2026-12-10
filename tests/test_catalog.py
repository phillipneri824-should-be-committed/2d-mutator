import contextlib
import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from mutator.cli import main


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGBA", (3, 5), (1, 2, 3, 0)).save(buffer, format="PNG")
    return buffer.getvalue()


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "corpus"
        self.work = Path(self.temp.name) / "work"
        self.root.mkdir()

    def run_catalog(self, output=None):
        output = output or self.work / "catalog.sqlite"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main(["catalog", str(self.root), str(output), "--source-root", str(self.root),
                           "--work-root", str(self.work)])
        return result, stderr.getvalue()

    def test_inventory_preserves_sources_and_identifies_nested_duplicates(self):
        folder = self.root / "2D assets" / "Pack"
        folder.mkdir(parents=True)
        image = png_bytes()
        (folder / "sprite.png").write_bytes(image)
        (folder / "vector.svg").write_bytes(b'<svg width="2" height="3"/>')
        (folder / "animation.swf").write_bytes(b"sample asset")
        nested_bytes = io.BytesIO()
        with zipfile.ZipFile(nested_bytes, "w") as nested:
            nested.writestr("nested.png", image)
        archive_path = folder / "assets.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("direct.png", image)
            archive.writestr("inner.zip", nested_bytes.getvalue())
        excluded = self.root / "3D assets"
        excluded.mkdir()
        (excluded / "texture.png").write_bytes(image)
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

        result, error = self.run_catalog()
        self.assertEqual((result, error), (0, ""))
        with sqlite3.connect(self.work / "catalog.sqlite") as db:
            rows = db.execute("SELECT source_path, archive_members, pack, sha256, format, width, height, has_alpha FROM assets").fetchall()
            self.assertEqual(len(rows), 5)
            pngs = [row for row in rows if row[4] == "PNG"]
            self.assertEqual(len({row[3] for row in pngs}), 1)
            self.assertTrue(all(row[2] == "2D assets/Pack" for row in rows))
            self.assertTrue(all(row[5:] == (3, 5, 1) for row in pngs))
            self.assertTrue(any("inner.zip" in row[1] and "nested.png" in row[1] for row in rows))
            self.assertTrue(any(row[4:] == ("SWF", None, None, None) for row in rows))
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='status'").fetchone()[0], "complete")
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()})

    def test_archive_limit_reports_incomplete_without_extracting(self):
        archive_path = self.root / "assets.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("sprite.png", png_bytes())
        with patch("mutator.catalog.MAX_MEMBER_BYTES", 1):
            result, error = self.run_catalog()
        self.assertEqual(result, 1)
        self.assertIn("incomplete", error)
        with sqlite3.connect(self.work / "catalog.sqlite") as db:
            self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='status'").fetchone()[0], "incomplete")
            self.assertIn("limit", db.execute("SELECT message FROM issues").fetchone()[0])
        self.assertFalse((self.root / "sprite.png").exists())

    def test_catalog_will_not_overwrite_existing_file(self):
        self.work.mkdir()
        output = self.work / "catalog.sqlite"
        output.write_bytes(b"existing")
        result, error = self.run_catalog(output)
        self.assertEqual(result, 1)
        self.assertIn("exist", error.lower())
        self.assertEqual(output.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
