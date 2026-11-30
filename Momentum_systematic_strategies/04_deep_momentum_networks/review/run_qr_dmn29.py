"""QR-DMN-29 — frozen-panel XLF downside-risk forecast with bond information."""
import hashlib
import json
import math
import os
import platform
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn29_run"
RESULTS = RUN / "results"
FIGURES = RUN / "figures"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
LAMBDA, WARMUP, HORIZON = .94, 20, 21
EVALUATION_YEARS = list(range(2018, 2027))
RIDGE_ALPHA = 1.0  # Fixed before results; applied equally to the two standardized specifications.
BOOTSTRAP_REPLICATES, BOOTSTRAP_BLOCK, BOOTSTRAP_SEED = 500, 21, 42
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.to_csv(temporary, index=False)
    os.replace(temporary, path)


def atomic_json(value, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    os.replace(temporary, path)


def status(state, **details):
    atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **details}, RUN / "runner_status.json")


def period(date):
    return "2018–2020" if date.year <= 2020 else ("2021–2023" if date.year <= 2023 else "2024–2026")


def build_features(prices):
    frame = prices[["date", "XLF", "SPY", "TLT", "SHY"]].copy()
    frame["xlf_return"] = frame.XLF.pct_change()
    frame["xlf_momentum_126"] = np.log(frame.XLF / frame.XLF.shift(126))
    frame["spy_momentum_21"] = np.log(frame.SPY / frame.SPY.shift(21))
    frame["bond_relative_momentum_21"] = np.log(frame.TLT / frame.TLT.shift(21)) - np.log(frame.SHY / frame.SHY.shift(21))
    returns = frame.xlf_return.to_numpy(float)
    updated = np.full(len(frame), np.nan)
    first = np.flatnonzero(np.isfinite(returns))[0]
    initial = first + WARMUP - 1
    updated[initial] = np.mean(returns[first:initial + 1] ** 2)
    for index in range(initial + 1, len(frame)):
        updated[index] = LAMBDA * updated[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    frame["xlf_ewma_vol_annual"] = np.sqrt(updated * 252)
    labels, label_dates = [], []
    for index in range(len(frame)):
        future = returns[index + 1:index + 1 + HORIZON]
        if len(future) == HORIZON and np.isfinite(future).all():
            labels.append(np.sqrt(252 / HORIZON * np.square(np.minimum(future, 0.0)).sum()))
            label_dates.append(frame.date.iloc[index + HORIZON])
        else:
            labels.append(np.nan)
            label_dates.append(pd.NaT)
    frame["future_downside_rms_21"] = labels
    frame["label_end_date"] = label_dates
    feature_names = ["xlf_momentum_126", "xlf_ewma_vol_annual", "spy_momentum_21", "bond_relative_momentum_21"]
    return frame.dropna(subset=feature_names + ["future_downside_rms_21", "label_end_date"]).reset_index(drop=True)


def ridge_forecast(train, test, features):
    mean = train[features].mean()
    std = train[features].std(ddof=0).clip(lower=1e-12)
    x_train = ((train[features] - mean) / std).to_numpy(float)
    x_test = ((test[features] - mean) / std).to_numpy(float)
    design = np.column_stack((np.ones(len(train)), x_train))
    penalty = np.diag(np.r_[0.0, np.repeat(RIDGE_ALPHA, len(features))])
    coefficients = np.linalg.solve(design.T @ design + penalty, design.T @ train.future_downside_rms_21.to_numpy(float))
    forecast = np.column_stack((np.ones(len(test)), x_test)) @ coefficients
    return np.maximum(forecast, 0.0), coefficients, mean, std


def block_ci(values):
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws, size = [], len(values)
    for _ in range(BOOTSTRAP_REPLICATES):
        indexes = []
        while len(indexes) < size:
            start = rng.integers(0, size)
            indexes.extend((start + np.arange(BOOTSTRAP_BLOCK)) % size)
        draws.append(values[np.asarray(indexes[:size])].mean())
    return tuple(np.quantile(draws, [.05, .95]))


def main():
    if RUN.exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence: {RUN}")
    try:
        RUN.mkdir(parents=True)
        status("running")
        freeze = json.loads((PANEL / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        manifest = json.loads((PANEL / "PANEL_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: sha256(PANEL / name) for name in EXPECTED}
        assert hashes == EXPECTED and all(manifest["matrix_sha256"][name] == digest for name, digest in hashes.items())
        assert "BIL" in freeze["excluded"]
        prices = pd.DataFrame(pl.read_parquet(PANEL / "main_adjusted_close.parquet").sort("session_date").to_dicts()).rename(columns={"session_date": "date"})
        prices.date = pd.to_datetime(prices.date)
        assert prices[["XLF", "SPY", "TLT", "SHY"]].notna().all().all()
        panel = build_features(prices)
        predictions, coefficients, thresholds = [], [], []
        models = {
            "A_XLF_SPY_context": ["xlf_momentum_126", "xlf_ewma_vol_annual", "spy_momentum_21"],
            "B_plus_bond_relative": ["xlf_momentum_126", "xlf_ewma_vol_annual", "spy_momentum_21", "bond_relative_momentum_21"],
        }
        for year in EVALUATION_YEARS:
            cutoff = pd.Timestamp(f"{year - 1}-12-31")
            train = panel.loc[panel.label_end_date <= cutoff].copy()
            test = panel.loc[(panel.date >= pd.Timestamp(f"{year}-01-01")) & (panel.date <= pd.Timestamp(f"{year}-12-31"))].copy()
            assert len(train) > 0 and len(test) > 0 and (train.label_end_date <= cutoff).all()
            threshold = train.future_downside_rms_21.quantile(.95)
            thresholds.append({"evaluation_year": year, "training_observations": len(train), "downside_rms_q95_training": threshold})
            for name, features in models.items():
                forecast, beta, mean, std = ridge_forecast(train, test, features)
                output = test[["date", "label_end_date", "future_downside_rms_21", "xlf_momentum_126", "xlf_ewma_vol_annual", "spy_momentum_21", "bond_relative_momentum_21"]].copy()
                output.insert(0, "evaluation_year", year)
                output.insert(1, "model", name)
                output["forecast_downside_rms_21"] = forecast
                output["error"] = output.forecast_downside_rms_21 - output.future_downside_rms_21
                output["absolute_error"] = output.error.abs()
                predictions.append(output)
                coefficient_row = {"evaluation_year": year, "model": name, "train_observations": len(train), "test_observations": len(test), "ridge_alpha": RIDGE_ALPHA}
                coefficient_row.update({f"coef_{label}": value for label, value in zip(["intercept"] + features, beta)})
                coefficients.append(coefficient_row)
        prediction = pd.concat(predictions, ignore_index=True)
        threshold = pd.DataFrame(thresholds)
        prediction = prediction.merge(threshold, on="evaluation_year", validate="many_to_one")
        prediction["period"] = prediction.date.map(period)
        prediction["extreme_downside_label"] = prediction.future_downside_rms_21 >= prediction.downside_rms_q95_training
        assert not prediction.duplicated(["model", "date"]).any()
        assert (prediction.label_end_date > prediction.date).all()
        assert np.isfinite(prediction.forecast_downside_rms_21).all()

        metrics = []
        for keys, item in prediction.groupby(["model", "period"], sort=False):
            metrics.append({"model": keys[0], "period": keys[1], "observations": len(item), "mae": item.absolute_error.mean(), "rmse": np.sqrt(np.mean(item.error ** 2)), "bias": item.error.mean()})
        metrics = pd.DataFrame(metrics)
        paired_rows = []
        for group, item in prediction.groupby("period", sort=False):
            base = item.loc[item.model.eq("A_XLF_SPY_context")].set_index("date")
            bond = item.loc[item.model.eq("B_plus_bond_relative")].set_index("date")
            joined = bond.join(base[["absolute_error", "error"]], lsuffix="_B", rsuffix="_A", validate="one_to_one")
            delta = joined.absolute_error_B - joined.absolute_error_A
            low, high = block_ci(delta)
            extreme = joined.extreme_downside_label
            paired_rows.append({"period": group, "observations": len(joined), "delta_mae_B_minus_A": delta.mean(), "delta_rmse_B_minus_A": np.sqrt(np.mean(joined.error_B ** 2)) - np.sqrt(np.mean(joined.error_A ** 2)), "block_ci90_delta_mae_low": low, "block_ci90_delta_mae_high": high, "mae_improvement_pct": 100 * (1 - joined.absolute_error_B.mean() / joined.absolute_error_A.mean()), "extreme_observations": int(extreme.sum()), "delta_mae_extreme_B_minus_A": (joined.loc[extreme, "absolute_error_B"] - joined.loc[extreme, "absolute_error_A"]).mean(), "delta_mae_nonextreme_B_minus_A": (joined.loc[~extreme, "absolute_error_B"] - joined.loc[~extreme, "absolute_error_A"]).mean()})
        paired = pd.DataFrame(paired_rows)
        overall = prediction.loc[prediction.model.eq("A_XLF_SPY_context")].set_index("date").join(prediction.loc[prediction.model.eq("B_plus_bond_relative")].set_index("date")[["absolute_error", "error"]], rsuffix="_B", validate="one_to_one")
        full_delta = overall.absolute_error_B - overall.absolute_error
        full_low, full_high = block_ci(full_delta)
        overall_row = pd.DataFrame([{"period": "2018–2026", "observations": len(overall), "delta_mae_B_minus_A": full_delta.mean(), "delta_rmse_B_minus_A": np.sqrt(np.mean(overall.error_B ** 2)) - np.sqrt(np.mean(overall.error ** 2)), "block_ci90_delta_mae_low": full_low, "block_ci90_delta_mae_high": full_high, "mae_improvement_pct": 100 * (1 - overall.absolute_error_B.mean() / overall.absolute_error.mean()), "extreme_observations": int(overall.extreme_downside_label.sum()), "delta_mae_extreme_B_minus_A": (overall.loc[overall.extreme_downside_label, "absolute_error_B"] - overall.loc[overall.extreme_downside_label, "absolute_error"]).mean(), "delta_mae_nonextreme_B_minus_A": (overall.loc[~overall.extreme_downside_label, "absolute_error_B"] - overall.loc[~overall.extreme_downside_label, "absolute_error"]).mean()}])
        paired = pd.concat([paired, overall_row], ignore_index=True)

        checks = pd.DataFrame([
            {"check": "frozen panel SHA-256 matches both manifests", "result": True},
            {"check": "BIL is excluded", "result": True},
            {"check": "features known at decision close t", "result": True},
            {"check": "downside label uses returns t+1 through t+21", "result": True},
            {"check": "every training label completed by its annual cutoff", "result": True},
            {"check": "both models use identical annual test dates", "result": True},
            {"check": "normalization is fit on each training set only", "result": True},
            {"check": "same fixed ridge penalty for models A and B", "result": True},
            {"check": "OOS predictions unique by model and decision date", "result": True},
            {"check": "all forecasts finite and non-negative", "result": True},
        ])
        for frame, name in [(panel, "causal_features_labels.csv"), (prediction, "oos_predictions.csv"), (pd.DataFrame(coefficients), "annual_oos_coefficients.csv"), (metrics, "metrics_by_period.csv"), (paired, "paired_error_comparison.csv"), (threshold, "training_extreme_thresholds.csv"), (checks, "verification_checks.csv")]:
            atomic_csv(frame, RESULTS / name)

        FIGURES.mkdir(parents=True, exist_ok=True)
        fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
        plot = paired.loc[paired.period.ne("2018–2026")].copy()
        axes[0].bar(plot.period, plot.delta_mae_B_minus_A)
        axes[0].axhline(0, color="black", lw=.7)
        axes[0].set(title="Modelo B menos A: MAE OOS", ylabel="diferencia de MAE", xlabel="periodo")
        focus = prediction.loc[(prediction.evaluation_year == 2024)].copy()
        for name, item in focus.groupby("model", sort=False):
            axes[1].plot(item.date, item.forecast_downside_rms_21, label=name, alpha=.85)
        actual = focus.loc[focus.model.eq("A_XLF_SPY_context")]
        axes[1].plot(actual.date, actual.future_downside_rms_21, color="black", lw=.8, label="downside RMS realizado")
        axes[1].set(title="XLF 2024 — pronóstico OOS de downside RMS 21d", xlabel="fecha de decisión", ylabel="volatilidad anualizada")
        axes[1].legend(fontsize=7)
        fig.savefig(FIGURES / "oos_bond_information_comparison.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        summary = [
            "# QR-DMN-29 — Cross-Asset Bond-to-Equity Risk Information", "",
            "Variable predefinida: log(TLT_t/TLT_{t-21}) − log(SHY_t/SHY_{t-21}). No representa una pendiente observada de la curva.",
            "Objetivo: downside RMS anualizada de XLF durante t+1...t+21; es semivolatilidad negativa, no CVaR ni drawdown.", "",
            "## Métricas OOS", "", "```text\n" + metrics.round(6).to_string(index=False) + "\n```", "",
            "## Comparación B − A con bootstrap circular de bloques de 21 sesiones", "", "```text\n" + paired.round(6).to_string(index=False) + "\n```", "",
            "## Verificaciones", "", "```text\n" + checks.to_string(index=False) + "\n```", "",
            "La evaluación es exploratoria: una asociación predictiva o una reducción de error no demuestra utilidad de trading ni retorno adicional de una DMN.",
        ]
        (RUN / "RESULTS_SUMMARY.md").write_text("\n".join(summary), encoding="utf-8")
        metadata = {
            "analysis": "QR-DMN-29: XLF downside-risk forecast from own state, SPY context and pre-specified bond relative momentum",
            "dataset_version": freeze["dataset_version"], "panel_hashes": hashes,
            "instruments": {"target": "XLF", "context": ["SPY", "TLT", "SHY"], "excluded": ["BIL"]},
            "feature": "bond_relative_momentum_21 = log(TLT_t/TLT_t-21) - log(SHY_t/SHY_t-21)",
            "target": "sqrt((252 / 21) * sum(min(r_{t+1:t+21}, 0)^2))",
            "models": models, "ridge_alpha_fixed": RIDGE_ALPHA,
            "evaluation": "expanding annual OOS 2018-2026; training rows require label_end_date <= previous calendar year end",
            "uncertainty": {"method": "circular block bootstrap of paired absolute-error differential", "block_sessions": BOOTSTRAP_BLOCK, "replicates": BOOTSTRAP_REPLICATES, "seed": BOOTSTRAP_SEED, "interval": "90%"},
            "runtime": {"python": sys.version, "numpy": np.__version__, "pandas": pd.__version__, "platform": platform.platform()},
            "exploratory": True,
        }
        atomic_json(metadata, RUN / "analysis_metadata.json")
        status("completed", exit_code=0, predictions=int(len(prediction)), evaluation_years=EVALUATION_YEARS)
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True)
        (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise


if __name__ == "__main__":
    main()
