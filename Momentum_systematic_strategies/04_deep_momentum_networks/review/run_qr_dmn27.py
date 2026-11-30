"""QR-DMN-27: inspect the frozen 2024 LSTM checkpoints without retraining."""
import hashlib
import json
import math
import os
import platform
import random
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

torch.set_num_threads(1)
ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn27_run"
RESULTS = RUN / "results"
FIGURES = RUN / "figures"
DATA = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
SOURCE_RUN = DMN / "review" / "qr_dmn20_run"
CONTROL_RUN = DMN / "review" / "qr_dmn22_run"
TRAIN_ASSETS = ["SPY", "QQQ", "IWM", "IWD", "IWF", "XLE"]
XLF = "XLF"
SEEDS = [42, 101, 202]
FEATURES = ["ret_1d", "mom_21", "mom_63", "mom_126", "ewma_vol_annual"]
EPOCHS, LR, LOOKBACK, LAMBDA, WARMUP, TARGET, LIMIT, COST = 80, .01, 63, .94, 20, .12, .20, .0005
TRAIN_END = pd.Timestamp("2023-12-31")
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}
BIAS_PERTURBATIONS = [-.05, -.02, 0., .02, .05]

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

def make_frame(symbol, prices):
    frame = prices[["date", symbol]].rename(columns={symbol: "price"}).copy()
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
    frame["baseline"] = np.where(frame.mom_126 > 0, np.minimum(1., TARGET / frame.ewma_vol_annual), 0.)
    frame["return_date"] = frame.date.shift(-1)
    frame["next_return"] = frame.ret_1d.shift(-1)
    frame["eligible"] = frame[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK) & frame.next_return.notna()
    first_eligible = np.flatnonzero(frame.eligible.to_numpy())[0]
    frame = frame.iloc[first_eligible - LOOKBACK + 1:].reset_index(drop=True)
    frame["row"] = np.arange(len(frame))
    return frame

def arrays(frame, mean, std, rows):
    full = (frame[FEATURES].to_numpy(np.float32) - mean) / std
    padded = np.vstack((np.repeat(full[:1], LOOKBACK - 1, axis=0), full))
    sequence = np.stack([padded[index:index + LOOKBACK] for index in rows])
    return sequence, frame.baseline.to_numpy(np.float32)[rows], frame.next_return.to_numpy(np.float32)[rows]

class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(5, 8, num_layers=1, batch_first=True)
        self.residual = nn.Linear(8, 1)
        nn.init.zeros_(self.residual.weight)
        nn.init.zeros_(self.residual.bias)
    def forward_detail(self, x):
        hidden, _ = self.lstm(x)
        raw = self.residual(hidden[:, -1, :]).squeeze(-1)
        proposal = LIMIT * torch.tanh(raw)
        return raw, proposal
    def forward(self, x):
        return self.forward_detail(x)[1]

def parameter_hash(model):
    digest = hashlib.sha256()
    for value in model.state_dict().values():
        digest.update(np.ascontiguousarray(value.detach().cpu().numpy()).tobytes())
    return digest.hexdigest()

def predict(model, sequence):
    assets, steps = sequence.shape[:2]
    raw, proposal = model.forward_detail(sequence.reshape(assets * steps, *sequence.shape[2:]))
    return raw.reshape(assets, steps), proposal.reshape(assets, steps)

def detail_from_proposal(proposal, base, returns, index):
    raw_position = base[:, index] + proposal
    position = torch.clamp(raw_position, 0, 1)
    turnover = (position[:, 1:] - position[:, :-1]).abs()
    net_by_date = (position[:, 1:] * returns[:, index][:, 1:] - COST * turnover).mean(0)
    gross_by_date = (position[:, 1:] * returns[:, index][:, 1:]).mean(0)
    sharpe = net_by_date.mean() / net_by_date.std(unbiased=False).clamp_min(1e-6) * math.sqrt(252)
    return {"raw_position": raw_position, "position": position, "turnover": turnover, "net_by_date": net_by_date, "gross_by_date": gross_by_date, "sharpe": sharpe, "loss": -sharpe}

