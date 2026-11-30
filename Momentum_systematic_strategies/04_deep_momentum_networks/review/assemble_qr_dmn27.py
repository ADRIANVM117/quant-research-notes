"""Validate and package QR-DMN-27 Sharpe-objective diagnostics."""
import hashlib
import json
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import nbformat
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn27_run"
NOTEBOOK = DMN / "notebooks" / "20_sharpe_loss_diagnostics.ipynb"
EXECUTED = RUN / "20_sharpe_loss_diagnostics.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-27-sharpe-objective-review"
ARCHIVE = ROOT / "QR-DMN-27-sharpe-objective-review.zip"

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)

def markdown_table(frame, digits=5):
    lines = ["| " + " | ".join(frame.columns) + " |", "| " + " | ".join(["---"] * len(frame.columns)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(f"{value:.{digits}f}" if isinstance(value, float) else str(value) for value in row) + " |")
    return "\n".join(lines)

def main():
    if PACKAGE.exists() or ARCHIVE.exists():
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-27 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    metadata = json.loads((RUN / "analysis_metadata.json").read_text(encoding="utf-8"))
    results = RUN / "results"
    saturation = pd.read_csv(results / "saturation_and_sensitivity.csv")
    gradients = pd.read_csv(results / "gradient_norms.csv")
    perturbation = pd.read_csv(results / "bias_perturbation_sensitivity.csv")
    policies = pd.read_csv(results / "exposure_level_vs_variation.csv")
    checkpoints = pd.read_csv(results / "checkpoint_reproduction.csv")
    reproduction = pd.read_csv(results / "xlf_position_reproduction.csv")
    checks = pd.read_csv(results / "verification_checks.csv")
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert checks.result.all() and len(saturation) == 3 and len(gradients) == 6
    assert len(perturbation) == 15 and len(policies) == 12 and len(checkpoints) == 3 and len(reproduction) == 3
    assert reproduction.max_abs_position_difference.max() <= 1e-6
    assert checkpoints.checkpoint_sha256.str.fullmatch(r"[0-9a-f]{64}").all()
    assert (gradients.gradient_norm > 0).all()
    notebook = nbformat.read(EXECUTED, as_version=4)
    code_cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
    assert len(code_cells) == 3 and all(cell.execution_count is not None for cell in code_cells)
    assert not any(output.output_type == "error" for cell in code_cells for output in cell.get("outputs", []))

    PACKAGE.mkdir()
    copy(EXECUTED, NOTEBOOK)
    copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for source in results.glob("*.csv"):
        copy(source, PACKAGE / "results" / source.name)
    for source in (RUN / "figures").glob("*.png"):
        copy(source, PACKAGE / "figures" / source.name)
    for source in [RUN / "analysis_metadata.json", RUN / "runner_status.json", DMN / "review" / "run_qr_dmn27.py", DMN / "review" / "create_qr_dmn27_notebook.py", DMN / "review" / "execute_qr_dmn27_notebook.py", Path(__file__)]:
        copy(source, PACKAGE / ("logs" if source.parent == RUN else "scripts") / source.name)

    summary = "# QR-DMN-27 — Sharpe Loss & Policy Gradient Diagnostics\n\n"
    summary += "Checkpoint-only diagnostic for the frozen chronological LSTM models trained through 2023. No optimizer step, retraining, data mutation, or selection based on XLF 2024–2026 was performed.\n\n"
    summary += "## Saturation and effective sensitivity\n\n" + markdown_table(saturation) + "\n\n"
    summary += "`pct_tanh_abs_ge_095` measures saturation of the residual transform; clip measures are induced by the long/cash constraint. `fraction_abs_proposal_removed_by_clip` is the share of absolute proposed-adjustment magnitude that disappears after clipping.\n\n"
    summary += "## Gradients at final checkpoint\n\n" + markdown_table(gradients) + "\n\n"
    summary += "## Exposure level versus temporal variation\n\n" + markdown_table(policies) + "\n\n"
    summary += "The Lab 15 constant value is a fixed historical reference applied without refitting. The LSTM-mean-proposal row replaces each LSTM's time variation with its mean proposal; it is a descriptive decomposition, not a new candidate policy.\n\n"
    summary += "## Bias perturbation sensitivity\n\n" + markdown_table(perturbation) + "\n\n"
    summary += "Perturbations are fixed, symmetric raw output-layer bias shifts. They map local shape of the already-observed training loss and were not used to select a policy.\n"
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
    manifest = {
        "review": "QR-DMN-27-sharpe-objective-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "git": {"branch": branch, "head": head},
        "scope": "Checkpoint-only training-objective diagnostic; no retraining, optimizer update, provider query, data mutation, or policy selection.",
        "panel_hashes": metadata["panel_hashes"],
        "dataset_version": metadata["dataset_version"],
        "source": metadata["source"],
        "training": metadata["training"],
        "constraints": metadata["constraints"],
        "perturbations_raw_output_bias": metadata["perturbations_raw_output_bias"],
        "constant_reference": metadata["constant_reference"],
        "runtime": metadata["runtime"],
        "reproduction": reproduction.to_dict(orient="records"),
        "checks": checks.to_dict(orient="records"),
        "limitations": [
            "Training Sharpe and gradients are in-sample diagnostics, not external economic validation.",
            "Sensitivity is local to the stored checkpoints and does not identify the complete causal learning mechanism.",
            "The constant and mean-proposal comparisons are descriptive; neither was refit here.",
            "Clip saturation can make distinct raw residual proposals economically equivalent in the constrained policy.",
        ],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sums = {path.relative_to(PACKAGE).as_posix(): sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(sums, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None and all("\\" not in name for name in archive.namelist())
    print(json.dumps({"archive": str(ARCHIVE), "sha256": sha256(ARCHIVE), "files": len(sums)}, indent=2))

if __name__ == "__main__":
    main()
