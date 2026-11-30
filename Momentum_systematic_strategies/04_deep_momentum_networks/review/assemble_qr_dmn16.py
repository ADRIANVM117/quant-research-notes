"""Assemble the read-only review package for QR-DMN-16 after a successful run."""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import torch


ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
REVIEW = DMN / "review"
RUN = REVIEW / "qr_dmn16_run"
NOTEBOOK = DMN / "notebooks" / "09_training_stability.ipynb"
EXECUTED = RUN / "09_training_stability.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-16-training-stability-review"
ARCHIVE = ROOT / "QR-DMN-16-training-stability-review.zip"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def metrics(group: pd.DataFrame) -> pd.Series:
    net = group["net"].to_numpy(float)
    nav = np.r_[1.0, np.cumprod(1.0 + net)]
    years = len(net) / 252
    return pd.Series({
        "n_sessions": len(net),
        "net_compound_return": nav[-1] - 1.0,
        "annualized_return": nav[-1] ** (1 / years) - 1 if years else np.nan,
        "annualized_volatility": np.std(net, ddof=1) * np.sqrt(252),
        "sharpe_net": np.mean(net) / np.std(net, ddof=1) * np.sqrt(252),
        "max_drawdown": np.min(nav / np.maximum.accumulate(nav) - 1.0),
        "mean_exposure": group["position"].mean(),
        "turnover": group["turnover"].sum(),
        "costs": group["costs"].sum(),
        "gross_return_sum": group["gross"].sum(),
        "net_return_sum": group["net"].sum(),
    })


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def markdown_table(frame: pd.DataFrame, percent: list[str] | None = None) -> str:
    shown = frame.copy()
    for name in percent or []:
        if name in shown:
            shown[name] = shown[name].map(lambda value: f"{value:.3%}")
    for name in shown.columns:
        if pd.api.types.is_float_dtype(shown[name]) and name not in (percent or []):
            shown[name] = shown[name].map(lambda value: f"{value:.4f}")
    columns = list(shown.columns)
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    rows = ["| " + " | ".join(str(value) for value in row) + " |" for row in shown.itertuples(index=False, name=None)]
    return "\n".join([header, divider, *rows])


def copy(relative: Path, target: Path) -> None:
    destination = PACKAGE / target / relative.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(relative, destination)


