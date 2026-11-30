"""Assemble portable review evidence for QR-DMN-28."""
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn28_run"
PACKAGE = DMN / "QR-DMN-28-cash-carry-review.zip"
FILES = [
    DMN / "notebooks" / "21_cash_carry_sensitivity.ipynb",
    DMN / "review" / "run_qr_dmn28.py",
    DMN / "review" / "build_qr_dmn28_notebook.py",
    DMN / "review" / "execute_qr_dmn28_notebook.py",
    RUN / "analysis_metadata.json", RUN / "runner_status.json", RUN / "RESULTS_SUMMARY.md",
]
FILES += sorted((RUN / "results").glob("*.csv")) + sorted((RUN / "figures").glob("*.png"))

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

if PACKAGE.exists():
    raise FileExistsError(f"Refusing to overwrite {PACKAGE}")
for path in FILES:
    if not path.exists():
        raise FileNotFoundError(path)
manifest = {
    "package": PACKAGE.name,
    "scope": "Cash-carry sensitivity over frozen XLF TSMOM, Constant and chronological LSTM trajectories; no retraining.",
    "files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "bytes": path.stat().st_size} for path in FILES],
    "exclusions": ["No Parquet datasets", "No credentials", "No provider queries", "No prior notebook modifications"],
    "portable_zip_paths": True,
}
with tempfile.TemporaryDirectory() as temporary:
    staging = Path(temporary) / "QR-DMN-28-cash-carry-review"
    for path in FILES:
        destination = staging / path.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    (staging / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    with zipfile.ZipFile(PACKAGE, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(staging.parent).as_posix())
    with zipfile.ZipFile(PACKAGE) as archive:
        names = archive.namelist()
        assert all("\\" not in name for name in names)
        extract = Path(temporary) / "extract"
        archive.extractall(extract)
        for item in manifest["files"]:
            extracted = extract / "QR-DMN-28-cash-carry-review" / item["path"]
            assert sha256(extracted) == item["sha256"]
print(PACKAGE)
print(sha256(PACKAGE))
