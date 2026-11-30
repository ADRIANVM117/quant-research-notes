"""Inference-only residual saturation diagnostics for QR-DMN-21.

Replays the frozen QR-DMN-20 checkpoints.  It neither trains nor writes to the
frozen data panel.  All diagnostic artefacts are written atomically below the
Lab 14 review directory.
"""
import hashlib
import json
import os
import platform
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
SOURCE_RUN = DMN / "review" / "qr_dmn20_run"
RUN = DMN / "review" / "qr_dmn21_run"
RESULTS = RUN / "results"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
FEATURES = ["ret_1d", "mom_21", "mom_63", "mom_126", "ewma_vol_annual"]
LOOKBACK, LAMBDA, WARMUP, TARGET, LIMIT = 63, 0.94, 20, 0.12, 0.20
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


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


def status(state, **extra):
    atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **extra}, RUN / "runner_status.json")


def make_frame(prices):
    frame = prices[["date", "XLF"]].rename(columns={"XLF": "price"}).copy()
    frame["ret_1d"] = frame.price.pct_change()
    for horizon in (21, 63, 126):
        frame[f"mom_{horizon}"] = np.log(frame.price / frame.price.shift(horizon))
    returns = frame.ret_1d.to_numpy(float)
    variance = np.full(len(frame), np.nan)
    first = np.flatnonzero(np.isfinite(returns))[0]
    initial = first + WARMUP - 1
    variance[initial] = np.mean(returns[first:initial + 1] ** 2)
    for index in range(initial + 1, len(frame)):
        variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    frame["ewma_vol_annual"] = np.sqrt(variance * 252)
    frame["baseline"] = np.where(frame.mom_126 > 0, np.minimum(1.0, TARGET / frame.ewma_vol_annual), 0.0)
    frame["return_date"] = frame.date.shift(-1)
    frame["next_return"] = frame.ret_1d.shift(-1)
    frame["eligible"] = frame[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK) & frame.next_return.notna()
    start = np.flatnonzero(frame.eligible.to_numpy())[0] - LOOKBACK + 1
    frame = frame.iloc[start:].reset_index(drop=True)
    frame["row"] = np.arange(len(frame))
    return frame


def arrays(frame, mean, std, rows):
    full = (frame[FEATURES].to_numpy(np.float32) - mean) / std
    padded = np.vstack((np.repeat(full[:1], LOOKBACK - 1, axis=0), full))
    sequence = np.stack([padded[index:index + LOOKBACK] for index in rows])
    return sequence


def permutation(asset, date, seed):
    text = f"{asset}|{pd.Timestamp(date).isoformat()}|{seed}".encode("utf-8")
    return np.random.default_rng(int.from_bytes(hashlib.sha256(text).digest()[:8], "little")).permutation(LOOKBACK - 1)


def transform(sequence, dates, seed, variant):
    output = np.array(sequence, copy=True)
    if variant == "cronologica":
        return output
    if variant == "informacion_actual":
        return np.repeat(output[:, -1:, :], LOOKBACK, axis=1)
    if variant == "orden_alterado":
        for index, date in enumerate(dates):
            output[index, :-1, :] = output[index, permutation("XLF", date, seed), :]
        return output
    raise ValueError(variant)


class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(5, 8, num_layers=1, batch_first=True)
        self.residual = nn.Linear(8, 1)

    def forward(self, x):
        hidden, _ = self.lstm(x)
        return LIMIT * torch.tanh(self.residual(hidden[:, -1, :]).squeeze(-1))


def state_output(checkpoint, sequence):
    model = SharedLSTM()
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()
    with torch.no_grad():
        return model(torch.tensor(sequence, dtype=torch.float32)).numpy()


