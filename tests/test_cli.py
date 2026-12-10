import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from mutator.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "source"
        self.root.mkdir()
        self.work = Path(self.temp.name) / "work"

    def image(self, name, size=(4, 2), color=(255, 0, 0, 255)):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", size, color).save(path)
        return path

    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main([str(arg) for arg in args] + [
                "--source-root", str(self.root), "--work-root", str(self.work)
            ])
        return result, stderr.getvalue()

    def test_resize_preserves_aspect_ratio_and_converts(self):
        source = self.image("source.png")
        output = self.work / "output.webp"
        result, _ = self.run_cli("resize", source, output, "--width", 8)
        self.assertEqual(result, 0)
        with Image.open(output) as image:
            self.assertEqual(image.size, (8, 4))
            self.assertEqual(image.format, "WEBP")

    def test_batch_detects_collisions_without_writing(self):
        self.image("in/a.png")
        self.image("in/a.webp")
        result, error = self.run_cli("resize", self.root / "in", self.work / "out", "--width", 8)
        self.assertEqual(result, 1)
        self.assertIn("same output filename", error)
        self.assertFalse((self.work / "out").exists())

    def test_convert_without_resizing_composites_jpeg(self):
        source = self.image("source.png", color=(255, 0, 0, 0))
        output = self.work / "output.jpg"
        result, _ = self.run_cli("resize", source, output)
        self.assertEqual(result, 0)
        with Image.open(output) as image:
            self.assertEqual(image.size, (4, 2))
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))

    def test_batch_resizes_multiple_images(self):
        self.image("in/a.png")
        self.image("in/b.webp", (2, 4))
        output = self.work / "out"
        result, _ = self.run_cli("resize", self.root / "in", output, "--height", 8, "--format", "webp")
        self.assertEqual(result, 0)
        with Image.open(output / "a.webp") as image:
            self.assertEqual(image.size, (16, 8))
        with Image.open(output / "b.webp") as image:
            self.assertEqual(image.size, (4, 8))

    def test_does_not_overwrite(self):
        source = self.image("source.png")
        original = source.read_bytes()
        self.work.mkdir()
        output = self.work / "output.png"
        output.write_bytes(b"existing")
        result, error = self.run_cli("resize", source, output, "--width", 8)
        self.assertEqual(result, 1)
        self.assertIn("already exists", error)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(output.read_bytes(), b"existing")

    def test_refuses_output_inside_corpus(self):
        source = self.image("source.png")
        result, error = self.run_cli("resize", source, self.root / "new.png", "--width", 8)
        self.assertEqual(result, 1)
        self.assertIn("working root", error)
        self.assertFalse((self.root / "new.png").exists())

    def test_refuses_symlink_output_into_corpus(self):
        source = self.image("source.png")
        self.work.mkdir()
        (self.work / "link").symlink_to(self.root, target_is_directory=True)
        result, error = self.run_cli("resize", source, self.work / "link" / "new.png")
        self.assertEqual(result, 1)
        self.assertIn("working root", error)
        self.assertFalse((self.root / "new.png").exists())

    def test_refuses_overlapping_roots(self):
        source = self.image("source.png")
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main(["resize", str(source), str(self.root / "work" / "new.png"),
                           "--source-root", str(self.root), "--work-root", str(self.root / "work")])
        self.assertEqual(result, 1)
        self.assertIn("non-overlapping", stderr.getvalue())
        self.assertFalse((self.root / "work").exists())

    def test_spritesheet_orders_and_centers_frames(self):
        self.image("frames/02.png", (2, 2), (0, 0, 255, 255))
        self.image("frames/01.png", (4, 4), (255, 0, 0, 255))
        output = self.work / "sheet.png"
        result, _ = self.run_cli("spritesheet", self.root / "frames", output, "--columns", 2)
        self.assertEqual(result, 0)
        with Image.open(output) as image:
            self.assertEqual(image.size, (8, 4))
            self.assertEqual(image.getpixel((0, 0)), (255, 0, 0, 255))
            self.assertEqual(image.getpixel((5, 1)), (0, 0, 255, 255))
            self.assertEqual(image.getpixel((4, 0))[3], 0)

    def test_animation_has_looping_transparent_moving_frames(self):
        source = self.image("sprite.png", (4, 4))
        output = self.work / "animation.png"
        result, _ = self.run_cli("animate", source, output, "--frames", 4, "--amount", 2)
        self.assertEqual(result, 0)
        with Image.open(output) as image:
            self.assertEqual(image.n_frames, 4)
            self.assertEqual(image.info["loop"], 0)
            self.assertEqual(image.info["duration"], 100)
            first = image.convert("RGBA")
            image.seek(1)
            second = image.convert("RGBA")
            self.assertNotEqual(first.tobytes(), second.tobytes())
            self.assertEqual(first.getpixel((0, 0))[3], 0)

    def test_invalid_animation_arguments_fail_without_output(self):
        source = self.image("sprite.png")
        output = self.work / "animation.png"
        result, error = self.run_cli("animate", source, output, "--frames", 1)
        self.assertEqual(result, 1)
        self.assertIn("at least two", error)
        self.assertFalse(output.exists())

    def test_sway_and_spin_animate(self):
        source = self.image("sprite.png", (8, 2))
        for motion in ("sway", "spin"):
            with self.subTest(motion=motion):
                output = self.work / f"{motion}.png"
                result, _ = self.run_cli("animate", source, output, "--motion", motion, "--frames", 4)
                self.assertEqual(result, 0)
                with Image.open(output) as image:
                    first = image.convert("RGBA")
                    image.seek(1)
                    self.assertNotEqual(first.tobytes(), image.convert("RGBA").tobytes())


if __name__ == "__main__":
    unittest.main()
