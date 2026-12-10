from __future__ import annotations

import hashlib
import io
import json
import pickle
from pathlib import Path

from PIL import Image, ImageOps

from .images import image_files


def file_hash(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def extrude_transparent(image: Image.Image) -> Image.Image:
    pixels = image.load()
    visible = [(x, y, pixels[x, y][:3]) for y in range(image.height) for x in range(image.width)
               if pixels[x, y][3] > 0]
    rgb = Image.new("RGB", image.size)
    if not visible:
        return rgb
    result = rgb.load()
    for y in range(image.height):
        for x in range(image.width):
            color = pixels[x, y]
            if color[3]:
                result[x, y] = color[:3]
            else:
                result[x, y] = min(visible, key=lambda pixel: (pixel[0] - x) ** 2 + (pixel[1] - y) ** 2)[2]
    return rgb


def source_palette(image: Image.Image, result: Image.Image) -> Image.Image:
    pixels = image.load()
    colors = list(dict.fromkeys(pixels[x, y][:3] for y in range(image.height) for x in range(image.width)
                                if pixels[x, y][3] > 0))
    if not colors:
        return result.copy()
    palette = Image.new("P", (1, 1))
    palette.putpalette([channel for color in colors + [colors[-1]] * (256 - len(colors)) for channel in color])
    rgb = result.convert("RGB").quantize(palette=palette, dither=Image.Dither.NONE).convert("RGB")
    rgb.putalpha(result.getchannel("A"))
    return rgb


def load_model(path: Path):
    try:
        import torch
        from spandrel import ImageModelDescriptor, ModelLoader
    except ImportError as error:
        raise ValueError("AI dependencies are missing; install with pip install -e '.[ai]'") from error
    if not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable; this comparison requires an NVIDIA GPU")
    if path.suffix.lower() not in (".pth", ".pt"):
        raise ValueError("Model must be a PyTorch weights file (.pth or .pt)")
    try:
        weights = torch.load(path, map_location="cpu", weights_only=True)
    except pickle.UnpicklingError as error:
        raise ValueError(f"Model weights could not be loaded safely: {error}") from error
    model = ModelLoader().load_from_state_dict(weights)
    if not isinstance(model, ImageModelDescriptor) or model.scale != 4 or model.input_channels != 3 or model.output_channels != 3:
        raise ValueError("Comparison requires a 4x RGB image model")
    return model.cuda().eval()


def infer_2x(image: Image.Image, model) -> Image.Image:
    import numpy as np
    import torch

    alpha = image.getchannel("A").resize((32, 32), Image.Resampling.NEAREST)
    if not alpha.getbbox():
        return Image.new("RGBA", (32, 32))
    pixels = np.asarray(extrude_transparent(image), dtype=np.float32) / 255.0
    tensor = torch.from_numpy(pixels).permute(2, 0, 1).unsqueeze(0).to("cuda")
    with torch.inference_mode():
        output = model(tensor)
    if tuple(output.shape) != (1, 3, 64, 64) or not torch.isfinite(output).all().item():
        raise ValueError("Model returned invalid image data")
    rgb = (output[0].clamp(0, 1).mul(255).round().byte().permute(1, 2, 0).cpu().numpy())
    result = Image.fromarray(rgb).resize((32, 32), Image.Resampling.NEAREST)
    result.putalpha(alpha)
    return result


def compare_upscale(source: Path, output: Path, model_path: Path) -> int:
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Comparison output already exists: {output}")
    inputs = image_files(source) if source.is_dir() else [source]
    if not inputs or any(not path.is_file() for path in inputs):
        raise ValueError(f"No valid input images: {source}")
    if len({path.stem.casefold() for path in inputs}) != len(inputs):
        raise ValueError("Multiple inputs would produce the same output filename")
    for path in inputs:
        with Image.open(path) as image:
            if image.size != (16, 16):
                raise ValueError(f"Expected a 16x16 tile: {path} is {image.width}x{image.height}")
    model_hash = file_hash(model_path)
    model = load_model(model_path)
    if file_hash(model_path) != model_hash:
        raise ValueError("Model weights changed during loading")
    output.mkdir(parents=True, exist_ok=False)
    for name in ("nearest", "ai", "ai-source-palette"):
        (output / name).mkdir()
    records = []
    for path in inputs:
        data = path.read_bytes()
        with Image.open(io.BytesIO(data)) as original:
            image = ImageOps.exif_transpose(original).convert("RGBA")
        if image.size != (16, 16):
            raise ValueError(f"Image changed during comparison: {path}")
        name = path.stem + ".png"
        baseline = image.resize((32, 32), Image.Resampling.NEAREST)
        enhanced = infer_2x(image, model)
        versions = {
            "nearest": baseline,
            "ai": enhanced,
            "ai-source-palette": source_palette(image, enhanced),
        }
        for version, result in versions.items():
            with (output / version / name).open("xb") as file:
                result.save(file, format="PNG")
        records.append({"source": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest(), "output": name})
    manifest = {
        "model": str(model_path.resolve()),
        "model_sha256": model_hash,
        "model_scale": 4,
        "output_scale": 2,
        "reduction": "nearest",
        "alpha": "nearest 2x; transparent RGB filled from nearest visible source pixel",
        "images": records,
    }
    with (output / "manifest.json").open("x", encoding="utf-8") as file:
        json.dump(manifest, file, indent=2)
    return len(records)
