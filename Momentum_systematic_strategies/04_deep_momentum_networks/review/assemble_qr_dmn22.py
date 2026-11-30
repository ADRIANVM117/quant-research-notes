"""Validate and package QR-DMN-22 without altering prior research outputs."""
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
RUN = DMN / "review" / "qr_dmn22_run"
SOURCE = DMN / "review" / "qr_dmn20_run"
NOTEBOOK = DMN / "notebooks" / "15_exposure_bias_ablation.ipynb"
EXECUTED = RUN / "15_exposure_bias_ablation.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-22-exposure-bias-review"
ARCHIVE = ROOT / "QR-DMN-22-exposure-bias-review.zip"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(source, target)


def md_table(frame, digits=4):
    output = ["| " + " | ".join(frame.columns) + " |", "| " + " | ".join(["---"] * len(frame.columns)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        output.append("| " + " | ".join(f"{x:.{digits}f}" if isinstance(x, float) else str(x) for x in row) + " |")
    return "\n".join(output)


def main():
    if PACKAGE.exists() or ARCHIVE.exists(): raise FileExistsError("Refusing to overwrite QR-DMN-22 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    meta = json.loads((RUN / "analysis_metadata.json").read_text(encoding="utf-8"))
    assert status["state"] == "completed" and status["exit_code"] == 0
    daily = pd.read_csv(RUN / "results" / "daily_results.csv")
    metrics = pd.read_csv(RUN / "results" / "metrics.csv")
    params = pd.read_csv(RUN / "results" / "control_parameters.csv")
    paired = pd.read_csv(RUN / "results" / "paired_daily_differences.csv")
    attribution = pd.read_csv(RUN / "results" / "attribution_by_state.csv")
    checks = pd.read_csv(RUN / "results" / "verification_checks.csv")
    source_daily = SOURCE / "results" / "daily_all.csv"
    assert len(daily) == 4338 and checks.result.all()
    assert daily.groupby(["strategy", "seed"]).size().eq(723).all()
    assert not daily.duplicated(["strategy", "seed", "return_date"]).any()
    assert (daily.loc[daily.is_bridge, ["turnover", "costs"]].abs() <= 1e-15).all().all()
    assert (params.alpha_cash.abs() <= .20).all() and (params.alpha_long.abs() <= .20).all()
    assert len(paired) == 9 and len(attribution) == 10
    assert meta["source_lstm_rows"] == 2169 and sha(source_daily)
    nb = nbformat.read(EXECUTED, as_version=4); code = [cell for cell in nb.cells if cell.cell_type == "code"]
    assert len(code) == 3 and all(cell.execution_count is not None for cell in code)
    assert not any(output.output_type == "error" for cell in code for output in cell.get("outputs", []))

    PACKAGE.mkdir(); copy(EXECUTED, NOTEBOOK); copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for path in (RUN / "results").glob("*.csv"): copy(path, PACKAGE / "results" / path.name)
    for path in (RUN / "figures").glob("*.png"): copy(path, PACKAGE / "figures" / path.name)
    sources = [RUN / "analysis_metadata.json", RUN / "runner_status.json", DMN / "review" / "run_qr_dmn22.py", DMN / "review" / "create_qr_dmn22_notebook.py", DMN / "review" / "execute_qr_dmn22_notebook.py", Path(__file__)]
    for path in sources: copy(path, PACKAGE / ("logs" if path.parent == RUN else "scripts") / path.name)

    ltm = metrics.loc[metrics.strategy == "LSTM"].copy()
    controls = metrics.loc[metrics.strategy != "LSTM"].copy()
    ltm_mean = ltm.drop(columns="seed").groupby("strategy", as_index=False).mean(numeric_only=True)
    summary_metrics = pd.concat([controls, ltm_mean], ignore_index=True)
    summary = """# QR-DMN-22 - Exposure Bias versus Temporal Policy Value

Exploratory ablation prompted by already-observed results. The three chronological LSTM paths are read directly from QR-DMN-20; they were not retrained or replaced. Constant and long/cash controls are the only newly fitted models, and their parameters use only SPY, QQQ, IWM, IWD, IWF and XLE in each expanding cycle.

## Economic metrics

""" + md_table(summary_metrics) + """

## Learned control residuals

""" + md_table(params) + """

## Attribution by baseline state

""" + md_table(attribution) + """

The controls learn residuals near +11.7 percentage points. They therefore test whether a general exposure uplift captures a material share of the historical LSTM behavior. Comparisons remain exploratory: XLF and 2024-2026 were already examined, and the ablation does not establish alpha or select a deployable policy.
"""
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")
    manifest = {"review": "QR-DMN-22-exposure-bias-review", "created_utc": datetime.now(timezone.utc).isoformat(), "scope": "Exploratory constant/state residual controls versus frozen chronological QR-DMN-20 LSTMs.", "panel_hashes": meta["panel_hashes"], "source": {"qr_dmn20_daily_sha256": sha(source_daily), "lstm_rows_reused": 2169, "lstm_seeds": [42, 101, 202]}, "controls": {"strategies": ["Constant", "State"], "cycles": ["2024", "2025", "2026"], "training_assets": ["SPY", "QQQ", "IWM", "IWD", "IWF", "XLE"], "held_out": "XLF", "epochs": 80, "learning_rate": .01, "cost_per_turnover": .0005, "residual_limit": .20}, "checks": checks.to_dict(orient="records"), "limitations": ["Ablation motivated by prior results and evaluated on previously examined years.", "The LSTM seed dispersion does not supply independent confirmation.", "Controls diagnose exposure bias; they do not isolate a unique causal source of LSTM behavior."]}
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sums = {path.relative_to(PACKAGE).as_posix(): sha(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(sums, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file(): archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive: assert archive.testzip() is None and all("\\" not in x for x in archive.namelist())
    print(json.dumps({"archive": str(ARCHIVE), "sha256": sha(ARCHIVE), "files": len(sums)}, indent=2))


if __name__ == "__main__": main()
