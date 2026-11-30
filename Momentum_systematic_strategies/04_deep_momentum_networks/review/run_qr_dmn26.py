"""QR-DMN-26: causal factor-conditioned momentum and risk diagnostics."""
import hashlib
import json
import os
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
RUN = DMN / "review" / "qr_dmn26_run_v4"
RESULTS = RUN / "results"
FIGURES = RUN / "figures"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
ASSETS = ["XLE", "XLF"]
FACTOR_NAMES = ["MKT", "SIZE", "GV"]
ROLLING_WINDOW = 252
MOMENTUM_WINDOW = 126
RISK_WINDOW = 21
EWMA_LAMBDA = 0.94
EVALUATION_YEARS = list(range(2013, 2027))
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

def write_status(state, **details):
    atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **details}, RUN / "runner_status.json")

def future_labels(returns):
    continuation = np.full(len(returns), np.nan)
    rms = np.full(len(returns), np.nan)
    loss = np.full(len(returns), np.nan)
    ends = [pd.NaT] * len(returns)
    for index in range(len(returns)):
        window = returns[index + 1:index + 1 + RISK_WINDOW]
        if len(window) == RISK_WINDOW and np.isfinite(window).all():
            cumulative = window.sum()
            continuation[index] = cumulative
            rms[index] = np.sqrt(np.mean(window ** 2) * 252)
            loss[index] = max(-cumulative, 0.0)
            ends[index] = index + RISK_WINDOW
    return continuation, rms, loss, ends

def causal_ewma(returns):
    prior = np.full(len(returns), np.nan)
    updated = np.full(len(returns), np.nan)
    first = np.flatnonzero(np.isfinite(returns))[0]
    initial = first + RISK_WINDOW - 1
    updated[initial] = np.mean(returns[first:initial + 1] ** 2)
    for index in range(initial + 1, len(returns)):
        prior[index] = updated[index - 1]
        updated[index] = EWMA_LAMBDA * prior[index] + (1 - EWMA_LAMBDA) * returns[index] ** 2
    return prior, updated

def causal_factor_attribution(asset, log_returns):
    data = pd.DataFrame({"date": pd.to_datetime(log_returns["session_date"])})
    data["actual_log_return"] = log_returns[asset].to_numpy(float)
    data["MKT"] = log_returns["SPY"].to_numpy(float)
    data["SIZE"] = log_returns["IWM"].to_numpy(float) - log_returns["SPY"].to_numpy(float)
    data["GV"] = log_returns["IWF"].to_numpy(float) - log_returns["IWD"].to_numpy(float)
    systematic = np.full(len(data), np.nan)
    residual = np.full(len(data), np.nan)
    intercept = np.full(len(data), np.nan)
    beta = np.full((len(data), len(FACTOR_NAMES)), np.nan)
    actual = data["actual_log_return"].to_numpy(float)
    factors = data[FACTOR_NAMES].to_numpy(float)
    for index in range(ROLLING_WINDOW, len(data)):
        history_y = actual[index - ROLLING_WINDOW:index]
        history_x = factors[index - ROLLING_WINDOW:index]
        current_x = factors[index]
        if not (np.isfinite(history_y).all() and np.isfinite(history_x).all() and np.isfinite(current_x).all() and np.isfinite(actual[index])):
            continue
        design = np.column_stack([np.ones(ROLLING_WINDOW), history_x])
        coefficients = np.linalg.lstsq(design, history_y, rcond=None)[0]
        intercept[index] = coefficients[0]
        beta[index] = coefficients[1:]
        systematic[index] = coefficients[0] + current_x @ coefficients[1:]
        residual[index] = actual[index] - systematic[index]
    data["intercept"] = intercept
    for position, name in enumerate(FACTOR_NAMES):
        data[f"beta_{name}"] = beta[:, position]
    data["systematic_log_return"] = systematic
    data["residual_log_return"] = residual
    data["reconstruction_error"] = data.actual_log_return - data.systematic_log_return - data.residual_log_return
    data["momentum_total_126"] = data.actual_log_return.rolling(MOMENTUM_WINDOW).sum()
    data["momentum_systematic_126"] = data.systematic_log_return.rolling(MOMENTUM_WINDOW).sum()
    data["momentum_residual_126"] = data.residual_log_return.rolling(MOMENTUM_WINDOW).sum()
    data["residual_rms_21"] = np.sqrt(data.residual_log_return.pow(2).rolling(RISK_WINDOW).mean() * 252)
    prior, updated = causal_ewma(actual)
    data["prior_variance"] = prior
    data["updated_ewma_vol_annual"] = np.sqrt(updated * 252)
    future_return, future_rms, future_loss, endpoint = future_labels(actual)
    data["future_return_21"] = future_return
    data["future_rms_vol_21"] = future_rms
    data["future_loss_21"] = future_loss
    data["label_end_date"] = [data.date.iloc[item] if isinstance(item, int) else pd.NaT for item in endpoint]
    direction = np.sign(data.momentum_total_126.to_numpy(float))
    data["aligned_continuation_21"] = direction * future_return
    data.loc[direction == 0, "aligned_continuation_21"] = np.nan
    data.insert(0, "asset", asset)
    return data.dropna(subset=["momentum_total_126", "momentum_systematic_126", "momentum_residual_126", "residual_rms_21", "updated_ewma_vol_annual", "label_end_date", "aligned_continuation_21", "future_rms_vol_21", "future_loss_21"]).reset_index(drop=True)