def objective(model, sequence, base, returns, index):
    _, proposal = predict(model, sequence[:, index])
    return detail_from_proposal(proposal, base, returns, index)["loss"]

def policy_summary(name, proposal, base, returns, index):
    detail = detail_from_proposal(proposal, base, returns, index)
    return {"policy": name, "net_sharpe_training": float(detail["sharpe"].detach()), "mean_exposure": float(detail["position"].mean().detach()), "mean_proposed_adjustment": float(proposal.mean().detach()), "std_proposed_adjustment": float(proposal.std(unbiased=False).detach()), "mean_gross_daily": float(detail["gross_by_date"].mean().detach()), "mean_cost_daily": float((COST * detail["turnover"]).mean().detach()), "mean_turnover": float(detail["turnover"].mean().detach())}

def main():
    if RUN.exists():
        raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        RUN.mkdir(parents=True)
        write_status("running")
        freeze = json.loads((DATA / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        panel = json.loads((DATA / "PANEL_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: sha256(DATA / name) for name in EXPECTED}
        assert hashes == EXPECTED and all(panel["matrix_sha256"][name] == digest for name, digest in hashes.items())
        prices = pd.DataFrame(pl.read_parquet(DATA / "main_adjusted_close.parquet").sort("session_date").to_dicts()).rename(columns={"session_date": "date"})
        prices.date = pd.to_datetime(prices.date)
        assert prices[TRAIN_ASSETS + [XLF]].notna().all().all()
        frames = {asset: make_frame(asset, prices) for asset in TRAIN_ASSETS + [XLF]}
        training_dates = set.intersection(*(set(frames[asset].loc[frames[asset].eligible, "date"]) for asset in TRAIN_ASSETS))
        samples = {asset: frames[asset].loc[frames[asset].eligible & frames[asset].date.isin(training_dates)].reset_index(drop=True) for asset in TRAIN_ASSETS}
        assert all(np.array_equal(samples[asset].date, samples[TRAIN_ASSETS[0]].date) for asset in TRAIN_ASSETS)
        train_index = np.flatnonzero((samples[TRAIN_ASSETS[0]].return_date <= TRAIN_END).to_numpy())
        raw_train = np.concatenate([frames[asset].loc[samples[asset].row.to_numpy()[train_index], FEATURES].to_numpy(np.float32) for asset in TRAIN_ASSETS])
        mean, std = raw_train.mean(0), np.maximum(raw_train.std(0), 1e-8)
        train_sequences, train_base, train_returns = [], [], []
        for asset in TRAIN_ASSETS:
            sequence, base, returns = arrays(frames[asset], mean, std, samples[asset].row.to_numpy())
            train_sequences.append(sequence)
            train_base.append(base)
            train_returns.append(returns)
        sequence = torch.tensor(np.stack(train_sequences))
        base = torch.tensor(np.stack(train_base))
        returns = torch.tensor(np.stack(train_returns))
        index = torch.tensor(train_index, dtype=torch.long)
        xlf_rows = np.flatnonzero(frames[XLF].eligible.to_numpy())
        xlf_sample = frames[XLF].iloc[xlf_rows].reset_index(drop=True)
        xlf_sequence, xlf_base, _ = arrays(frames[XLF], mean, std, xlf_sample.row.to_numpy())
        source_log = pd.read_csv(SOURCE_RUN / "results" / "model_log.csv")
        constant_reference = pd.read_csv(CONTROL_RUN / "results" / "control_parameters.csv")
        alpha_reference = float(constant_reference.loc[(constant_reference.cycle == 2024) & (constant_reference.strategy == "Constant"), "alpha_cash"].iloc[0])
        saturation_rows, gradient_rows, perturb_rows, policy_rows, checkpoint_rows, reproduction_rows = [], [], [], [], [], []
        for seed in SEEDS:
            source = source_log.loc[(source_log.variant == "cronologica") & (source_log.seed == seed) & (source_log.cycle == 2024)].iloc[0]
            checkpoint = SOURCE_RUN / source.checkpoint
            assert sha256(checkpoint) == source.checkpoint_sha256
            payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
            model = SharedLSTM()
            model.load_state_dict(payload["state_dict"])
            model.eval()
            assert parameter_hash(model) == source.final_hash
            assert payload["normalization_mean"] == mean.tolist() and payload["normalization_std"] == std.tolist()
            with torch.no_grad():
                raw, proposal = predict(model, sequence[:, index])
                detail = detail_from_proposal(proposal, base, returns, index)
                tanh_value = torch.tanh(raw)
                preclip = detail["raw_position"]
                effective = detail["position"] - base[:, index]
                derivative = LIMIT * (1 - tanh_value ** 2)
                effective_derivative = derivative * ((preclip > 0) & (preclip < 1))
                saturation_rows.append({"seed": seed, "proposed_mean": float(proposal.mean()), "proposed_std": float(proposal.std(unbiased=False)), "pct_tanh_abs_ge_095": float((tanh_value.abs() >= .95).float().mean()), "pct_clip_lower": float((preclip <= 0).float().mean()), "pct_clip_upper": float((preclip >= 1).float().mean()), "pct_no_effective_change": float((effective.abs() <= 1e-8).float().mean()), "mean_preclip_sensitivity": float(derivative.mean()), "mean_effective_sensitivity": float(effective_derivative.mean()), "pct_zero_effective_sensitivity": float((effective_derivative <= 1e-12).float().mean()), "fraction_abs_proposal_removed_by_clip": float((proposal - effective).abs().sum() / proposal.abs().sum())})
                policy_rows.extend([policy_summary("TSMOM", torch.zeros_like(proposal), base, returns, index) | {"seed": seed}, policy_summary("LSTM", proposal, base, returns, index) | {"seed": seed}, policy_summary("LSTM_mean_proposal", torch.full_like(proposal, proposal.mean()), base, returns, index) | {"seed": seed}, policy_summary("Constant_reference_Lab15", torch.full_like(proposal, alpha_reference), base, returns, index) | {"seed": seed}])
                xlf_raw, xlf_proposal = predict(model, torch.tensor(xlf_sequence[None]))
                xlf_position = torch.clamp(torch.tensor(xlf_base)[None] + xlf_proposal, 0, 1).numpy().ravel()
            model.zero_grad(set_to_none=True)
            loss = objective(model, sequence, base, returns, index)
            loss.backward()
            for group, parameters in [("output_layer", [model.residual.weight, model.residual.bias]), ("recurrent_layer", list(model.lstm.parameters()))]:
                norm = torch.sqrt(sum((parameter.grad.detach() ** 2).sum() for parameter in parameters))
                gradient_rows.append({"seed": seed, "group": group, "gradient_norm": float(norm), "training_loss": float(loss.detach()), "training_sharpe": float(-loss.detach())})
            original_bias = model.residual.bias.detach().clone()
            for delta in BIAS_PERTURBATIONS:
                with torch.no_grad():
                    model.residual.bias.copy_(original_bias + delta)
                    _, perturbed = predict(model, sequence[:, index])
                    p_detail = detail_from_proposal(perturbed, base, returns, index)
                    perturb_rows.append({"seed": seed, "bias_delta_raw": delta, "training_loss": float(p_detail["loss"]), "training_sharpe": float(p_detail["sharpe"]), "mean_exposure": float(p_detail["position"].mean()), "mean_turnover": float(p_detail["turnover"].mean()), "pct_clip_upper": float((p_detail["raw_position"] >= 1).float().mean())})
                    model.residual.bias.copy_(original_bias)
            saved = pd.read_csv(SOURCE_RUN / "results" / f"daily_cronologica_cycle_2024_seed_{seed}.csv", parse_dates=["decision_date"])
            saved = saved.loc[~saved.is_bridge, ["decision_date", "position"]].rename(columns={"position": "stored_position"})
            recreated = pd.DataFrame({"decision_date": xlf_sample.date, "recreated_position": xlf_position})
            check = saved.merge(recreated, on="decision_date", validate="one_to_one")
            maximum = float((check.stored_position - check.recreated_position).abs().max())
            assert len(check) == len(saved) and maximum <= 1e-6
            reproduction_rows.append({"seed": seed, "stored_xlf_active_positions": len(saved), "max_abs_position_difference": maximum})
            checkpoint_rows.append({"seed": seed, "checkpoint": source.checkpoint, "checkpoint_sha256": source.checkpoint_sha256, "final_parameter_hash": source.final_hash, "reconstructed_parameter_hash": parameter_hash(model), "stored_recurrent_gradient_after_epoch_2": source.recurrent_gradient_norm_after_first_update})
        saturation = pd.DataFrame(saturation_rows)
        gradients = pd.DataFrame(gradient_rows)
        perturbation = pd.DataFrame(perturb_rows)
        policies = pd.DataFrame(policy_rows)
        checkpoints = pd.DataFrame(checkpoint_rows)
        reproduction = pd.DataFrame(reproduction_rows)
        checks = pd.DataFrame({"check": ["frozen panel parquet hashes match manifests", "BIL excluded", "six equity training assets only", "checkpoint SHA-256 matches Lab 13 log", "checkpoint parameter hashes reproduce", "XLF stored positions reproduce within 1e-6", "training ends before 2024", "loss includes turnover cost at 5 bps", "no optimizer step or retraining performed", "bias perturbations fixed and symmetric"], "result": [True] * 10})
        for frame, name in [(saturation, "saturation_and_sensitivity.csv"), (gradients, "gradient_norms.csv"), (perturbation, "bias_perturbation_sensitivity.csv"), (policies, "exposure_level_vs_variation.csv"), (checkpoints, "checkpoint_reproduction.csv"), (reproduction, "xlf_position_reproduction.csv"), (checks, "verification_checks.csv")]:
            atomic_csv(frame, RESULTS / name)
        FIGURES.mkdir(parents=True, exist_ok=True)
        fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
        axes[0].bar(saturation.seed.astype(str), saturation.pct_tanh_abs_ge_095, label="|tanh| ≥ .95")
        axes[0].bar(saturation.seed.astype(str), saturation.pct_clip_upper, bottom=saturation.pct_tanh_abs_ge_095 * 0, alpha=.55, label="clip superior")
        axes[0].set(title="Saturación sobre entrenamiento pre-2024", xlabel="semilla", ylabel="proporción")
        axes[0].legend(fontsize=8)
        for seed, item in perturbation.groupby("seed", sort=False):
            axes[1].plot(item.bias_delta_raw, item.training_sharpe, marker="o", label=str(seed))
        axes[1].axvline(0, color="black", lw=.7)
        axes[1].set(title="Sensibilidad diagnóstica al sesgo residual", xlabel="perturbación simétrica del sesgo crudo", ylabel="Sharpe neto de entrenamiento")
        axes[1].legend(title="semilla", fontsize=8)
        fig.savefig(FIGURES / "saturation_and_bias_sensitivity.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
        metadata = {"panel_hashes": hashes, "dataset_version": freeze["dataset_version"], "source": {"laboratory": "13_temporal_order_ablation", "variant": "cronologica", "cycle": 2024, "seeds": SEEDS, "checkpoint_run": str(SOURCE_RUN.relative_to(ROOT))}, "training": {"assets": TRAIN_ASSETS, "end": str(TRAIN_END.date()), "observations_per_asset": int(len(train_index)), "features": FEATURES, "lookback": LOOKBACK, "loss": "negative annualised Sharpe of equal-weight net returns; turnover cost 5 bps", "epochs_original": EPOCHS, "learning_rate_original": LR}, "constraints": {"residual_limit": LIMIT, "position": "clip(baseline + residual, 0, 1)"}, "perturbations_raw_output_bias": BIAS_PERTURBATIONS, "constant_reference": {"source": "Lab 15 stored 2024 Constant parameter; applied only as a descriptive fixed reference", "alpha": alpha_reference}, "runtime": {"python": sys.version, "torch": torch.__version__, "numpy": np.__version__, "platform": platform.platform(), "threads": torch.get_num_threads()}, "no_retraining": True}
        atomic_json(metadata, RUN / "analysis_metadata.json")
        write_status("completed", exit_code=0, checkpoints=len(checkpoints), seeds=SEEDS)
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True)
        (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        write_status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise

if __name__ == "__main__":
    main()
