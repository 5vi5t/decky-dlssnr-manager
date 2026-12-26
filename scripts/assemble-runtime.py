#!/usr/bin/env python3
"""Create a model-free Decky runtime from upstream Linux package archives."""
from __future__ import annotations

import argparse
import filecmp
import shutil
import tarfile
import tempfile
from pathlib import Path


def assemble(archive: Path, output: Path) -> None:
    # The network depends on the GPU; ReShade on PE bitness; only the add-on
    # depends on both. Never silently overwrite differing shared assets.
    gpu = "rdna3" if "-rdna3-" in archive.name else "rdna4"
    arch = "x86_64" if "x86_64" in archive.name else "x86" if "i686" in archive.name else None
    if not arch:
        raise ValueError(f"cannot determine architecture: {archive}")
    with tempfile.TemporaryDirectory() as work, tarfile.open(archive, "r:gz") as tar:
        root = Path(work)
        for member in tar:
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"invalid archive member: {member.name}")
            if Path(member.name).name.casefold() in {"dlssnr.bin", "nvngx_dlssnr.dll"}:
                raise ValueError("refusing to package an NVIDIA model or DLL")
        tar.extractall(root, filter="data")
        for folder in ("dlssnr-amd", "reshade", "model-tools", "ini"):
            if not (root / folder).is_dir():
                raise ValueError(f"upstream package missing {folder}")
            for source in (root / folder).rglob("*"):
                if not source.is_file():
                    continue
                base = output
                if folder == "dlssnr-amd":
                    base /= gpu
                elif folder == "reshade":
                    base = output / gpu / arch if source.suffix in {".addon32", ".addon64"} else output / arch
                dest = base / source.relative_to(root)
                if dest.exists():
                    if not filecmp.cmp(source, dest, shallow=False):
                        raise ValueError(f"conflicting shared runtime asset: {dest}")
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as work:
        for archive in args.archives:
            assemble(archive, Path(work))
        if args.output.exists():
            shutil.rmtree(args.output)
        Path(work).rename(args.output)


if __name__ == "__main__":
    main()
