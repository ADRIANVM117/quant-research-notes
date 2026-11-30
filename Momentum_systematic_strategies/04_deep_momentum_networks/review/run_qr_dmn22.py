"""QR-DMN-22: exposure-bias controls against frozen chronological LSTM paths."""
import hashlib
import json
import math
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
SOURCE = DMN / "review" / "qr_dmn20_run"
RUN = DMN / "review" / "qr_dmn22_run"
RESULTS, FIGURES = RUN / "results", RUN / "figures"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
ASSETS, XLF = ["SPY", "QQQ", "IWM", "IWD", "IWF", "XLE"], "XLF"
CYCLES = [("2024", pd.Timestamp("2023-12-31")), ("2025", pd.Timestamp("2024-12-31")), ("2026", pd.Timestamp("2025-12-31"))]
EVAL_START, EVAL_END = pd.Timestamp("2024-01-02"), pd.Timestamp("2026-11-17")
LAMBDA, WARMUP, TARGET, LIMIT, COST, EPOCHS, LR = .94, 20, .12, .20, .0005, 80, .01
EXPECTED = {"main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a", "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293", "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e"}


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def atomic_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    frame.to_csv(tmp, index=False)
    os.replace(tmp, path)


def atomic_json(value, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def status(state, **extra):
    atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **extra}, RUN / "runner_status.json")


def make_frame(prices, symbol):
    frame = prices[["date", symbol]].rename(columns={symbol: "price"}).copy()
    frame["return"] = frame.price.pct_change()
    for horizon in (21, 63, 126):
        frame[f"mom_{horizon}"] = np.log(frame.price / frame.price.shift(horizon))
    variance = np.full(len(frame), np.nan)
    first = np.flatnonzero(np.isfinite(frame["return"].to_numpy(float)))[0]
    initial = first + WARMUP - 1
    values = frame["return"].to_numpy(float)
    variance[initial] = np.mean(values[first:initial + 1] ** 2)
    for index in range(initial + 1, len(frame)):
        variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * values[index] ** 2
    frame["vol"] = np.sqrt(variance * 252)
    frame["baseline"] = np.where(frame.mom_126 > 0, np.minimum(1.0, TARGET / frame.vol), 0.0)
    frame["return_date"], frame["next_return"] = frame.date.shift(-1), frame["return"].shift(-1)
    valid_features = frame[["return", "mom_21", "mom_63", "mom_126", "vol"]].notna().all(axis=1)
    frame["eligible"] = valid_features.rolling(63).sum().eq(63) & frame.next_return.notna()
    start = np.flatnonzero(frame.eligible.to_numpy())[0] - 62
    frame = frame.iloc[start:].reset_index(drop=True)
    return frame


class ConstantControl(nn.Module):
    def __init__(self):
        super().__init__(); self.alpha = nn.Parameter(torch.zeros(()))
    def forward(self, baseline):
        return LIMIT * torch.tanh(self.alpha).expand_as(baseline)


class StateControl(nn.Module):
    def __init__(self):
        super().__init__(); self.alpha_cash = nn.Parameter(torch.zeros(())); self.alpha_long = nn.Parameter(torch.zeros(()))
    def forward(self, baseline):
        alpha = torch.where(baseline > 0, self.alpha_long, self.alpha_cash)
        return LIMIT * torch.tanh(alpha)


def objective(model, base, returns, index):
    selected_base, selected_returns = base[:, index], returns[:, index]
    position = torch.clamp(selected_base + model(selected_base), 0, 1)
    turnover = (position[:, 1:] - position[:, :-1]).abs()
    net = (position[:, 1:] * selected_returns[:, 1:] - COST * turnover).mean(0)
    return -(net.mean() / net.std(unbiased=False).clamp_min(1e-6) * math.sqrt(252))


def fit_control(kind, base, returns, index):
    model = ConstantControl() if kind == "constant" else StateControl()
    optimizer = torch.optim.Adam(model.parameters(), lr=LR)
    losses = []
    for epoch in range(EPOCHS):
        optimizer.zero_grad(); loss = objective(model, base, returns, index); loss.backward(); optimizer.step()
        losses.append(float(loss.detach()))
    with torch.no_grad():
        alpha_cash = float(LIMIT * torch.tanh(model.alpha_cash if kind == "state" else model.alpha))
        alpha_long = float(LIMIT * torch.tanh(model.alpha_long if kind == "state" else model.alpha))
    return model, alpha_cash, alpha_long, losses


