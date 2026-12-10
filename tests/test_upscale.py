import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from mutator.cli import main
from mutator.upscale import extrude_transparent, source_palette


class UpscaleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "corpus"
        self.work = Path(self.temp.name) / "work"
        self.root.mkdir()
        self.work.mkdir()
        self.model = self.work / "model.pth"
        self.model.write_bytes(b"test model")

    def run_cli(self, source, output):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = main(["compare-upscale", str(source), str(output), "--model", str(self.model),
                           "--source-root", str(self.root), "--work-root", str(self.work)])
        return result, stderr.getvalue()

    def test_transparent_rgb_is_extruded_without_modifying_input(self):
        image = Image.new("RGBA", (3, 1))
        image.putpixel((1, 0), (200, 30, 50, 255))
        result = extrude_transparent(image)
        self.assertEqual([result.getpixel((x, 0)) for x in range(3)], [(200, 30, 50)] * 3)
        self.assertEqual(image.getpixel((0, 0))[3], 0)

    def test_palette_constrains_colors_and_keeps_alpha(self):
        original = Image.new("RGBA", (2, 1))
        original.putpixel((0, 0), (255, 0, 0, 255))
        original.putpixel((1, 0), (0, 0, 255, 255))
        result = Image.new("RGBA", (2, 1), (250, 10, 10, 37))
        quantized = source_palette(original, result)
        self.assertEqual(quantized.getpixel((0, 0)), (255, 0, 0, 37))

    def test_comparison_outputs_and_source_are_preserved(self):
        tiles = self.root / "tiles"
        tiles.mkdir()
        image = Image.new("RGBA", (16, 16))
        image.putpixel((8, 8), (255, 0, 0, 255))
        source = tiles / "tile.png"
        image.save(source)
        original_bytes = source.read_bytes()

        def fake_inference(tile, model):
            output = Image.new("RGBA", (32, 32), (250, 10, 10, 255))
            output.putalpha(tile.getchannel("A").resize((32, 32), Image.Resampling.NEAREST))
            return output

        output = self.work / "comparison"
        with patch("mutator.upscale.load_model", return_value=object()), patch("mutator.upscale.infer_2x", side_effect=fake_inference):
            self.assertEqual(self.run_cli(tiles, output), (0, ""))
        for variant in ("nearest", "ai", "ai-source-palette"):
            with Image.open(output / variant / "tile.png") as result:
                self.assertEqual(result.size, (32, 32))
                self.assertEqual(result.getchannel("A").tobytes(),
                                 image.getchannel("A").resize((32, 32), Image.Resampling.NEAREST).tobytes())
        with Image.open(output / "ai-source-palette" / "tile.png") as result:
            self.assertEqual(result.getpixel((16, 16)), (255, 0, 0, 255))
        self.assertEqual(json.loads((output / "manifest.json").read_text())["output_scale"], 2)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertEqual(self.run_cli(tiles, output)[0], 1)

    def test_rejects_non_16x16_image_before_output(self):
        source = self.root / "sheet.png"
        Image.new("RGBA", (32, 16)).save(source)
        output = self.work / "comparison"
        result, error = self.run_cli(source, output)
        self.assertEqual(result, 1)
        self.assertIn("16x16", error)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
