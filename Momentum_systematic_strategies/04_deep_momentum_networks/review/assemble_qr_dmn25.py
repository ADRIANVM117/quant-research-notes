"""Validate and package QR-DMN-25 incremental-volatility review."""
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
RUN = DMN / "review" / "qr_dmn25_run_v2"
NOTEBOOK = DMN / "notebooks" / "18_incremental_volatility_information.ipynb"
EXECUTED = RUN / "18_incremental_volatility_information.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-25-incremental-volatility-review"
ARCHIVE = ROOT / "QR-DMN-25-incremental-volatility-review.zip"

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
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-25 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    metadata = json.loads((RUN / "analysis_metadata.json").read_text(encoding="utf-8"))
    results = RUN / "results"
    features = pd.read_csv(results / "causal_features_and_labels.csv", parse_dates=["date", "label_end_date"])
    predictions = pd.read_csv(results / "oos_predictions.csv", parse_dates=["date", "label_end_date"])
    metrics = pd.read_csv(results / "metrics_by_asset_model_period.csv")
    paired = pd.read_csv(results / "incremental_error_comparison.csv")
    coefficients = pd.read_csv(results / "annual_oos_coefficients.csv")
    thresholds = pd.read_csv(results / "training_extreme_thresholds.csv")
    checks = pd.read_csv(results / "verification_checks.csv")
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert checks.result.all() and len(features) == 41050 and features.asset.nunique() == 10
    assert features.groupby("asset").size().eq(4105).all()
    assert set(predictions.model) == {"A_updated_EWMA_momentum", "B_plus_surprise"}
    assert len(predictions) == 44360 and predictions.groupby(["asset", "model"]).size().eq(2218).all()
    assert not predictions.duplicated(["asset", "model", "date"]).any()
    assert (predictions.label_end_date > predictions.date).all()
    assert predictions[["forecast_rms_vol_21", "future_rms_vol_21", "error"]].notna().all().all()
    assert len(coefficients) == 180 and len(thresholds) == 90 and len(paired) == 10
    assert metadata["lambda"] == .94 and metadata["target"].startswith("annualised realised 21-session RMS volatility")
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
    for source in [RUN / "analysis_metadata.json", RUN / "runner_status.json", DMN / "review" / "run_qr_dmn25.py", DMN / "review" / "create_qr_dmn25_notebook.py", DMN / "review" / "execute_qr_dmn25_notebook.py", Path(__file__)]:
        copy(source, PACKAGE / ("logs" if source.parent == RUN else "scripts") / source.name)

    overall = metrics.loc[metrics.period == "2018-2026"].pivot(index="asset", columns="model", values=["mae", "rmse"]).reset_index()
    overall.columns = ["_".join(column).strip("_") if isinstance(column, tuple) else column for column in overall.columns]
    summary = "# QR-DMN-25 — Incremental Volatility Forecast Information\n\n"
    summary += "Exploratory chronological out-of-sample comparison. Target: annualised realised 21-session RMS volatility, `sqrt(mean(r_{t+1:t+21}^2) * 252)`. Model A uses close-of-t updated EWMA volatility and momentum 126d. Model B adds same-day variance surprise.\n\n"
    summary += "## Incremental error comparison\n\n" + markdown_table(paired[["asset", "observations", "delta_mae_B_minus_A", "delta_rmse_B_minus_A", "block_ci90_delta_mae_low", "block_ci90_delta_mae_high", "mae_improvement_pct"]]) + "\n\n"
    summary += "Negative B-minus-A values favour B. The block-bootstrap intervals are descriptive: labels overlap and the ETFs are correlated.\n\n"
    summary += "## Full out-of-sample error levels\n\n" + markdown_table(overall) + "\n\n"
    summary += "## Interpretation boundary\n\nThe EWMA identity was verified numerically. Because surprise participates mechanically in the update, this is specifically a test of residual incremental forecasting information beyond the updated EWMA level, not a test of whether surprise relates to later risk. It is not a return prediction, trading rule or independent confirmatory test.\n"
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")

    manifest = {
        "review": "QR-DMN-25-incremental-volatility-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Chronological incremental-risk forecast comparison; no neural-network training, trading strategy, or data mutation.",
        "panel_hashes": metadata["panel_hashes"],
        "assets": metadata["assets"],
        "ewma_lambda": metadata["lambda"],
        "target": metadata["target"],
        "models": metadata["models"],
        "oos_protocol": metadata["oos"],
        "surprise_identity_max_abs_error": metadata["surprise_identity_max_abs_error"],
        "uncertainty": metadata["uncertainty"],
        "rows": {"causal_features": len(features), "oos_predictions": len(predictions), "asset_model_pairs": 20},
        "checks": checks.to_dict(orient="records"),
        "limitations": [
            "Variance surprise is observed after the same-day return and is not a pre-session return signal.",
            "The 21-session realised-RMS labels overlap; annual forecasts are causal but inference is descriptive.",
            "Ten ETFs are economically correlated and are not independent replications.",
            "The 2024-2026 segment was examined in earlier laboratories and remains exploratory.",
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
