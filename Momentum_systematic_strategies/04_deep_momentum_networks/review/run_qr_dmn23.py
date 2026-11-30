"""QR-DMN-23: causal, risk-comparable replay of frozen policy paths."""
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
SOURCE20, SOURCE22 = DMN / "review" / "qr_dmn20_run", DMN / "review" / "qr_dmn22_run"
RUN, RESULTS, FIGURES = DMN / "review" / "qr_dmn23_run_v2", DMN / "review" / "qr_dmn23_run_v2" / "results", DMN / "review" / "qr_dmn23_run_v2" / "figures"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
CYCLES = [("2024", pd.Timestamp("2023-12-31")), ("2025", pd.Timestamp("2024-12-31")), ("2026", pd.Timestamp("2025-12-31"))]
LAMBDA, WARMUP, TARGET, LIMIT, COST, LOOKBACK = .94, 20, .12, .20, .0005, 63
FEATURES = ["ret_1d", "mom_21", "mom_63", "mom_126", "ewma_vol_annual"]
EXPECTED = {"main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a", "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293", "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e"}


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()


def atomic_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_name(path.name + ".tmp"); frame.to_csv(tmp, index=False); os.replace(tmp, path)


def atomic_json(value, path):
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_name(path.name + ".tmp"); tmp.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8"); os.replace(tmp, path)


def status(state, **extra): atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **extra}, RUN / "runner_status.json")


def frame_from_prices(prices):
    out = prices[["date", "XLF"]].rename(columns={"XLF": "price"}).copy(); out["ret_1d"] = out.price.pct_change()
    for horizon in (21, 63, 126): out[f"mom_{horizon}"] = np.log(out.price / out.price.shift(horizon))
    returns = out.ret_1d.to_numpy(float); variance = np.full(len(out), np.nan); first = np.flatnonzero(np.isfinite(returns))[0]; initial = first + WARMUP - 1
    variance[initial] = np.mean(returns[first:initial + 1] ** 2)
    for index in range(initial + 1, len(out)): variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    out["ewma_vol_annual"] = np.sqrt(variance * 252); out["baseline"] = np.where(out.mom_126 > 0, np.minimum(1.0, TARGET / out.ewma_vol_annual), 0.0)
    out["return_date"], out["next_return"] = out.date.shift(-1), out.ret_1d.shift(-1)
    valid = out[FEATURES].notna().all(axis=1); out["eligible"] = valid.rolling(LOOKBACK).sum().eq(LOOKBACK) & out.next_return.notna()
    return out.iloc[np.flatnonzero(out.eligible.to_numpy())[0] - LOOKBACK + 1:].reset_index(drop=True)


def arrays(frame, mean, std, rows):
    values = (frame[FEATURES].to_numpy(np.float32) - mean) / std; padded = np.vstack((np.repeat(values[:1], LOOKBACK - 1, axis=0), values))
    return np.stack([padded[index:index + LOOKBACK] for index in rows])


class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__(); self.lstm = nn.LSTM(5, 8, batch_first=True); self.residual = nn.Linear(8, 1)
    def forward(self, x):
        hidden, _ = self.lstm(x); return LIMIT * torch.tanh(self.residual(hidden[:, -1, :]).squeeze(-1))


def lstm_positions(checkpoint_path, frame, rows):
    check = torch.load(checkpoint_path, weights_only=True); model = SharedLSTM(); model.load_state_dict(check["state_dict"]); model.eval()
    sequence = arrays(frame, np.asarray(check["normalization_mean"], np.float32), np.maximum(np.asarray(check["normalization_std"], np.float32), 1e-8), rows)
    with torch.no_grad(): adjustment = model(torch.tensor(sequence)).numpy()
    return np.clip(frame.baseline.to_numpy(float)[rows] + adjustment, 0, 1)


def metric(part):
    net = part.net.to_numpy(); nav = np.r_[1., np.cumprod(1 + net)]; vol = net.std(ddof=0)
    return pd.Series({"compound_net_pct": (nav[-1]-1)*100, "sharpe_net": net.mean()/max(vol,1e-8)*math.sqrt(252), "annual_vol_pct": vol*math.sqrt(252)*100, "max_drawdown_pct": (nav/np.maximum.accumulate(nav)-1).min()*100, "mean_exposure_pct": part.position.mean()*100, "turnover_total": part.turnover.sum(), "costs_total_pct": part.costs.sum()*100, "gross_sum_pct": part.gross.sum()*100, "net_sum_pct": part.net.sum()*100})


