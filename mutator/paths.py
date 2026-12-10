from pathlib import Path


def validate_paths(source_root: Path, work_root: Path, source: Path, output: Path) -> None:
    source_root = source_root.resolve()
    work_root = work_root.resolve()
    source = source.resolve()
    output = output.resolve()
    if not source_root.is_dir():
        raise ValueError(f"Source root is not a directory: {source_root}")
    if source_root == work_root or source_root.is_relative_to(work_root) or work_root.is_relative_to(source_root):
        raise ValueError("Source root and working root must be separate, non-overlapping directories")
    if not source.is_relative_to(source_root):
        raise ValueError(f"Input must be inside the source root: {source}")
    if not output.is_relative_to(work_root) or output == work_root:
        raise ValueError(f"Output must be a file or directory inside the working root: {output}")
