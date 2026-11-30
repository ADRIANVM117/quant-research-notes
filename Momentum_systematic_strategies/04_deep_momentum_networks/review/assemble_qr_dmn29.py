"""Create and verify the portable QR-DMN-29 review ZIP."""
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn29_run"
PACKAGE = DMN / "QR-DMN-29-cross-asset-risk-review.zip"
FILES = [DMN / "notebooks" / "22_cross_asset_risk_information.ipynb", DMN / "review" / "run_qr_dmn29.py", DMN / "review" / "build_qr_dmn29_notebook.py", DMN / "review" / "execute_qr_dmn29_notebook.py", RUN / "analysis_metadata.json", RUN / "runner_status.json", RUN / "RESULTS_SUMMARY.md"]
FILES += sorted((RUN / "results").glob("*.csv")) + sorted((RUN / "figures").glob("*.png"))

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

if PACKAGE.exists(): raise FileExistsError(PACKAGE)
for path in FILES:
    if not path.exists(): raise FileNotFoundError(path)
manifest = {"package": PACKAGE.name, "scope": "Frozen-panel cross-asset XLF downside-risk inference; no network training.", "files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "bytes": path.stat().st_size} for path in FILES], "exclusions": ["No Parquet datasets", "No credentials", "No provider calls", "No prior notebook changes"], "portable_zip_paths": True}
with tempfile.TemporaryDirectory() as temporary:
    staging = Path(temporary) / "QR-DMN-29-cross-asset-risk-review"
    for path in FILES:
        destination = staging / path.relative_to(ROOT); destination.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, destination)
    (staging / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    with zipfile.ZipFile(PACKAGE, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(staging.rglob("*")):
            if path.is_file(): archive.write(path, path.relative_to(staging.parent).as_posix())
    with zipfile.ZipFile(PACKAGE) as archive:
        assert all("\\" not in name for name in archive.namelist())
        extracted = Path(temporary) / "extract"; archive.extractall(extracted)
        for item in manifest["files"]:
            assert sha256(extracted / "QR-DMN-29-cross-asset-risk-review" / item["path"]) == item["sha256"]
print(PACKAGE)
print(sha256(PACKAGE))