def economic_rows(sample, positions, previous, bridge, active):
    parts = []
    if len(bridge):
        held = np.full(len(bridge), previous)
        parts.append(pd.DataFrame({"decision_date": sample.loc[bridge, "date"].to_numpy(), "return_date": sample.loc[bridge, "return_date"].to_numpy(), "position": held, "gross": held * sample.loc[bridge, "next_return"].to_numpy(), "turnover": 0.0, "costs": 0.0, "is_bridge": True}))
    if len(active):
        held = positions[active]
        turnover = np.r_[abs(held[0] - previous), abs(np.diff(held))]
        parts.append(pd.DataFrame({"decision_date": sample.loc[active, "date"].to_numpy(), "return_date": sample.loc[active, "return_date"].to_numpy(), "position": held, "gross": held * sample.loc[active, "next_return"].to_numpy(), "turnover": turnover, "costs": COST * turnover, "is_bridge": False}))
        previous = held[-1]
    output = pd.concat(parts, ignore_index=True); output["net"] = output.gross - output.costs
    return output, previous


def metric(part):
    net = part.net.to_numpy(); nav = np.r_[1.0, np.cumprod(1 + net)]; vol = net.std(ddof=0)
    return pd.Series({"compound_net_pct": (nav[-1] - 1) * 100, "sharpe_net": net.mean() / max(vol, 1e-8) * math.sqrt(252), "annual_vol_pct": vol * math.sqrt(252) * 100, "max_drawdown_pct": (nav / np.maximum.accumulate(nav) - 1).min() * 100, "mean_exposure_pct": part.position.mean() * 100, "turnover_total": part.turnover.sum(), "costs_total_pct": part.costs.sum() * 100})


