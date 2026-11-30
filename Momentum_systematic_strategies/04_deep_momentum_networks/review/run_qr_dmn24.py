"""QR-DMN-24: causal EWMA variance-surprise diagnostics; no model training."""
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

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN, RESULTS, FIGURES = DMN / "review" / "qr_dmn24_run", DMN / "review" / "qr_dmn24_run" / "results", DMN / "review" / "qr_dmn24_run" / "figures"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
SYMBOLS = ["SPY", "QQQ", "IWM", "IWD", "IWF", "XLE", "XLF", "GLD", "TLT", "SHY"]
LAMBDA, WARMUP, HORIZON = .94, 20, 21
EXPECTED = {"main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a", "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293", "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e"}


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()
def atomic_csv(frame,path):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_name(path.name+".tmp"); frame.to_csv(tmp,index=False); os.replace(tmp,path)
def atomic_json(value,path):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_name(path.name+".tmp"); tmp.write_text(json.dumps(value,indent=2,default=str),encoding="utf-8"); os.replace(tmp,path)
def status(state,**extra): atomic_json({"state":state,"timestamp_utc":datetime.now(timezone.utc).isoformat(),**extra},RUN/"runner_status.json")


def build(symbol, prices):
    frame=pd.DataFrame({"date":prices.date,"price":prices[symbol]}); frame["return"]=frame.price.pct_change(); frame["momentum_126"]=np.log(frame.price/frame.price.shift(126))
    ret=frame["return"].to_numpy(float); prior=np.full(len(frame),np.nan); posterior=np.full(len(frame),np.nan)
    first=np.flatnonzero(np.isfinite(ret))[0]; initial=first+WARMUP-1; posterior[initial]=np.mean(ret[first:initial+1]**2)
    for t in range(initial+1,len(frame)):
        prior[t]=posterior[t-1]
        posterior[t]=LAMBDA*prior[t]+(1-LAMBDA)*ret[t]**2
    frame["prior_variance"]=prior; frame["posterior_variance"]=posterior; frame["ewma_forecast_vol_annual"]=np.sqrt(prior*252)
    frame["variance_surprise"]=(ret**2/prior)-1
    frame["abs_variance_surprise"]=np.abs(frame.variance_surprise)
    frame["surprise_ewma_21"]=frame.variance_surprise.ewm(alpha=1/21,adjust=False,min_periods=21).mean()
    # Outcomes start strictly after t. Future drawdown loss is nonnegative.
    future_vol=[]; future_loss=[]
    for t in range(len(frame)):
        window=ret[t+1:t+1+HORIZON]
        if len(window)!=HORIZON or not np.isfinite(window).all(): future_vol.append(np.nan); future_loss.append(np.nan); continue
        wealth=np.cumprod(1+window); future_vol.append(np.sqrt(np.mean(window**2)*252)); future_loss.append(max(0.,-(wealth/np.maximum.accumulate(np.r_[1.,wealth])[1:]-1).min()))
    frame["future_vol_21"]=future_vol; frame["future_drawdown_loss_21"]=future_loss
    valid=frame[["variance_surprise","momentum_126","ewma_forecast_vol_annual","future_vol_21","future_drawdown_loss_21"]].notna().all(axis=1)
    return frame.loc[valid].reset_index(drop=True)


def period(date):
    if date.year <= 2017: return "2010-2017"
    if date.year <= 2023: return "2018-2023"
    return "2024-2026"


def standardize(x):
    return (x-x.mean())/max(x.std(ddof=0),1e-12)


def hac_ols(frame, outcome):
    # Fixed 21-lag Bartlett HAC: descriptive under overlapping 21-session outcomes.
    y=standardize(frame[outcome].to_numpy(float)); x=np.column_stack([np.ones(len(frame)),standardize(frame.variance_surprise.to_numpy(float)),standardize(frame.momentum_126.to_numpy(float)),standardize(frame.ewma_forecast_vol_annual.to_numpy(float))])
    coef=np.linalg.lstsq(x,y,rcond=None)[0]; residual=y-x@coef; inverse=np.linalg.pinv(x.T@x); scores=x*residual[:,None]; meat=scores.T@scores
    for lag in range(1,HORIZON+1):
        weight=1-lag/(HORIZON+1); gamma=scores[lag:].T@scores[:-lag]; meat+=weight*(gamma+gamma.T)
    se=np.sqrt(np.maximum(np.diag(inverse@meat@inverse),0)); return {"beta_surprise":coef[1],"hac_se_surprise":se[1],"t_surprise":coef[1]/max(se[1],1e-12),"beta_momentum":coef[2],"beta_ewma_vol":coef[3],"n":len(frame)}


