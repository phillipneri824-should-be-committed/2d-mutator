from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageOps

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
OUTPUT_FORMATS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
}
RESAMPLING = {
    "nearest": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
    "lanczos": Image.Resampling.LANCZOS,
}


def load_image(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return ImageOps.exif_transpose(image).convert("RGBA")


def image_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ValueError(f"Not a directory: {directory}")
    files = sorted(
        (path for path in directory.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.name,
    )
    if not files:
        raise ValueError(f"No supported images found in: {directory}")
    return files


def check_outputs(paths: list[Path]) -> None:
    resolved = [path.resolve() for path in paths]
    if len(set(resolved)) != len(resolved):
        raise ValueError("Multiple inputs would produce the same output filename")
    for path in paths:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Output already exists: {path}")


def save_image(image: Image.Image, output: Path) -> None:
    image_format = OUTPUT_FORMATS.get(output.suffix.lower())
    if not image_format:
        raise ValueError(f"Unsupported output extension: {output.suffix}")
    if image_format == "JPEG":
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        image = background
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as file:
        image.save(file, format=image_format)


def resize(image: Image.Image, width: int | None, height: int | None, resample: str) -> Image.Image:
    if width is None and height is None:
        return image
    if (width is not None and width <= 0) or (height is not None and height <= 0):
        raise ValueError("Dimensions must be positive")
    if width is None:
        width = max(1, round(image.width * height / image.height))
    if height is None:
        height = max(1, round(image.height * width / image.width))
    return image.resize((width, height), RESAMPLING[resample])


def resize_paths(source: Path, output: Path, width: int | None, height: int | None,
                 resample: str, output_format: str | None) -> list[Path]:
    if source.is_dir():
        inputs = image_files(source)
        if output.exists() and not output.is_dir():
            raise ValueError(f"Batch output must be a directory: {output}")
        outputs = [output / f"{path.stem}.{output_format or 'png'}" for path in inputs]
    else:
        if not source.is_file():
            raise ValueError(f"Input is not a file: {source}")
        if output_format is not None:
            raise ValueError("--format is only for batch input; use the output file extension instead")
        inputs, outputs = [source], [output]
    check_outputs(outputs)
    for input_path, output_path in zip(inputs, outputs):
        save_image(resize(load_image(input_path), width, height, resample), output_path)
    return outputs


def spritesheet(source: Path, output: Path, columns: int) -> None:
    if columns <= 0:
        raise ValueError("Columns must be positive")
    if output.suffix.lower() != ".png":
        raise ValueError("Spritesheet output must be a PNG")
    check_outputs([output])
    frames = [load_image(path) for path in image_files(source)]
    width = max(frame.width for frame in frames)
    height = max(frame.height for frame in frames)
    rows = math.ceil(len(frames) / columns)
    sheet = Image.new("RGBA", (width * columns, height * rows))
    for index, frame in enumerate(frames):
        x = (index % columns) * width + (width - frame.width) // 2
        y = (index // columns) * height + (height - frame.height) // 2
        sheet.alpha_composite(frame, (x, y))
    save_image(sheet, output)


def animate(source: Path, output: Path, motion: str, frames: int, duration: int, amount: float) -> None:
    if frames < 2:
        raise ValueError("Animation requires at least two frames")
    if duration <= 0:
        raise ValueError("Frame duration must be positive")
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("Motion amount must be a finite non-negative number")
    if output.suffix.lower() != ".png":
        raise ValueError("Animation output must be an animated PNG (.png)")
    check_outputs([output])
    sprite = load_image(source)
    padding = math.ceil(amount) if motion == "bob" else 0
    if motion in ("sway", "spin"):
        size = math.ceil(math.hypot(sprite.width, sprite.height)) + 2
        canvas_width = canvas_height = size
    else:
        canvas_width, canvas_height = sprite.width, sprite.height + 2 * padding
    images = []
    for index in range(frames):
        phase = 2 * math.pi * index / frames
        angle = amount * math.sin(phase) if motion == "sway" else 360 * index / frames if motion == "spin" else 0
        frame = sprite.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True) if angle else sprite
        x = (canvas_width - frame.width) // 2
        y = (canvas_height - frame.height) // 2
        if motion == "bob":
            y += round(amount * math.sin(phase))
        canvas = Image.new("RGBA", (canvas_width, canvas_height))
        canvas.alpha_composite(frame, (x, y))
        images.append(canvas)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as file:
        images[0].save(file, format="PNG", save_all=True, append_images=images[1:],
                       duration=duration, loop=0, disposal=0, blend=0)
