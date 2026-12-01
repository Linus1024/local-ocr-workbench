"""Generate reviewable patches from extracted upstream and patched packages."""

from __future__ import annotations

import argparse
import difflib
from pathlib import Path


def text_lines(path: Path) -> list[str]:
    """Read source text with stable UTF-8 and LF line endings."""
    return path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").splitlines(keepends=True)


def build_patch(package: str, clean_root: Path, patched_root: Path, target: Path) -> int:
    """Write one unified patch and return the number of modified files."""
    chunks: list[str] = []
    for clean_path in sorted(clean_root.rglob("*")):
        if not clean_path.is_file() or "__pycache__" in clean_path.parts or clean_path.suffix == ".pyc":
            continue
        relative = clean_path.relative_to(clean_root)
        patched_path = patched_root / relative
        if not patched_path.is_file():
            continue
        old = text_lines(clean_path)
        new = text_lines(patched_path)
        if old == new:
            continue
        relative_posix = relative.as_posix()
        diff = difflib.unified_diff(
            old,
            new,
            fromfile=f"a/{package}/{relative_posix}",
            tofile=f"b/{package}/{relative_posix}",
            n=3,
            lineterm="\n",
        )
        chunks.append(
            f"diff --git a/{package}/{relative_posix} b/{package}/{relative_posix}\n"
            + "".join(diff)
        )
    target.write_text("".join(chunks), encoding="utf-8", newline="\n")
    return len(chunks)


def main() -> None:
    """Generate both patches from extracted clean wheel directories."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--patched-site-packages", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    packages = (
        ("mineru", args.upstream / "mineru-clean" / "mineru", "mineru-4.0.12.patch"),
        ("docvortex", args.upstream / "docvortex-clean" / "docvortex", "docvortex-0.5.16.patch"),
    )
    for package, clean_root, filename in packages:
        count = build_patch(package, clean_root, args.patched_site_packages / package, args.output / filename)
        print(f"{filename}: {count} modified files")


if __name__ == "__main__":
    main()