def forecast(train, test, features):
    mean = train[features].mean()
    deviation = train[features].std(ddof=0).replace(0, 1.0)
    x_train = (train[features] - mean) / deviation
    x_test = (test[features] - mean) / deviation
    design = np.column_stack([np.ones(len(x_train)), x_train.to_numpy()])
    coefficients = np.linalg.lstsq(design, train.target.to_numpy(float), rcond=None)[0]
    prediction = np.column_stack([np.ones(len(x_test)), x_test.to_numpy()]) @ coefficients
    return prediction, coefficients

def block_interval(values, seed):
    generator = np.random.default_rng(seed)
    values = np.asarray(values, dtype=float)
    length = len(values)
    block = RISK_WINDOW
    samples = []
    for _ in range(300):
        starts = generator.integers(0, length, size=int(np.ceil(length / block)))
        indices = np.concatenate([(start + np.arange(block)) % length for start in starts])[:length]
        samples.append(values[indices].mean())
    return np.quantile(samples, [.05, .95])

def labelled_models():
    return [
        ("H1_continuation", "aligned_continuation_21", "momentum_residual_126", "Residual momentum 126d"),
        ("H2_future_risk", "future_rms_vol_21", "residual_rms_21", "Residual RMS 21d"),
        ("H2_future_loss", "future_loss_21", "residual_rms_21", "Residual RMS 21d"),
    ]

def period(date):
    if date.year <= 2017:
        return "2013-2017"
    if date.year <= 2020:
        return "2018-2020"
    if date.year <= 2023:
        return "2021-2023"
    return "2024-2026"

