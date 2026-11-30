"""Package OP-02 review evidence without data snapshots, checkpoints or credentials."""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from .artifacts import read_config, repo_root, sha256


def build(config_path: Path) -> Path:
    config_path = config_path.resolve()
    root = repo_root(config_path)
    config = read_config(config_path)
    bridge = root / "Momentum_systematic_strategies/04_deep_momentum_networks/operational_bridge"
    result = root / config["result_path"]
    review = root / config["review_path"]
    if not result.is_dir():
        raise FileNotFoundError("Generate OP-02 review evidence first")
    review.mkdir(parents=True, exist_ok=True)
    archive_path = review / "DMN-OP-02-daily-shadow-review.zip"
    if archive_path.exists():
        raise FileExistsError(f"Refusing to overwrite {archive_path}")
    include = [bridge / "README.md", bridge / "run_op02.py", bridge / "config", bridge / "src", bridge / "tests", result]
    hashes = {}
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in include:
            files = [item] if item.is_file() else sorted(path for path in item.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
            for file in files:
                relative = file.relative_to(bridge).as_posix()
                archive.write(file, relative)
                hashes[relative] = sha256(file)
        manifest = {"operation": config["operation"], "python": sys.version, "files": hashes,
                    "excluded": ["EOD snapshots", "SQLite shadow ledger", "Gold/parquet", "checkpoints", "credentials", ".env"],
                    "commands": ["python run_op02.py", "python -m dmn_operational_bridge.shadow status", "python -m dmn_operational_bridge.shadow signals"]}
        archive.writestr("REVIEW_MANIFEST.json", json.dumps(manifest, indent=2))
    with zipfile.ZipFile(archive_path) as archive:
        if archive.testzip() is not None or any("\\" in name for name in archive.namelist()):
            raise ValueError("Review archive integrity or portability failure")
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/op_02_daily_shadow.json"))
    args = parser.parse_args()
    print(build(args.config))


if __name__ == "__main__":
    main()