def main():
    if RUN.exists():
        raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        status("running", source="qr_dmn20_run")
        freeze = json.loads((PANEL / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: digest(PANEL / name) for name in EXPECTED}
        assert hashes == EXPECTED and "BIL" in freeze["excluded"]
        source_daily = pd.read_csv(SOURCE_RUN / "results" / "daily_all.csv", parse_dates=["decision_date", "return_date"])
        source_log = pd.read_csv(SOURCE_RUN / "results" / "model_log.csv")
        assert len(source_daily) == 6507 and len(source_log) == 27
        prices = pd.DataFrame(pl.read_parquet(PANEL / "main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)).rename(columns={"session_date": "date"})
        prices.date = pd.to_datetime(prices.date)
        frame = make_frame(prices)
        sample = frame.loc[frame.eligible].reset_index(drop=True)
        rows = sample.row.to_numpy()
        records = []
        for log in source_log.itertuples(index=False):
            checkpoint_path = SOURCE_RUN / str(log.checkpoint)
            checkpoint = torch.load(checkpoint_path, weights_only=True)
            assert digest(checkpoint_path) == log.checkpoint_sha256
            mean = np.asarray(checkpoint["normalization_mean"], dtype=np.float32)
            std = np.maximum(np.asarray(checkpoint["normalization_std"], dtype=np.float32), 1e-8)
            sequence = transform(arrays(frame, mean, std, rows), sample.date.to_numpy(), int(log.seed), log.variant)
            proposed_all = state_output(checkpoint, sequence)
            source = source_daily.loc[(source_daily.variant == log.variant) & (source_daily.seed == log.seed) & (source_daily.cycle.astype(str) == str(log.cycle))].copy()
            active = source.loc[~source.is_bridge].copy()
            positions = pd.DataFrame({"decision_date": sample.date, "baseline": sample.baseline, "proposed_adjustment": proposed_all})
            active = active.merge(positions, on="decision_date", how="left", validate="one_to_one")
            assert active.proposed_adjustment.notna().all()
            active["raw_position"] = active.baseline + active.proposed_adjustment
            active["effective_adjustment"] = active.position - active.baseline
            active["clip_removed"] = active.proposed_adjustment - active.effective_adjustment
            active["baseline_state"] = np.where(active.baseline > 0, "long", "cash")
            active["saturated_lower"] = active.raw_position <= 0.0
            active["saturated_upper"] = active.raw_position >= 1.0
            active["checkpoint"] = checkpoint_path.name
            active["checkpoint_sha256"] = log.checkpoint_sha256
            max_difference = float(np.max(np.abs(active.position.to_numpy() - source.loc[~source.is_bridge, "position"].to_numpy())))
            assert max_difference <= 2e-7, max_difference
            active["position_max_abs_replay_difference"] = max_difference
            records.append(active)
        replay = pd.concat(records, ignore_index=True).sort_values(["variant", "seed", "return_date"])
        assert len(replay) == 6480 and not replay.duplicated(["variant", "seed", "return_date"]).any()
        assert replay.proposed_adjustment.abs().le(LIMIT + 2e-7).all()
        assert np.allclose(replay.effective_adjustment, np.clip(replay.raw_position, 0, 1) - replay.baseline, atol=2e-7)
        summary = replay.groupby(["variant", "seed", "baseline_state"], observed=True).agg(
            decisions=("position", "size"), proposed_adjustment_mean=("proposed_adjustment", "mean"),
            proposed_adjustment_abs_mean=("proposed_adjustment", lambda x: np.abs(x).mean()),
            effective_adjustment_mean=("effective_adjustment", "mean"),
            effective_adjustment_abs_mean=("effective_adjustment", lambda x: np.abs(x).mean()),
            lower_saturation_pct=("saturated_lower", lambda x: 100 * x.mean()),
            upper_saturation_pct=("saturated_upper", lambda x: 100 * x.mean()),
            clipping_removed_abs_mean=("clip_removed", lambda x: np.abs(x).mean()),
            exposure_mean=("position", "mean"), turnover_mean=("turnover", "mean"), costs_mean=("costs", "mean")
        ).reset_index()
        total = replay.groupby(["variant", "seed"], observed=True).agg(
            decisions=("position", "size"), lower_saturation_pct=("saturated_lower", lambda x: 100 * x.mean()),
            upper_saturation_pct=("saturated_upper", lambda x: 100 * x.mean()),
            proposed_adjustment_abs_mean=("proposed_adjustment", lambda x: np.abs(x).mean()),
            effective_adjustment_abs_mean=("effective_adjustment", lambda x: np.abs(x).mean()),
            clipping_removed_abs_mean=("clip_removed", lambda x: np.abs(x).mean()),
            exposure_mean=("position", "mean"), turnover_total=("turnover", "sum"), costs_total=("costs", "sum")
        ).reset_index()
        pairs = []
        for seed in sorted(replay.seed.unique()):
            pivot = replay.loc[replay.seed == seed].pivot(index="return_date", columns="variant", values=["proposed_adjustment", "effective_adjustment"])
            for left, right in [("cronologica", "orden_alterado"), ("cronologica", "informacion_actual"), ("orden_alterado", "informacion_actual")]:
                raw = (pivot["proposed_adjustment"][left] - pivot["proposed_adjustment"][right]).abs()
                effective = (pivot["effective_adjustment"][left] - pivot["effective_adjustment"][right]).abs()
                pairs.append({"seed": seed, "left": left, "right": right, "mean_abs_proposed_difference": raw.mean(), "mean_abs_effective_difference": effective.mean(), "share_removed_by_clip_pct": 100 * (1 - effective.sum() / raw.sum()) if raw.sum() else 0.0})
        pair_summary = pd.DataFrame(pairs)
        replay_checks = pd.DataFrame({"check": ["frozen panel hashes", "BIL excluded", "27 source checkpoints", "6480 active decisions", "no duplicate active decision", "proposed residual bounded", "effective adjustment equals clip", "saved active positions reproduced within 2e-7"], "result": [True] * 8})
        atomic_csv(replay, RESULTS / "residual_replay_active_decisions.csv")
        atomic_csv(summary, RESULTS / "saturation_by_variant_seed_state.csv")
        atomic_csv(total, RESULTS / "saturation_by_variant_seed.csv")
        atomic_csv(pair_summary, RESULTS / "pairwise_clip_compression.csv")
        atomic_csv(replay_checks, RESULTS / "verification_checks.csv")
        metadata = {"panel_hashes": hashes, "source_daily_rows": len(source_daily), "active_decisions": len(replay), "bridge_rows_excluded_from_checkpoint_inference": int(source_daily.is_bridge.sum()), "tolerance_position": 2e-7, "runtime": {"python": sys.version, "torch": torch.__version__, "numpy": np.__version__, "platform": platform.platform()}, "source_checkpoints": 27}
        atomic_json(metadata, RUN / "analysis_metadata.json")
        status("completed", exit_code=0, active_decisions=len(replay), source_checkpoints=27)
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True)
        (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise


if __name__ == "__main__":
    main()
