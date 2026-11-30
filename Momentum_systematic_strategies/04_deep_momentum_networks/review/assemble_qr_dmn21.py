"""Validate and package the executed QR-DMN-21 inference-only diagnostic."""
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import nbformat
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn21_run"
SOURCE = DMN / "review" / "qr_dmn20_run"
NOTEBOOK = DMN / "notebooks" / "14_residual_saturation_diagnostics.ipynb"
EXECUTED = RUN / "14_residual_saturation_diagnostics.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-21-residual-saturation-review"
ARCHIVE = ROOT / "QR-DMN-21-residual-saturation-review.zip"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def table(frame, digits=4):
    lines = ["| " + " | ".join(frame.columns) + " |", "| " + " | ".join(["---"] * len(frame.columns)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(f"{x:.{digits}f}" if isinstance(x, float) else str(x) for x in row) + " |")
    return "\n".join(lines)


def main():
    if PACKAGE.exists() or ARCHIVE.exists():
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-21 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    metadata = json.loads((RUN / "analysis_metadata.json").read_text(encoding="utf-8"))
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert metadata["source_checkpoints"] == 27 and metadata["active_decisions"] == 6480
    replay = pd.read_csv(RUN / "results" / "residual_replay_active_decisions.csv")
    total = pd.read_csv(RUN / "results" / "saturation_by_variant_seed.csv")
    state = pd.read_csv(RUN / "results" / "saturation_by_variant_seed_state.csv")
    pairs = pd.read_csv(RUN / "results" / "pairwise_clip_compression.csv")
    checks = pd.read_csv(RUN / "results" / "verification_checks.csv")
    assert len(replay) == 6480 and not replay.duplicated(["variant", "seed", "return_date"]).any()
    assert checks.result.all() and replay.position_max_abs_replay_difference.max() <= 2e-7
    assert (replay.proposed_adjustment.abs() <= .2000002).all()
    source_daily = pd.read_csv(SOURCE / "results" / "daily_all.csv")
    assert len(source_daily) == 6507 and int(source_daily.is_bridge.sum()) == 27
    nb = nbformat.read(EXECUTED, as_version=4)
    code = [cell for cell in nb.cells if cell.cell_type == "code"]
    assert len(code) == 3 and all(cell.execution_count is not None for cell in code)
    assert not any(output.output_type == "error" for cell in code for output in cell.get("outputs", []))

    PACKAGE.mkdir()
    copy(EXECUTED, NOTEBOOK)
    copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for source in (RUN / "results").glob("*.csv"):
        copy(source, PACKAGE / "results" / source.name)
    for source in [RUN / "analysis_metadata.json", RUN / "runner_status.json", DMN / "review" / "run_qr_dmn21.py", DMN / "review" / "create_qr_dmn21_notebook.py", DMN / "review" / "execute_qr_dmn21_notebook.py", Path(__file__)]:
        copy(source, PACKAGE / ("logs" if source.parent == RUN else "scripts") / source.name)

    average = total.groupby("variant", as_index=False).mean(numeric_only=True)
    state_average = state.groupby(["variant", "baseline_state"], as_index=False).mean(numeric_only=True)
    summary = """# QR-DMN-21 - Residual Policy and Exposure Saturation Diagnostics

Inference-only review of the frozen QR-DMN-20 LSTM checkpoints. No model was retrained, no input data were changed, and the historical economic results were not replaced.

## Reproduction checks

- 27 source checkpoints were loaded.
- 6,480 active XLF decisions were reconstructed; the 27 bridge returns are intentionally excluded from checkpoint inference.
- Reconstructed active positions match stored QR-DMN-20 positions with maximum absolute difference no greater than `2e-7`.
- Panel hashes, the exclusion of BIL, the residual bound and the clip identity were verified.

## Mean diagnostics across seeds

""" + table(average) + """

## By baseline state

""" + table(state_average) + """

## Compression of pairwise proposed-adjustment differences

""" + table(pairs) + """

The frequent upper saturation means a meaningful share of differences among proposed residual adjustments never reaches final exposure. This is descriptive evidence about the already-examined policies, not evidence for a new strategy or for changing the residual limit.
"""
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")
    manifest = {
        "review": "QR-DMN-21-residual-saturation-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Inference-only residual and clip saturation diagnostics for frozen QR-DMN-20 checkpoints.",
        "source": {"run": "Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run", "checkpoints": 27, "daily_rows": 6507, "bridge_rows": 27},
        "replay": {"active_decisions": 6480, "position_tolerance": 2e-7, "proposed_residual_limit": .20, "reproduced_positions": True},
        "frozen_panel_hashes": metadata["panel_hashes"],
        "exclusions": {"BIL": "excluded from main panel", "XLF": "held-out inference asset in QR-DMN-20"},
        "checks": checks.to_dict(orient="records"),
        "limitations": ["Inference-only diagnostic; no checkpoint was retrained.", "Bridge sessions carry inherited positions and do not have a new checkpoint decision.", "The 2024-2026 evaluation was previously examined and remains exploratory."],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    hashes = {path.relative_to(PACKAGE).as_posix(): digest(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None and all("\\" not in entry for entry in archive.namelist())
    print(json.dumps({"archive": str(ARCHIVE), "sha256": digest(ARCHIVE), "files": len(hashes)}, indent=2))


if __name__ == "__main__":
    main()
