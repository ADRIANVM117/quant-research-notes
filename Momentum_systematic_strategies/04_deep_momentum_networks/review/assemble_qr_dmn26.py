"""Validate and package QR-DMN-26 factor-conditioned diagnostics."""
import hashlib
import json
import os
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import nbformat
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn26_run_v4"
NOTEBOOK = DMN / "notebooks" / "19_factor_conditioned_momentum_risk.ipynb"
EXECUTED = RUN / "19_factor_conditioned_momentum_risk.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-26-factor-conditioned-review"
ARCHIVE = ROOT / "QR-DMN-26-factor-conditioned-review.zip"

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
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-26 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    metadata = json.loads((RUN / "analysis_metadata.json").read_text(encoding="utf-8"))
    results = RUN / "results"
    panel = pd.read_csv(results / "causal_factor_panel.csv", parse_dates=["date", "label_end_date"])
    predictions = pd.read_csv(results / "oos_predictions.csv", parse_dates=["date", "label_end_date"])
    metrics = pd.read_csv(results / "metrics_by_asset_model_period.csv")
    paired = pd.read_csv(results / "incremental_error_comparison.csv")
    coefficients = pd.read_csv(results / "annual_oos_coefficients.csv")
    thresholds = pd.read_csv(results / "training_feature_thresholds.csv")
    checks = pd.read_csv(results / "verification_checks.csv")
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert checks.result.all() and len(panel) == 7706 and panel.groupby("asset").size().eq(3853).all()
    assert panel.reconstruction_error.abs().max() < 1e-14
    assert len(predictions) == 41724 and predictions.groupby(["asset", "hypothesis", "model"]).size().eq(3477).all()
    assert not predictions.duplicated(["asset", "hypothesis", "model", "date"]).any()
    assert (predictions.label_end_date > predictions.date).all()
    assert predictions[["target", "forecast", "error"]].notna().all().all()
    assert len(coefficients) == 168 and len(thresholds) == 84 and len(paired) == 6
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
    for source in [RUN / "analysis_metadata.json", RUN / "runner_status.json", DMN / "review" / "run_qr_dmn26.py", DMN / "review" / "create_qr_dmn26_notebook.py", DMN / "review" / "execute_qr_dmn26_notebook.py", Path(__file__)]:
        copy(source, PACKAGE / ("logs" if source.parent == RUN else "scripts") / source.name)

    summary = "# QR-DMN-26 — Factor-Conditioned Momentum & Risk Information\n\n"
    summary += "Exploratory causal-factor attribution and annual chronological out-of-sample error comparison for XLE and XLF. The 252-session OLS intercept is included in the systematic component. Factors observed at close on t are used only to attribute the realised t return.\n\n"
    summary += "## Incremental out-of-sample comparison\n\n" + markdown_table(paired[["asset", "hypothesis", "target_name", "observations", "delta_mae_B_minus_A", "delta_rmse_B_minus_A", "block_ci90_delta_mae_low", "block_ci90_delta_mae_high", "mae_improvement_pct"]]) + "\n\n"
    summary += "Negative B-minus-A values favour the factor feature. Bootstrap intervals use fixed circular 21-session blocks and are descriptive because labels overlap.\n\n"
    late = metrics.loc[metrics.period.eq("2024-2026"), ["asset", "hypothesis", "target_name", "model", "observations", "mae", "rmse", "bias"]]
    summary += "## 2024–2026 descriptive segment\n\n" + markdown_table(late) + "\n\n"
    summary += "## Interpretation boundary\n\nAttribution, statistical incremental information, and out-of-sample forecast error are distinct from economic utility. The residual can reflect stale betas, omitted factors, or noise; the results do not establish an idiosyncratic trading signal or a profitable policy.\n"
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
    manifest = {
        "review": "QR-DMN-26-factor-conditioned-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "git": {"branch": branch, "head": head},
        "scope": "Causal factor attribution and out-of-sample information diagnostic only; no DMN training, strategy, provider query, or dataset mutation.",
        "panel_hashes": metadata["panel_hashes"],
        "dataset_version": metadata["freeze_manifest_dataset_version"],
        "assets": metadata["assets"],
        "factors": metadata["factors"],
        "rolling_ols": metadata["rolling_ols"],
        "targets": metadata["targets"],
        "models": metadata["models"],
        "oos_protocol": metadata["oos"],
        "reconstruction_max_abs_error": metadata["reconstruction_max_abs_error"],
        "uncertainty": metadata["uncertainty"],
        "rows": {"causal_factor_panel": len(panel), "oos_predictions": len(predictions), "asset_hypothesis_model_pairs": 12},
        "checks": checks.to_dict(orient="records"),
        "limitations": [
            "Contemporaneous factors permit attribution only after their close-of-session returns are observed.",
            "The 21-session labels overlap; block-bootstrap uncertainty is descriptive rather than confirmatory.",
            "XLE and XLF are not independent replications and 2024-2026 was examined in previous laboratories.",
            "A factor-residual component need not be pure idiosyncratic information.",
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