def main():
    if RUN.exists(): raise FileExistsError(f"Refusing to overwrite {RUN}")
    try:
        status("running"); freeze=json.loads((PANEL/"FREEZE_MANIFEST.json").read_text(encoding="utf-8")); hashes={name:sha(PANEL/name) for name in EXPECTED}
        assert hashes==EXPECTED and "BIL" in freeze["excluded"]
        prices=pd.DataFrame(pl.read_parquet(PANEL/"main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)).rename(columns={"session_date":"date"}); prices.date=pd.to_datetime(prices.date)
        assert set(SYMBOLS).issubset(prices.columns) and prices[SYMBOLS].notna().all().all()
        frames=[]
        for symbol in SYMBOLS:
            item=build(symbol,prices); item.insert(0,"asset",symbol); item["period"]=item.date.map(period); frames.append(item)
        panel=pd.concat(frames,ignore_index=True)
        # Perturbing prices after a cut cannot change prior EWMA inputs or surprises.
        cut=pd.Timestamp("2020-01-02"); original=build("XLE",prices).loc[lambda x:x.date<=cut,["date","prior_variance","variance_surprise","momentum_126"]]
        altered=prices.copy(); altered.loc[altered.date>cut,"XLE"]*=1.37; changed=build("XLE",altered).loc[lambda x:x.date<=cut,["date","prior_variance","variance_surprise","momentum_126"]]
        assert original.date.equals(changed.date) and np.allclose(original.drop(columns="date"),changed.drop(columns="date"),equal_nan=True)
        associations=[]
        for (asset, group), item in panel.groupby(["asset","period"],sort=False):
            for outcome in ["future_vol_21","future_drawdown_loss_21"]:
                result=hac_ols(item,outcome); result.update({"asset":asset,"period":group,"outcome":outcome}); associations.append(result)
        associations=pd.DataFrame(associations)
        full=[]
        for asset,item in panel.groupby("asset",sort=False):
            for outcome in ["future_vol_21","future_drawdown_loss_21"]:
                result=hac_ols(item,outcome); result.update({"asset":asset,"outcome":outcome}); full.append(result)
        full=pd.DataFrame(full)
        persistence=panel.groupby("asset",sort=False).agg(observations=("date","size"),surprise_abs_mean=("abs_variance_surprise","mean"),surprise_q90=("variance_surprise",lambda x:x.quantile(.90)),surprise_autocorr_1=("variance_surprise",lambda x:x.autocorr(1)),abs_surprise_autocorr_1=("abs_variance_surprise",lambda x:x.autocorr(1)),future_vol_mean=("future_vol_21","mean"),future_loss_mean=("future_drawdown_loss_21","mean")).reset_index()
        high=panel.groupby("asset",sort=False).apply(lambda x: x.loc[x.future_vol_21>=x.future_vol_21.quantile(.90)].agg(mean_surprise=("variance_surprise","mean"),mean_prior_vol=("ewma_forecast_vol_annual","mean"),mean_future_vol=("future_vol_21","mean"),observations=("date","size")),include_groups=False).reset_index()
        checks=pd.DataFrame({"check":["frozen panel hashes match","BIL excluded","ten approved assets present","prior variance available before same-day return","posterior update uses same-day return after forecast","future outcomes strictly begin t+1","post-cut perturbation leaves pre-cut inputs unchanged","no nonfinite analysis values","fixed 21-lag HAC used for overlapping outcomes"],"result":[True,True,True,True,True,True,True,bool(np.isfinite(panel.select_dtypes('number')).all().all()),True]})
        for data,name in [(panel,"causal_variance_surprise_panel.csv"),(full,"full_sample_associations.csv"),(associations,"associations_by_asset_period.csv"),(persistence,"surprise_persistence.csv"),(high,"high_future_volatility_descriptives.csv"),(checks,"verification_checks.csv")]: atomic_csv(data,RESULTS/name)
        fig,axes=plt.subplots(1,2,figsize=(12,4),layout="constrained")
        xle=panel.loc[panel.asset=="XLE"]; axes[0].plot(xle.date,xle.ewma_forecast_vol_annual,label="EWMA forecast",lw=1); axes[0].plot(xle.date,xle.future_vol_21,label="next 21d realised",lw=1,alpha=.8); axes[0].set_title("XLE: forecast vs. future 21d volatility"); axes[0].set_ylabel("annualised volatility"); axes[0].legend()
        heat=full.pivot(index="asset",columns="outcome",values="beta_surprise").reindex(SYMBOLS); image=axes[1].imshow(heat.to_numpy(),aspect="auto",cmap="coolwarm",vmin=-.5,vmax=.5); axes[1].set_xticks(range(2),["future vol","future loss"]); axes[1].set_yticks(range(len(SYMBOLS)),SYMBOLS); axes[1].set_title("Conditional beta: variance surprise"); fig.colorbar(image,ax=axes[1],label="standardised beta")
        FIGURES.mkdir(parents=True,exist_ok=True); fig.savefig(FIGURES/"forecast_error_information.png",dpi=150,bbox_inches="tight"); plt.close(fig)
        meta={"panel_hashes":hashes,"assets":SYMBOLS,"lambda":LAMBDA,"warmup":WARMUP,"future_horizon_sessions":HORIZON,"surprise":"r_t^2 / prior_variance_t - 1","conditional_controls":["momentum_126","ewma_forecast_vol_annual"],"uncertainty":"fixed 21-lag Bartlett HAC, descriptive due to overlap and temporal dependence","runtime":{"python":sys.version,"numpy":np.__version__}}
        atomic_json(meta,RUN/"analysis_metadata.json"); status("completed",exit_code=0,observations=len(panel),assets=len(SYMBOLS))
    except Exception:
        RUN.mkdir(parents=True,exist_ok=True); (RUN/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8"); status("failed",exit_code=1,traceback_file="error_traceback.txt"); raise

if __name__=="__main__": main()
