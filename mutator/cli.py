from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .images import animate, resize_paths, spritesheet
from .paths import validate_paths


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="mutator", description="Process local 2D assets without uploading them.")
    commands = root.add_subparsers(dest="command", required=True)

    resizing = commands.add_parser("resize", help="Resize or convert one image or a directory of images")
    resizing.add_argument("input", type=Path)
    resizing.add_argument("output", type=Path, help="Output file, or output directory for batch input")
    resizing.add_argument("--width", type=int)
    resizing.add_argument("--height", type=int)
    resizing.add_argument("--filter", choices=("nearest", "bilinear", "bicubic", "lanczos"), default="lanczos")
    resizing.add_argument("--format", choices=("png", "jpg", "webp", "bmp", "tiff"),
                          help="Output format for batch input (default: png)")

    sheet = commands.add_parser("spritesheet", help="Combine images into a PNG spritesheet")
    sheet.add_argument("input", type=Path, help="Directory containing frames")
    sheet.add_argument("output", type=Path)
    sheet.add_argument("--columns", type=int, required=True)

    animation = commands.add_parser("animate", help="Create a looping animated PNG from one sprite")
    animation.add_argument("input", type=Path)
    animation.add_argument("output", type=Path)
    animation.add_argument("--motion", choices=("bob", "sway", "spin"), default="bob")
    animation.add_argument("--frames", type=int, default=12)
    animation.add_argument("--duration", type=int, default=100, help="Frame duration in milliseconds")
    animation.add_argument("--amount", type=float, default=8, help="Bob distance in pixels or sway angle in degrees")
    catalog = commands.add_parser("catalog", help="Inventory images and ZIP contents in a read-only corpus")
    catalog.add_argument("input", type=Path, help="Corpus root")
    catalog.add_argument("output", type=Path, help="New SQLite catalog file")
    extraction = commands.add_parser("extract-archives", help="Extract corpus ZIPs and update a catalog copy")
    extraction.add_argument("input", type=Path, help="Corpus root")
    extraction.add_argument("output", type=Path, help="New extraction directory")
    extraction.add_argument("--catalog", type=Path, required=True, help="Existing catalog in the working root")
    extraction.add_argument("--updated-catalog", type=Path, required=True, help="New catalog file in the working root")
    placement = commands.add_parser("place-extractions", help="Place extracted files beside source archives")
    placement.add_argument("input", type=Path, help="Corpus root")
    placement.add_argument("output", type=Path, help="New catalog file")
    placement.add_argument("--catalog", type=Path, required=True, help="Catalog with completed extraction")
    placement.add_argument("--allow-source-writes", action="store_true", required=True,
                           help="Explicitly allow creation of new files and directories in the corpus")
    update = commands.add_parser("update-corpus", help="Catalog and safely materialize corpus archives")
    update.add_argument("input", type=Path, help="Corpus root")
    update.add_argument("output", type=Path, help="New versioned SQLite catalog")
    update.add_argument("--allow-source-writes", action="store_true", required=True,
                        help="Allow creation of new files and conflict copies in the corpus")
    comparison = commands.add_parser("compare-upscale", help="Compare 2x AI and nearest-neighbor tile upscaling")
    comparison.add_argument("input", type=Path, help="16x16 image or directory of images")
    comparison.add_argument("output", type=Path, help="New comparison directory")
    comparison.add_argument("--model", type=Path, required=True, help="Model weights inside the working root")
    for command in (resizing, sheet, animation, catalog, extraction, placement, update, comparison):
        command.add_argument("--source-root", type=Path, required=True, help="Protected corpus directory")
        command.add_argument("--work-root", type=Path, required=True, help="Separate directory for all outputs")
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        validate_paths(args.source_root, args.work_root, args.input, args.output)
        if args.command == "resize":
            outputs = resize_paths(args.input, args.output, args.width, args.height, args.filter, args.format)
            for output in outputs:
                print(output)
        elif args.command == "spritesheet":
            spritesheet(args.input, args.output, args.columns)
            print(args.output)
        elif args.command == "animate":
            animate(args.input, args.output, args.motion, args.frames, args.duration, args.amount)
            print(args.output)
        elif args.command == "catalog":
            from .catalog import build_catalog

            assets, issues = build_catalog(args.input, args.output)
            print(f"Catalog: {args.output}\nAssets: {assets}\nIssues: {issues}")
            if issues:
                print("mutator: catalog is incomplete; inspect the issues table", file=sys.stderr)
                return 1
        elif args.command == "extract-archives":
            from .extraction import extract_archives

            validate_paths(args.source_root, args.work_root, args.input, args.updated_catalog)
            work_root = args.work_root.resolve()
            catalog = args.catalog.resolve()
            if not catalog.is_relative_to(work_root) or not catalog.is_file():
                raise ValueError("Existing catalog must be a file inside the working root")
            if args.input.resolve() != args.source_root.resolve():
                raise ValueError("Extraction input must be the entire source root")
            extraction_root = args.output.resolve()
            updated_catalog = args.updated_catalog.resolve()
            if (catalog == updated_catalog or catalog.is_relative_to(extraction_root)
                    or updated_catalog.is_relative_to(extraction_root)):
                raise ValueError("Catalog files must be outside the extraction directory and distinct")
            archives, files, issues = extract_archives(args.input, args.output, catalog, args.updated_catalog)
            print(f"Catalog: {args.updated_catalog}\nArchives: {archives}\nFiles: {files}\nIssues: {issues}")
            if issues:
                print("mutator: extraction is incomplete; inspect the extraction_issues table", file=sys.stderr)
                return 1
        elif args.command == "place-extractions":
            from .placement import place_extractions

            catalog = args.catalog.resolve()
            if not catalog.is_relative_to(args.work_root.resolve()) or not catalog.is_file():
                raise ValueError("Existing catalog must be a file inside the working root")
            if args.input.resolve() != args.source_root.resolve():
                raise ValueError("Placement input must be the entire source root")
            if catalog == args.output.resolve():
                raise ValueError("The updated catalog must be a new file")
            created, identical, conflicts, issues = place_extractions(
                args.input, args.work_root, catalog, args.output
            )
            print(f"Catalog: {args.output}\nCreated: {created}\nExisting identical: {identical}"
                  f"\nConflicts skipped: {conflicts}\nIssues: {issues}")
            if conflicts or issues:
                print("mutator: some placements were skipped; inspect the placement_files table", file=sys.stderr)
                return 1
        elif args.command == "update-corpus":
            from .update import update_corpus

            if args.input.resolve() != args.source_root.resolve():
                raise ValueError("Update input must be the entire source root")
            created, existing, conflicts, issues = update_corpus(args.input, args.output)
            print(f"Catalog: {args.output}\nCreated: {created}\nExisting: {existing}"
                  f"\nConflicts preserved: {conflicts}\nIssues: {issues}")
            if issues:
                print("mutator: update is incomplete; inspect the update_issues table", file=sys.stderr)
                return 1
        elif args.command == "compare-upscale":
            from .upscale import compare_upscale

            model_path = args.model.resolve()
            if not model_path.is_relative_to(args.work_root.resolve()) or not model_path.is_file():
                raise ValueError("Model weights must be a file inside the working root")
            count = compare_upscale(args.input, args.output, model_path)
            print(f"Compared {count} tiles: {args.output}")
    except (OSError, ValueError, RuntimeError, sqlite3.Error, UnidentifiedImageError, Image.DecompressionBombError) as error:
        print(f"mutator: {error}", file=sys.stderr)
        return 1
    return 0