def main() -> None:
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    require(status.get("state") == "completed" and status.get("exit_code") == 0, "runner did not finish cleanly")
    require(EXECUTED.exists(), "executed notebook is missing")
    for name, expected in EXPECTED.items():
        require(sha256(PANEL / name) == expected, f"panel hash mismatch: {name}")

    cycles = sorted(RUN.glob("condition_*.csv"))
    require(len(cycles) == 18, f"expected 18 intermediate files, found {len(cycles)}")
    daily = pd.read_csv(RUN / "daily_all.csv", parse_dates=["decision_date", "return_date"])
    require(len(daily) == 2 * 3 * 3 * 723, "unexpected daily result count")
    keys = ["condition", "seed", "strategy", "return_date"]
    require(not daily.duplicated(keys).any(), "duplicate strategy-return dates")
    require(daily.groupby(["condition", "seed", "strategy"]).size().eq(723).all(), "each strategy must have 723 returns")
    require(np.allclose(daily["net"], daily["gross"] - daily["costs"], rtol=0, atol=1e-15), "net identity failed")
    require(daily["return_date"].min() == pd.Timestamp("2024-01-02"), "wrong first return")
    require(daily["return_date"].max() == pd.Timestamp("2026-11-17"), "wrong last return")

    model_log = pd.read_csv(RUN / "model_log.csv")
    require(len(model_log) == 18, "expected 18 training logs")
    require((model_log["lstm_recurrent_gradient_norm_after_first_update"] > 0).all(), "zero recurrent gradient observed")

    summary = daily.groupby(["condition", "seed", "strategy"], sort=True).apply(metrics, include_groups=False).reset_index()
    dispersion = summary.groupby(["condition", "strategy"], sort=True).agg(
        sharpe_mean=("sharpe_net", "mean"), sharpe_std=("sharpe_net", "std"),
        compound_mean=("net_compound_return", "mean"), compound_std=("net_compound_return", "std"),
        exposure_mean=("mean_exposure", "mean"), turnover_mean=("turnover", "mean"),
    ).reset_index()
    pairs: list[dict[str, object]] = []
    for condition in sorted(daily.condition.unique()):
        for seed in sorted(daily.seed.unique()):
            sample = daily.query("condition == @condition and seed == @seed")
            ff = sample.loc[sample.strategy == "Feedforward"].set_index("return_date")
            lstm = sample.loc[sample.strategy == "LSTM"].set_index("return_date")
            delta = lstm["net"] - ff["net"]
            pairs.append({"condition": condition, "seed": seed,
                          "mean_daily_lstm_minus_ff_bps": delta.mean() * 10_000,
                          "std_daily_lstm_minus_ff_bps": delta.std(ddof=1) * 10_000,
                          "net_return_correlation": lstm["net"].corr(ff["net"]),
                          "mean_abs_position_difference": (lstm["position"] - ff["position"]).abs().mean()})
    pair_summary = pd.DataFrame(pairs)

    ba: list[dict[str, object]] = []
    for seed in sorted(daily.seed.unique()):
        for strategy in ["Feedforward", "LSTM"]:
            a = daily.loc[(daily["condition"].str.startswith("A")) & (daily["seed"] == seed) & (daily["strategy"] == strategy)].set_index("return_date")
            b = daily.loc[(daily["condition"].str.startswith("B")) & (daily["seed"] == seed) & (daily["strategy"] == strategy)].set_index("return_date")
            delta = b["net"] - a["net"]
            ba.append({"seed": seed, "strategy": strategy,
                       "mean_daily_B_minus_A_bps": delta.mean() * 10_000,
                       "std_daily_B_minus_A_bps": delta.std(ddof=1) * 10_000,
                       "return_correlation": b["net"].corr(a["net"]),
                       "mean_abs_position_difference": (b["position"] - a["position"]).abs().mean()})
    ba_summary = pd.DataFrame(ba)

    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    PACKAGE.mkdir()
    (PACKAGE / "notebooks").mkdir()
    (PACKAGE / "results").mkdir()
    (PACKAGE / "logs").mkdir()
    (PACKAGE / "scripts").mkdir()
    shutil.copy2(EXECUTED, NOTEBOOK)
    shutil.copy2(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for path in [RUN / "daily_all.csv", RUN / "model_log.csv", *cycles]:
        shutil.copy2(path, PACKAGE / "results" / path.name)
    summary.to_csv(PACKAGE / "results" / "metrics_by_condition_seed_strategy.csv", index=False)
    dispersion.to_csv(PACKAGE / "results" / "seed_dispersion.csv", index=False)
    pair_summary.to_csv(PACKAGE / "results" / "lstm_minus_feedforward_daily_dispersion.csv", index=False)
    ba_summary.to_csv(PACKAGE / "results" / "history_B_minus_A_daily_dispersion.csv", index=False)
    for path in [RUN / "runner_status.json", RUN / "progress.json", RUN / "runner_progress.json", RUN / "persistence_fixture.executed.ipynb"]:
        if path.exists():
            shutil.copy2(path, PACKAGE / "logs" / path.name)
    for path in [REVIEW / "create_qr_dmn16_notebook.py", REVIEW / "run_qr_dmn16.py", REVIEW / "test_qr_dmn16_persistence.py", Path(__file__)]:
        shutil.copy2(path, PACKAGE / "scripts" / path.name)

    results = "\n".join([
        "# QR-DMN-16 — Training Stability",
        "",
        "La evaluación 2024–2026 es exploratoria y ya había sido examinada. Estas tablas describen sensibilidad a inicialización y a historia adicional; no seleccionan una semilla ni validan una estrategia.",
        "",
        "## Métricas por condición, semilla y política",
        "",
        markdown_table(summary, ["net_compound_return", "annualized_return", "annualized_volatility", "max_drawdown", "mean_exposure", "costs"]),
        "",
        "## Dispersión entre semillas",
        "",
        markdown_table(dispersion, ["compound_mean", "compound_std", "exposure_mean"]),
        "",
        "## Diferencial diario LSTM − Feedforward",
        "",
        markdown_table(pair_summary),
        "",
        "## Diferencial diario B − A",
        "",
        markdown_table(ba_summary),
        "",
        "Los archivos CSV contienen los retornos, posiciones, turnover y costes por sesión para reconstruir estas métricas.",
        "",
    ])
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(results, encoding="utf-8")

    manifest = {
        "review": "QR-DMN-16-training-stability-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "A/B, Feedforward/LSTM, seeds 42/101/202; no model selection",
        "panel_hashes": EXPECTED,
        "notebook": str(NOTEBOOK.relative_to(ROOT)).replace("\\", "/"),
        "environment": {"python": sys.version, "numpy": np.__version__, "pytorch": torch.__version__, "platform": platform.platform()},
        "checks": {"intermediate_runs": 18, "network_trainings": 36, "daily_rows": int(len(daily)), "returns_per_strategy": 723,
                   "first_return_date": str(daily.return_date.min().date()), "last_return_date": str(daily.return_date.max().date()),
                   "unique_condition_seed_strategy_return_date": True, "net_equals_gross_minus_cost": True,
                   "nonzero_lstm_recurrent_gradient": True, "atomic_intermediate_results": True},
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    files = [path for path in PACKAGE.rglob("*") if path.is_file()]
    file_hashes = {str(path.relative_to(PACKAGE)).replace("\\", "/"): sha256(path) for path in sorted(files)}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(file_hashes, indent=2), encoding="utf-8")
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"QR-DMN-16-training-stability-review/{path.relative_to(PACKAGE).as_posix()}")
    with zipfile.ZipFile(ARCHIVE) as archive:
        require(archive.testzip() is None, "zip integrity failure")
        require(all("\\" not in item.filename for item in archive.infolist()), "non-portable zip path")
    print(json.dumps({"archive": str(ARCHIVE), "sha256": sha256(ARCHIVE), "daily_rows": len(daily), "model_logs": len(model_log)}, indent=2))


if __name__ == "__main__":
    main()
