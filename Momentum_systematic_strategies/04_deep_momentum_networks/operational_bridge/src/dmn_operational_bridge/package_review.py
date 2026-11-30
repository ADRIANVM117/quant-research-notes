"""Create the portable OP-01 review archive without copying inputs or checkpoints."""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from .artifacts import read_config, repo_root, sha256


def add_file(archive: zipfile.ZipFile, root: Path, file: Path, files: dict) -> None:
    relative = file.relative_to(root).as_posix()
    archive.write(file, relative)
    files[relative] = sha256(file)


def build(config_path: Path) -> Path:
    root = repo_root(config_path.resolve())
    config = read_config(config_path)
    bridge = root / "Momentum_systematic_strategies/04_deep_momentum_networks/operational_bridge"
    results = root / config["result_path"]
    review = root / config["review_path"]
    if not results.is_dir():
        raise FileNotFoundError("Run replay before packaging")
    input_manifest = json.loads((results / "input_manifest.json").read_text(encoding="utf-8"))
    review.mkdir(parents=True, exist_ok=True)
    destination = review / "DMN-OP-01-executable-replay-review.zip"
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite review package: {destination}")
    include = [bridge / "README.md", bridge / "run_op01.py", bridge / "config", bridge / "src", bridge / "tests", results]
    manifest_files: dict[str, str] = {}
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in include:
            if item.is_file():
                add_file(archive, bridge, item, manifest_files)
            else:
                for file in sorted(item.rglob("*")):
                    if file.is_file() and "__pycache__" not in file.parts:
                        add_file(archive, bridge, file, manifest_files)
        manifest = {"operation": config["operation"], "python": sys.version,
                    "dependencies_observed": {key: input_manifest[key] for key in ["numpy", "pandas", "polars", "torch"]},
                    "archive_contents": manifest_files,
                    "excluded": ["Gold parquet", "frozen panel parquet", "checkpoints", "credentials", ".env"],
                    "reproduce": "python run_op01.py", "archive_sha256_after_creation": "recorded outside archive"}
        archive.writestr("REVIEW_MANIFEST.json", json.dumps(manifest, indent=2))
    with zipfile.ZipFile(destination) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"Archive integrity failure: {bad}")
        if any("\\" in name for name in archive.namelist()):
            raise ValueError("Archive contains non-portable path separators")
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/op_01_executable_replay.json"))
    args = parser.parse_args()
    output = build(args.config)
    print(f"Review package completed: {output}")


if __name__ == "__main__":
    main()