def main():
    if RUN.exists(): raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        status("running")
        freeze = json.loads((PANEL / "FREEZE_MANIFEST.json").read_text(encoding="utf-8")); hashes = {name: sha(PANEL / name) for name in EXPECTED}
        assert hashes == EXPECTED and "BIL" in freeze["excluded"]
        original = pd.read_csv(SOURCE22 / "results" / "daily_results.csv", parse_dates=["decision_date", "return_date"])
        alpha = pd.read_csv(SOURCE22 / "results" / "control_parameters.csv")
        lstm_log = pd.read_csv(SOURCE20 / "results" / "model_log.csv")
        assert set(original.strategy) == {"TSMOM", "Constant", "State", "LSTM"} and len(original) == 4338
        prices = pd.DataFrame(pl.read_parquet(PANEL / "main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)).rename(columns={"session_date":"date"}); prices.date = pd.to_datetime(prices.date)
        frame = frame_from_prices(prices); sample = frame.loc[frame.eligible].reset_index(drop=True); sample["row"] = np.flatnonzero(frame.eligible.to_numpy())
        rows = sample.row.to_numpy(); risk_rows, scaled_parts = [], []
        policy_previous = {(strategy, str(seed)): 0.0 for strategy, seed in original[["strategy","seed"]].drop_duplicates().itertuples(index=False, name=None)}
        for cycle, train_end in CYCLES:
            target = np.flatnonzero((sample.return_date >= pd.Timestamp(f"{cycle}-01-01")) & (sample.return_date <= min(pd.Timestamp(f"{cycle}-12-31"), pd.Timestamp("2026-11-17"))))
            pre = np.flatnonzero((sample.return_date <= train_end).to_numpy()); available = sample.return_date.iloc[pre[-1]]
            bridge, active = target[sample.date.iloc[target].to_numpy() <= available], target[sample.date.iloc[target].to_numpy() > available]
            assert len(bridge) == 1 and len(active) + len(bridge) == len(target)
            policy_positions = {("TSMOM", "shared"): frame.baseline.to_numpy(float)[rows]}
            p = alpha.loc[alpha.cycle.astype(str) == cycle]
            for control in ["Constant", "State"]:
                values = p.loc[p.strategy == control].iloc[0]
                adjustment = np.where(frame.baseline.to_numpy(float)[rows] > 0, values.alpha_long, values.alpha_cash)
                policy_positions[(control, "shared")] = np.clip(frame.baseline.to_numpy(float)[rows] + adjustment, 0, 1)
            for seed in [42, 101, 202]:
                log = lstm_log.loc[(lstm_log.variant == "cronologica") & (lstm_log.cycle.astype(str) == cycle) & (lstm_log.seed == seed)].iloc[0]
                policy_positions[("LSTM", str(seed))] = lstm_positions(SOURCE20 / log.checkpoint, frame, rows)
            for (strategy, seed), all_positions in policy_positions.items():
                risk_proxy = all_positions[pre] * sample.ewma_vol_annual.to_numpy(float)[pre]
                raw_scale = TARGET / risk_proxy.mean()
                scaled_history = np.clip(raw_scale * all_positions[pre], 0, 1)
                calibrated_forecast = np.mean(scaled_history * sample.ewma_vol_annual.to_numpy(float)[pre])
                cap_share = np.mean(raw_scale * all_positions[pre] > 1)
                risk_rows.append({"cycle":cycle,"strategy":strategy,"seed":seed,"precycle_observations":len(pre),"risk_target_pct":TARGET*100,"precycle_original_forecast_vol_pct":risk_proxy.mean()*100,"raw_scale":raw_scale,"precycle_capped_forecast_vol_pct":calibrated_forecast*100,"cap_bound_share_pct":cap_share*100})
                active_positions = np.clip(raw_scale * all_positions[active], 0, 1)
                previous = policy_previous[(strategy, seed)]
                parts=[]
                if len(bridge):
                    held=np.full(len(bridge), previous); parts.append(pd.DataFrame({"decision_date":sample.date.iloc[bridge].to_numpy(),"return_date":sample.return_date.iloc[bridge].to_numpy(),"position":held,"gross":held*sample.next_return.iloc[bridge].to_numpy(),"turnover":0.,"costs":0.,"is_bridge":True}))
                turnover=np.r_[abs(active_positions[0]-previous), abs(np.diff(active_positions))]
                parts.append(pd.DataFrame({"decision_date":sample.date.iloc[active].to_numpy(),"return_date":sample.return_date.iloc[active].to_numpy(),"position":active_positions,"gross":active_positions*sample.next_return.iloc[active].to_numpy(),"turnover":turnover,"costs":COST*turnover,"is_bridge":False}))
                output=pd.concat(parts,ignore_index=True); output["net"]=output.gross-output.costs; output.insert(0,"seed",seed); output.insert(0,"strategy",strategy); output.insert(0,"cycle",cycle); output["baseline_state"] = np.where(frame.baseline.to_numpy(float)[rows][target] > 0,"long","cash")
                scaled_parts.append(output); policy_previous[(strategy,seed)] = active_positions[-1]
        scaled=pd.concat(scaled_parts,ignore_index=True); risk=pd.DataFrame(risk_rows)
        assert scaled.groupby(["strategy","seed"]).size().eq(723).all() and not scaled.duplicated(["strategy","seed","return_date"]).any()
        assert np.allclose(scaled.net,scaled.gross-scaled.costs) and np.allclose(scaled.loc[scaled.is_bridge,["turnover","costs"]],0) and scaled.position.between(0,1).all()
        original_metrics=original.groupby(["strategy","seed"],sort=False).apply(metric,include_groups=False).reset_index(); scaled_metrics=scaled.groupby(["strategy","seed"],sort=False).apply(metric,include_groups=False).reset_index()
        original_metrics["comparison"]="original"; scaled_metrics["comparison"]="risk_comparable"; metrics=pd.concat([original_metrics,scaled_metrics],ignore_index=True)
        base=scaled.loc[scaled.strategy=="TSMOM",["return_date","position","gross","costs","net"]].rename(columns={"position":"base_position","gross":"base_gross","costs":"base_costs","net":"base_net"})
        attribution=scaled.loc[scaled.strategy!="TSMOM"].merge(base,on="return_date",validate="many_to_one"); attribution["delta_exposure"]=attribution.position-attribution.base_position; attribution["delta_gross"]=attribution.gross-attribution.base_gross; attribution["delta_costs"]=attribution.costs-attribution.base_costs; attribution["delta_net"]=attribution.net-attribution.base_net
        assert np.allclose(attribution.delta_net, attribution.delta_gross-attribution.delta_costs)
        state=attribution.groupby(["strategy","seed","baseline_state"],sort=False).agg(sessions=("return_date","size"),mean_delta_exposure=("delta_exposure","mean"),sum_delta_gross=("delta_gross","sum"),sum_delta_costs=("delta_costs","sum"),sum_delta_net=("delta_net","sum")).reset_index()
        pairs=[]; extremes=[]
        constant=scaled.loc[scaled.strategy=="Constant"].set_index("return_date")
        for seed in [42,101,202]:
            l=scaled.loc[(scaled.strategy=="LSTM")&(scaled.seed.astype(str)==str(seed))].set_index("return_date"); delta=l.net-constant.net
            pairs.append({"lstm_seed":seed,"mean_daily_net_diff_bps":delta.mean()*1e4,"std_daily_net_diff_bps":delta.std(ddof=0)*1e4,"position_correlation":l.position.corr(constant.position),"mean_abs_position_diff":(l.position-constant.position).abs().mean()})
            for label, dates in [("largest_gains",delta.nlargest(5).index),("largest_losses",delta.nsmallest(5).index)]:
                for date in dates: extremes.append({"lstm_seed":seed,"group":label,"return_date":date,"delta_net_bps":delta.loc[date]*1e4,"lstm_position":l.loc[date,"position"],"constant_position":constant.loc[date,"position"]})
        pairs=pd.DataFrame(pairs); extremes=pd.DataFrame(extremes)
        checks=pd.DataFrame({"check":["frozen panel hashes match","BIL excluded","original paths available","LSTM checkpoints reused without retraining","scale uses only pre-cycle causal forecast volatility","positions remain in [0,1]","723 returns per policy path","three bridge sessions per path","zero bridge turnover and costs","net identity","attribution identity"],"result":[True]*11})
        for data,name in [(scaled,"risk_comparable_daily.csv"),(risk,"risk_calibration.csv"),(metrics,"metrics_original_and_risk_comparable.csv"),(attribution,"risk_comparable_attribution_daily.csv"),(state,"risk_comparable_attribution_by_state.csv"),(pairs,"lstm_vs_constant_paired_daily.csv"),(extremes,"lstm_vs_constant_extremes.csv"),(checks,"verification_checks.csv")]: atomic_csv(data,RESULTS/name)
        fig,axes=plt.subplots(1,2,figsize=(12,4),layout="constrained")
        for strategy,part in scaled.loc[(scaled.strategy!="LSTM")|((scaled.strategy=="LSTM")&(scaled.seed.astype(str)=="42"))].groupby("strategy",sort=False): axes[0].plot(part.return_date,np.cumprod(1+part.net.to_numpy()),label=strategy)
        axes[0].set_title("XLF: NAV con presupuesto comun; LSTM 42"); axes[0].set_ylabel("valor inicial = 1"); axes[0].legend()
        risk_plot=risk.groupby("strategy",as_index=False).mean(numeric_only=True); axes[1].bar(risk_plot.strategy,risk_plot.precycle_capped_forecast_vol_pct); axes[1].axhline(TARGET*100,color="black",ls="--",label="objetivo 12%"); axes[1].set_title("Riesgo forecast causal tras limite 1x"); axes[1].set_ylabel("volatilidad anual (%)"); axes[1].legend(); FIGURES.mkdir(parents=True,exist_ok=True); fig.savefig(FIGURES/"risk_nav_and_forecast.png",dpi=150,bbox_inches="tight"); plt.close(fig)
        meta={"panel_hashes":hashes,"risk_target_annual_pct":TARGET*100,"scaling":"cycle-specific scale = target / mean(pre-cycle position * EWMA annual volatility); positions clipped to [0,1]","source_lstm":str(SOURCE20),"source_controls":str(SOURCE22),"runtime":{"python":sys.version,"torch":torch.__version__,"numpy":np.__version__}}
        atomic_json(meta,RUN/"analysis_metadata.json"); status("completed",exit_code=0,risk_paths=len(scaled.groupby(["strategy","seed"])),lstm_reused=3)
    except Exception:
        RUN.mkdir(parents=True,exist_ok=True); (RUN/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8"); status("failed",exit_code=1,traceback_file="error_traceback.txt"); raise

if __name__=="__main__": main()
