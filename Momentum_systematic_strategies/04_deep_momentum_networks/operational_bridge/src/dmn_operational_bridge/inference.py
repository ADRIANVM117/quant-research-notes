"""Pure frozen-policy inference shared by replay and daily shadow processing."""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .replay import SharedLSTM


FEATURES = ["ret_1d", "mom_21", "mom_63", "mom_126", "ewma_vol_annual"]
LOOKBACK, LAMBDA, WARMUP, TARGET_VOL, ADJUSTMENT_LIMIT = 63, 0.94, 20, 0.12, 0.20


@dataclass(frozen=True)
class PolicySignal:
    policy: str
    signal_date: pd.Timestamp
    baseline_weight: float
    proposed_adjustment: float
    target_weight: float
    checkpoint_sha256: str
    checkpoint_relative: str
    feature_window_sha256: str


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def feature_frame(adjusted_close: pd.Series) -> pd.DataFrame:
    """Reproduce the frozen Lab 13 feature construction exactly."""
    price = pd.Series(adjusted_close, dtype=float).copy()
    if not isinstance(price.index, pd.DatetimeIndex) or price.index.has_duplicates or not price.index.is_monotonic_increasing:
        raise ValueError("Adjusted-close history must have unique, ordered session dates")
    if price.isna().any() or (price <= 0).any():
        raise ValueError("Adjusted-close history must be complete and positive")
    frame = pd.DataFrame(index=price.index)
    frame["ret_1d"] = price.pct_change()
    for horizon in (21, 63, 126):
        frame[f"mom_{horizon}"] = np.log(price / price.shift(horizon))
    returns = frame.ret_1d.to_numpy(dtype=float)
    variance = np.full(len(frame), np.nan)
    first = int(np.flatnonzero(np.isfinite(returns))[0])
    initial = first + WARMUP - 1
    if initial >= len(frame):
        raise ValueError("Insufficient observations for EWMA warm-up")
    variance[initial] = np.mean(returns[first:initial + 1] ** 2)
    for index in range(initial + 1, len(frame)):
        variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    frame["ewma_vol_annual"] = np.sqrt(variance * 252)
    frame["baseline"] = np.where(frame.mom_126 > 0, np.minimum(1.0, TARGET_VOL / frame.ewma_vol_annual), 0.0)
    return frame


def _checkpoint(checkpoint: Path) -> tuple[dict, SharedLSTM]:
    payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
    config = payload.get("config", {})
    if config.get("features") != FEATURES or config.get("lookback") != LOOKBACK:
        raise ValueError("Checkpoint feature or lookback contract differs from the frozen policy")
    model = SharedLSTM()
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return payload, model


def infer_lstm(policy: str, adjusted_close: pd.Series, checkpoint: Path, relative_checkpoint: str) -> PolicySignal:
    features = feature_frame(adjusted_close)
    clean = features.dropna(subset=FEATURES)
    if len(clean) < LOOKBACK:
        raise ValueError("Insufficient final EOD history for a 63-session causal window")
    last = clean.index[-1]
    window = clean.loc[:last, FEATURES].tail(LOOKBACK)
    if len(window) != LOOKBACK:
        raise ValueError("Incomplete causal feature window")
    payload, model = _checkpoint(checkpoint)
    mean = np.asarray(payload["normalization_mean"], dtype=np.float32)
    std = np.asarray(payload["normalization_std"], dtype=np.float32)
    if np.any(~np.isfinite(mean)) or np.any(~np.isfinite(std)) or np.any(std <= 0):
        raise ValueError("Invalid frozen normalization")
    normalized = ((window.to_numpy(dtype=np.float32) - mean) / std).reshape(1, LOOKBACK, len(FEATURES))
    with torch.no_grad():
        adjustment = float(model(torch.tensor(normalized)).item())
    baseline = float(features.loc[last, "baseline"])
    target = float(np.clip(baseline + adjustment, 0.0, 1.0))
    return PolicySignal(policy, last, baseline, adjustment, target, file_sha256(checkpoint), relative_checkpoint,
                        hashlib.sha256(window.to_numpy(dtype=np.float64).tobytes()).hexdigest())


def infer_controls(adjusted_close: pd.Series, constant_adjustment: float) -> list[PolicySignal]:
    features = feature_frame(adjusted_close)
    clean = features.dropna(subset=FEATURES)
    if len(clean) < LOOKBACK:
        raise ValueError("Insufficient final EOD history for control policies")
    last = clean.index[-1]
    baseline = float(features.loc[last, "baseline"])
    window = clean.loc[:last, FEATURES].tail(LOOKBACK)
    digest = hashlib.sha256(window.to_numpy(dtype=np.float64).tobytes()).hexdigest()
    return [
        PolicySignal("TSMOM", last, baseline, 0.0, baseline, "frozen_baseline", "config/op_02_daily_shadow.json", digest),
        PolicySignal("Constant", last, baseline, constant_adjustment, float(np.clip(baseline + constant_adjustment, 0.0, 1.0)),
                     "frozen_constant_cycle_2026", "config/op_02_daily_shadow.json", digest),
    ]
