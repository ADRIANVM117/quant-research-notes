import hashlib
import json
from pathlib import Path


PANEL_HASHES = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def repo_root(start: Path) -> Path:
    for candidate in (start.resolve(), *start.resolve().parents):
        if (candidate / "Momentum_systematic_strategies").is_dir():
            return candidate
    raise FileNotFoundError("Repository root not found")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_config(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_sources(root: Path, config: dict) -> dict:
    return {name: root / relative for name, relative in config["source_paths"].items()}


def verify_frozen_panel(panel_root: Path) -> dict:
    manifest = json.loads((panel_root / "PANEL_MANIFEST.json").read_text(encoding="utf-8"))
    freeze = json.loads((panel_root / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    hashes = {name: sha256(panel_root / name) for name in PANEL_HASHES}
    if hashes != PANEL_HASHES:
        raise ValueError("Frozen-panel SHA-256 mismatch")
    if any(manifest["matrix_sha256"].get(name) != digest for name, digest in hashes.items()):
        raise ValueError("PANEL_MANIFEST matrix hash mismatch")
    if freeze.get("dataset_version") != "dmn_historical_2010_v1":
        raise ValueError("Unexpected frozen dataset version")
    return {"dataset_version": freeze["dataset_version"], "panel_hashes": hashes, "excluded": freeze.get("excluded", [])}