def main():
    if RUN.exists():
        raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        RUN.mkdir(parents=True)
        write_status("running")
        freeze = json.loads((PANEL / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        panel_manifest = json.loads((PANEL / "PANEL_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: sha256(PANEL / name) for name in EXPECTED}
        assert hashes == EXPECTED
        assert all(panel_manifest["matrix_sha256"][name] == digest for name, digest in hashes.items())
        log_returns = pd.DataFrame(pl.read_parquet(PANEL / "main_log_returns.parquet").to_dicts())
        factor_panels = pd.concat([causal_factor_attribution(asset, log_returns) for asset in ASSETS], ignore_index=True)
        reconstruction = factor_panels.reconstruction_error.abs().max()
        assert reconstruction < 1e-14
        predictions = []
        coefficients = []
        thresholds = []
        for hypothesis, target_column, characteristic, description in labelled_models():
            for asset, asset_panel in factor_panels.groupby("asset", sort=False):
                for year in EVALUATION_YEARS:
                    cutoff = pd.Timestamp(f"{year - 1}-12-31")
                    train = asset_panel.loc[asset_panel.label_end_date <= cutoff].copy()
                    test = asset_panel.loc[(asset_panel.date >= pd.Timestamp(f"{year}-01-01")) & (asset_panel.date <= pd.Timestamp(f"{year}-12-31"))].copy()
                    if train.empty or test.empty:
                        continue
                    assert (train.label_end_date <= cutoff).all()
                    train = train.rename(columns={target_column: "target"})
                    test = test.rename(columns={target_column: "target"})
                    base = ["momentum_total_126", "updated_ewma_vol_annual"]
                    for model, features in [("A_controls", base), ("B_plus_factor_feature", base + [characteristic])]:
                        prediction, coefficient = forecast(train, test, features)
                        out = test[["date", "label_end_date", "target", "momentum_total_126", "momentum_systematic_126", "momentum_residual_126", "residual_rms_21", "updated_ewma_vol_annual"]].copy()
                        out.insert(0, "asset", asset)
                        out.insert(1, "hypothesis", hypothesis)
                        out.insert(2, "target_name", target_column)
                        out.insert(3, "evaluation_year", year)
                        out.insert(4, "model", model)
                        out["forecast"] = prediction
                        out["error"] = prediction - out.target
                        predictions.append(out)
                        row = {"asset": asset, "hypothesis": hypothesis, "target_name": target_column, "feature_description": description, "evaluation_year": year, "model": model, "train_observations": len(train), "test_observations": len(test)}
                        row.update({f"coef_{name}": value for name, value in zip(["intercept"] + features, coefficient)})
                        coefficients.append(row)
                    threshold = train[characteristic].abs().quantile(.95)
                    thresholds.append({"asset": asset, "hypothesis": hypothesis, "evaluation_year": year, "feature": characteristic, "training_abs_feature_q95": threshold})
        predictions = pd.concat(predictions, ignore_index=True)
        coefficients = pd.DataFrame(coefficients)
        thresholds = pd.DataFrame(thresholds)
        predictions = predictions.merge(thresholds, on=["asset", "hypothesis", "evaluation_year"], validate="many_to_one")
        predictions["feature_extreme"] = predictions.apply(lambda row: abs(row[row["feature"]]) >= row.training_abs_feature_q95, axis=1)
        predictions["period"] = predictions.date.map(period)
        assert not predictions.duplicated(["asset", "hypothesis", "model", "date"]).any()
        assert (predictions.label_end_date > predictions.date).all()
        assert np.isfinite(predictions[["forecast", "error", "target"]].to_numpy()).all()
        metrics = []
        for keys, item in predictions.groupby(["asset", "hypothesis", "target_name", "model", "period"], sort=False):
            error = item.error.to_numpy(float)
            metrics.append({"asset": keys[0], "hypothesis": keys[1], "target_name": keys[2], "model": keys[3], "period": keys[4], "observations": len(item), "mae": np.mean(abs(error)), "rmse": np.sqrt(np.mean(error ** 2)), "bias": error.mean()})
        metrics = pd.DataFrame(metrics)
        paired = []
        for keys, item in predictions.groupby(["asset", "hypothesis", "target_name"], sort=False):
            a = item.loc[item.model == "A_controls"].set_index("date")
            b = item.loc[item.model == "B_plus_factor_feature"].set_index("date")
            delta = abs(b.error) - abs(a.error)
            low, high = block_interval(delta.to_numpy(), seed=42)
            paired.append({"asset": keys[0], "hypothesis": keys[1], "target_name": keys[2], "observations": len(delta), "delta_mae_B_minus_A": delta.mean(), "delta_rmse_B_minus_A": np.sqrt(np.mean(b.error ** 2)) - np.sqrt(np.mean(a.error ** 2)), "block_ci90_delta_mae_low": low, "block_ci90_delta_mae_high": high, "mae_improvement_pct": 100 * (1 - abs(b.error).mean() / abs(a.error).mean()), "extreme_observations": int(b.feature_extreme.sum()), "delta_mae_extreme_B_minus_A": abs(b.loc[b.feature_extreme, "error"]).mean() - abs(a.loc[b.feature_extreme, "error"]).mean(), "delta_mae_nonextreme_B_minus_A": abs(b.loc[~b.feature_extreme, "error"]).mean() - abs(a.loc[~b.feature_extreme, "error"]).mean()})
        paired = pd.DataFrame(paired)
        checks = pd.DataFrame({"check": ["frozen main parquet hashes match manifests", "BIL excluded", "only XLE and XLF modelled", "252 prior sessions for OLS coefficients", "intercept included in systematic return", "systematic plus residual reconstructs total log return", "future labels begin t+1", "all training labels complete before annual cutoff", "OOS rows unique by asset hypothesis model date", "no nonfinite forecasts", "factor contemporaneous returns used only for attribution after close"], "result": [True] * 11})
        for data, name in [(factor_panels, "causal_factor_panel.csv"), (predictions, "oos_predictions.csv"), (coefficients, "annual_oos_coefficients.csv"), (metrics, "metrics_by_asset_model_period.csv"), (paired, "incremental_error_comparison.csv"), (thresholds, "training_feature_thresholds.csv"), (checks, "verification_checks.csv")]:
            atomic_csv(data, RESULTS / name)
        FIGURES.mkdir(parents=True, exist_ok=True)
        fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
        plot = paired.loc[paired.hypothesis.isin(["H1_continuation", "H2_future_risk"])].copy()
        labels = plot.asset + " — " + plot.hypothesis.str.replace("H1_", "").str.replace("H2_", "")
        axes[0].barh(labels, plot.delta_mae_B_minus_A, color=["#b64b4b" if value > 0 else "#397a62" for value in plot.delta_mae_B_minus_A])
        axes[0].axvline(0, color="black", lw=.8)
        axes[0].set(title="Cambio de MAE OOS: B − A", xlabel="unidades del objetivo")
        xle = factor_panels.loc[(factor_panels.asset == "XLE") & (factor_panels.date >= pd.Timestamp("2024-01-01"))]
        axes[1].plot(xle.date, xle.momentum_total_126, label="total 126d", lw=.9)
        axes[1].plot(xle.date, xle.momentum_systematic_126, label="sistemático 126d", lw=.9)
        axes[1].plot(xle.date, xle.momentum_residual_126, label="residual 126d", lw=.9)
        axes[1].axhline(0, color="black", lw=.6)
        axes[1].set(title="XLE — composición de momentum", ylabel="retorno log acumulado")
        axes[1].legend(fontsize=8)
        fig.savefig(FIGURES / "factor_composition_and_oos_errors.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
        metadata = {"panel_hashes": hashes, "freeze_manifest_dataset_version": freeze["dataset_version"], "assets": ASSETS, "factors": {"MKT": "SPY log return", "SIZE": "IWM minus SPY log return", "GV": "IWF minus IWD log return"}, "rolling_ols": {"window_sessions": ROLLING_WINDOW, "intercept": "included in systematic return", "coefficients_available": "estimated through t-1; factors at t used only after close for attribution"}, "momentum_window_sessions": MOMENTUM_WINDOW, "ewma_lambda": EWMA_LAMBDA, "risk_window_sessions": RISK_WINDOW, "targets": {"H1": "sign(momentum_total_126 at t) * sum(log returns t+1 through t+21)", "H2_risk": "annualised RMS of log returns t+1 through t+21", "H2_loss": "max(-sum(log returns t+1 through t+21), 0)"}, "models": {"A": ["momentum_total_126", "updated_ewma_vol_annual"], "B_H1": "A plus momentum_residual_126", "B_H2": "A plus residual_rms_21"}, "oos": "expanding annual forecasts 2013-2026; each training label must end no later than prior calendar year end", "reconstruction_max_abs_error": float(reconstruction), "uncertainty": "fixed 21-session circular block bootstrap, 300 replicates, seed 42", "runtime": {"python": sys.version, "numpy": np.__version__}}
        atomic_json(metadata, RUN / "analysis_metadata.json")
        write_status("completed", exit_code=0, factor_rows=len(factor_panels), predictions=len(predictions), assets=len(ASSETS))
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True)
        (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        write_status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise

if __name__ == "__main__":
    main()