def main():
    if RUN.exists(): raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        status("running")
        freeze = json.loads((PANEL / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: sha(PANEL / name) for name in EXPECTED}
        assert hashes == EXPECTED and "BIL" in freeze["excluded"]
        source = pd.read_csv(SOURCE / "results" / "daily_all.csv", parse_dates=["decision_date", "return_date"])
        lstm = source.loc[source.variant == "cronologica"].copy()
        assert len(lstm) == 2169 and set(lstm.seed) == {42, 101, 202}
        prices = pd.DataFrame(pl.read_parquet(PANEL / "main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)).rename(columns={"session_date": "date"}); prices.date = pd.to_datetime(prices.date)
        frames = {asset: make_frame(prices, asset) for asset in ASSETS + [XLF]}
        train_dates = set.intersection(*(set(frames[asset].date) for asset in ASSETS))
        samples = {asset: frames[asset].loc[frames[asset].date.isin(train_dates)].reset_index(drop=True) for asset in ASSETS}
        xlf = frames[XLF].reset_index(drop=True)
        assert all(np.array_equal(samples[asset].date, samples[ASSETS[0]].date) for asset in ASSETS)
        # XLF is intentionally absent from train_dates, samples, loss and gradients.
        controls, alpha_rows = [], []
        previous = {"TSMOM": 0.0, "Constant": 0.0, "State": 0.0}
        for cycle, train_end in CYCLES:
            index = np.flatnonzero((samples[ASSETS[0]].return_date <= train_end).to_numpy())
            base = torch.tensor(np.stack([samples[asset].baseline.to_numpy(np.float32) for asset in ASSETS]))
            returns = torch.tensor(np.stack([samples[asset].next_return.to_numpy(np.float32) for asset in ASSETS]))
            target = np.flatnonzero((xlf.return_date >= max(EVAL_START, pd.Timestamp(f"{cycle}-01-01"))) & (xlf.return_date <= min(EVAL_END, pd.Timestamp(f"{cycle}-12-31"))))
            available = samples[ASSETS[0]].loc[index, "return_date"].max()
            bridge, active = target[xlf.loc[target, "date"].to_numpy() <= available], target[xlf.loc[target, "date"].to_numpy() > available]
            assert len(bridge) == 1 and len(target) == len(bridge) + len(active)
            policies = {"TSMOM": xlf.baseline.to_numpy(float)}
            for kind, label in [("constant", "Constant"), ("state", "State")]:
                model, alpha_cash, alpha_long, losses = fit_control(kind, base, returns, index)
                with torch.no_grad():
                    adjustment = model(torch.tensor(xlf.baseline.to_numpy(np.float32))).numpy()
                policies[label] = np.clip(xlf.baseline.to_numpy(float) + adjustment, 0, 1)
                alpha_rows.append({"cycle": cycle, "strategy": label, "alpha_cash": alpha_cash, "alpha_long": alpha_long, "final_loss": losses[-1], "train_observations": len(index)})
            for strategy, positions in policies.items():
                rows, previous[strategy] = economic_rows(xlf, positions, previous[strategy], bridge, active)
                rows.insert(0, "seed", "shared"); rows.insert(0, "strategy", strategy); rows.insert(0, "cycle", cycle)
                controls.append(rows)
        controls = pd.concat(controls, ignore_index=True)
        lstm = lstm.rename(columns={"variant": "strategy"}); lstm.strategy = "LSTM"
        daily = pd.concat([controls, lstm[["cycle", "strategy", "seed", "decision_date", "return_date", "position", "gross", "costs", "turnover", "is_bridge", "net"]]], ignore_index=True)
        assert daily.groupby(["strategy", "seed"]).size().eq(723).all()
        assert not daily.duplicated(["strategy", "seed", "return_date"]).any()
        assert np.allclose(daily.net, daily.gross - daily.costs) and np.allclose(daily.loc[daily.is_bridge, ["turnover", "costs"]], 0)
        metrics = daily.groupby(["strategy", "seed"], sort=False).apply(metric, include_groups=False).reset_index()
        baseline = daily.loc[daily.strategy == "TSMOM", ["return_date", "position", "gross", "costs", "net"]].rename(columns={"position": "baseline_position", "gross": "baseline_gross", "costs": "baseline_costs", "net": "baseline_net"})
        attribution = daily.loc[daily.strategy != "TSMOM"].merge(baseline, on="return_date", validate="many_to_one")
        attribution["baseline_state"] = np.where(attribution.baseline_position > 0, "long", "cash")
        attribution["delta_exposure"] = attribution.position - attribution.baseline_position
        attribution["delta_gross"] = attribution.gross - attribution.baseline_gross
        attribution["delta_costs"] = attribution.costs - attribution.baseline_costs
        attribution["delta_net"] = attribution.net - attribution.baseline_net
        assert np.allclose(attribution.delta_net, attribution.delta_gross - attribution.delta_costs)
        by_state = attribution.groupby(["strategy", "seed", "baseline_state"], sort=False).agg(sessions=("return_date", "size"), mean_delta_exposure=("delta_exposure", "mean"), sum_delta_gross=("delta_gross", "sum"), sum_delta_costs=("delta_costs", "sum"), sum_delta_net=("delta_net", "sum")).reset_index()
        paired = []
        for seed in [42, 101, 202]:
            left = daily.loc[(daily.strategy == "LSTM") & (daily.seed.astype(str) == str(seed))].set_index("return_date")
            for right_name in ["TSMOM", "Constant", "State"]:
                right = daily.loc[daily.strategy == right_name].set_index("return_date")
                difference = left.net - right.net
                paired.append({"lstm_seed": seed, "benchmark": right_name, "mean_daily_net_difference_bps": difference.mean() * 1e4, "std_daily_net_difference_bps": difference.std(ddof=0) * 1e4, "position_correlation": left.position.corr(right.position), "mean_abs_position_difference": (left.position - right.position).abs().mean()})
        paired = pd.DataFrame(paired)
        alpha = pd.DataFrame(alpha_rows)
        checks = pd.DataFrame({"check": ["frozen panel hashes match", "BIL excluded", "LSTM paths reused without retraining", "XLF excluded from control training", "all strategy paths have 723 returns", "three bridge sessions per path", "zero bridge turnover and costs", "net identity", "attribution identity"], "result": [True] * 9})
        for frame, name in [(daily, "daily_results.csv"), (metrics, "metrics.csv"), (alpha, "control_parameters.csv"), (paired, "paired_daily_differences.csv"), (attribution, "attribution_daily.csv"), (by_state, "attribution_by_state.csv"), (checks, "verification_checks.csv")]: atomic_csv(frame, RESULTS / name)
        fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
        for strategy, part in daily.loc[(daily.strategy != "LSTM") | (daily.seed.astype(str) == "42")].groupby("strategy", sort=False):
            axes[0].plot(part.return_date, np.cumprod(1 + part.net.to_numpy()), label=strategy)
        axes[0].set_title("XLF: crecimiento neto; LSTM semilla 42"); axes[0].set_ylabel("valor inicial = 1"); axes[0].legend()
        chart = by_state.groupby(["strategy", "baseline_state"], as_index=False).mean(numeric_only=True).pivot(index="strategy", columns="baseline_state", values="mean_delta_exposure")
        chart.plot.bar(ax=axes[1]); axes[1].set_title("Exposicion adicional media por estado TSMOM"); axes[1].set_ylabel("delta de exposicion"); axes[1].legend(title="estado")
        FIGURES.mkdir(parents=True, exist_ok=True); fig.savefig(FIGURES / "nav_and_state_exposure.png", dpi=150, bbox_inches="tight"); plt.close(fig)
        meta = {"panel_hashes": hashes, "source_lstm_rows": len(lstm), "controls": ["Constant", "State"], "lstm_seeds": [42, 101, 202], "parameters": {"limit": LIMIT, "cost": COST, "epochs": EPOCHS, "learning_rate": LR}, "runtime": {"python": sys.version, "torch": torch.__version__, "numpy": np.__version__}}
        atomic_json(meta, RUN / "analysis_metadata.json")
        status("completed", exit_code=0, controls_trained=6, ltm_paths_reused=3)
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True); (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise


if __name__ == "__main__": main()
