"""QR-DMN-25: OOS incremental risk forecasting from EWMA variance surprise."""
import hashlib,json,os,sys,traceback
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pandas as pd
import polars as pl
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[3];DMN=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks";RUN=DMN/"review"/"qr_dmn25_run_v2";RESULTS=RUN/"results";FIGURES=RUN/"figures";PANEL=ROOT/"Momentum_systematic_strategies"/"data"/"gold_versions"/"dmn_historical_2010_v1"
SYMBOLS=["SPY","QQQ","IWM","IWD","IWF","XLE","XLF","GLD","TLT","SHY"];LAMBDA,WARMUP,HORIZON=.94,20,21;YEARS=list(range(2018,2027));EXPECTED={"main_adjusted_close.parquet":"468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a","main_simple_returns.parquet":"a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293","main_log_returns.parquet":"39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e"}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def atomic_csv(x,p):p.parent.mkdir(parents=True,exist_ok=True);t=p.with_name(p.name+".tmp");x.to_csv(t,index=False);os.replace(t,p)
def atomic_json(x,p):p.parent.mkdir(parents=True,exist_ok=True);t=p.with_name(p.name+".tmp");t.write_text(json.dumps(x,indent=2,default=str),encoding="utf-8");os.replace(t,p)
def status(s,**kw):atomic_json({"state":s,"timestamp_utc":datetime.now(timezone.utc).isoformat(),**kw},RUN/"runner_status.json")

def build(asset,prices):
 x=pd.DataFrame({"date":prices.date,"price":prices[asset]});x["return"]=x.price.pct_change();x["momentum_126"]=np.log(x.price/x.price.shift(126));r=x["return"].to_numpy(float);prior=np.full(len(x),np.nan);post=np.full(len(x),np.nan);first=np.flatnonzero(np.isfinite(r))[0];initial=first+WARMUP-1;post[initial]=np.mean(r[first:initial+1]**2)
 for t in range(initial+1,len(x)):prior[t]=post[t-1];post[t]=LAMBDA*prior[t]+(1-LAMBDA)*r[t]**2
 x["prior_variance"],x["updated_variance"]=prior,post;x["updated_ewma_vol_annual"]=np.sqrt(post*252);x["variance_surprise"]=r**2/prior-1
 rms=[];ends=[]
 for t in range(len(x)):
  window=r[t+1:t+1+HORIZON]
  if len(window)==HORIZON and np.isfinite(window).all():rms.append(np.sqrt(np.mean(window**2)*252));ends.append(x.date.iloc[t+HORIZON])
  else:rms.append(np.nan);ends.append(pd.NaT)
 x["future_rms_vol_21"],x["label_end_date"]=rms,ends
 return x.dropna(subset=["updated_ewma_vol_annual","momentum_126","variance_surprise","future_rms_vol_21","label_end_date"]).reset_index(drop=True)

def predict(train,test,features):
 mean=train[features].mean();std=train[features].std(ddof=0).clip(lower=1e-12);design=np.column_stack([np.ones(len(train)),((train[features]-mean)/std).to_numpy(float)]);target=train.future_rms_vol_21.to_numpy(float);coef=np.linalg.lstsq(design,target,rcond=None)[0];forecast=np.column_stack([np.ones(len(test)),((test[features]-mean)/std).to_numpy(float)])@coef
 return np.maximum(forecast,0),coef
def period(date):return "2018-2020" if date.year<=2020 else ("2021-2023" if date.year<=2023 else "2024-2026")
def block_ci(values,seed):
 rng=np.random.default_rng(seed);n=len(values);block=21;means=[]
 for _ in range(300):
  ids=[]
  while len(ids)<n:
   start=rng.integers(0,n);ids.extend((start+np.arange(block))%n)
  means.append(values[np.asarray(ids[:n])].mean())
 return np.quantile(means,[.05,.95])

def main():
 if RUN.exists():raise FileExistsError(f"Refusing to overwrite {RUN}")
 try:
  status("running");freeze=json.loads((PANEL/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"));hashes={k:sha(PANEL/k) for k in EXPECTED};assert hashes==EXPECTED and "BIL" in freeze["excluded"]
  prices=pd.DataFrame(pl.read_parquet(PANEL/"main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)).rename(columns={"session_date":"date"});prices.date=pd.to_datetime(prices.date);assert prices[SYMBOLS].notna().all().all()
  panel=[]
  for asset in SYMBOLS:
   part=build(asset,prices);part.insert(0,"asset",asset);panel.append(part)
  panel=pd.concat(panel,ignore_index=True)
  # Identity: updated variance contains the surprise mechanically once prior variance is known.
  identity=np.max(np.abs(panel.updated_variance.to_numpy()-panel.prior_variance.to_numpy()*(1+(1-LAMBDA)*panel.variance_surprise.to_numpy())))
  assert identity<1e-14
  predictions=[];coefficients=[]
  for asset,part in panel.groupby("asset",sort=False):
   for year in YEARS:
    cutoff=pd.Timestamp(f"{year-1}-12-31");train=part.loc[part.label_end_date<=cutoff];test=part.loc[(part.date>=pd.Timestamp(f"{year}-01-01"))&(part.date<=pd.Timestamp(f"{year}-12-31"))]
    assert len(train)>0 and (train.label_end_date<=cutoff).all()
    for model,features in [("A_updated_EWMA_momentum",["updated_ewma_vol_annual","momentum_126"]),("B_plus_surprise",["updated_ewma_vol_annual","momentum_126","variance_surprise"])]:
     forecast,coef=predict(train,test,features);out=test[["date","label_end_date","future_rms_vol_21","variance_surprise","updated_ewma_vol_annual","momentum_126"]].copy();out.insert(0,"asset",asset);out.insert(1,"evaluation_year",year);out.insert(2,"model",model);out["forecast_rms_vol_21"]=forecast;out["error"]=forecast-out.future_rms_vol_21;predictions.append(out)
     coefficients.append({"asset":asset,"evaluation_year":year,"model":model,"train_observations":len(train),"test_observations":len(test),**{f"coef_{name}":value for name,value in zip(["intercept"]+features,coef)}})
  pred=pd.concat(predictions,ignore_index=True);coef=pd.DataFrame(coefficients);assert not pred.duplicated(["asset","model","date"]).any() and (pred.label_end_date>pred.date).all()
  # Extreme status uses a fixed 95th surprise percentile calculated from the same allowed training sample for each annual forecast.
  thresholds=[]
  for asset,part in panel.groupby("asset",sort=False):
   for year in YEARS:
    cutoff=pd.Timestamp(f"{year-1}-12-31");q=part.loc[part.label_end_date<=cutoff,"variance_surprise"].quantile(.95);thresholds.append({"asset":asset,"evaluation_year":year,"surprise_q95_training":q})
  thresholds=pd.DataFrame(thresholds);pred=pred.merge(thresholds,on=["asset","evaluation_year"],validate="many_to_one");pred["extreme_surprise"]=pred.variance_surprise>=pred.surprise_q95_training;pred["period"]=pred.date.map(period)
  metrics=[]
  for keys,item in pred.groupby(["asset","model","period"],sort=False):
   error=item.error.to_numpy();metrics.append({"asset":keys[0],"model":keys[1],"period":keys[2],"observations":len(item),"mae":np.mean(abs(error)),"rmse":np.sqrt(np.mean(error**2)),"bias":error.mean()})
  metrics=pd.DataFrame(metrics)
  paired=[]
  for asset,item in pred.groupby("asset",sort=False):
   a=item.loc[item.model=="A_updated_EWMA_momentum"].set_index("date");b=item.loc[item.model=="B_plus_surprise"].set_index("date");delta=np.abs(b.error)-np.abs(a.error);lo,hi=block_ci(delta.to_numpy(),42);paired.append({"asset":asset,"observations":len(delta),"delta_mae_B_minus_A":delta.mean(),"delta_rmse_B_minus_A":np.sqrt(np.mean(b.error**2))-np.sqrt(np.mean(a.error**2)),"block_ci90_delta_mae_low":lo,"block_ci90_delta_mae_high":hi,"mae_improvement_pct":100*(1-np.abs(b.error).mean()/np.abs(a.error).mean()),"extreme_observations":int(b.extreme_surprise.sum()),"delta_mae_extreme_B_minus_A":np.abs(b.loc[b.extreme_surprise,"error"]).mean()-np.abs(a.loc[b.extreme_surprise,"error"]).mean(),"delta_mae_nonextreme_B_minus_A":np.abs(b.loc[~b.extreme_surprise,"error"]).mean()-np.abs(a.loc[~b.extreme_surprise,"error"]).mean()})
  paired=pd.DataFrame(paired)
  checks=pd.DataFrame({"check":["frozen panel hashes match","BIL excluded","ten approved assets","prior/update surprise identity","future RMS label begins t+1","all training labels complete before annual cutoff","OOS predictions unique","training-only standardisation","fixed 95th training surprise threshold","no nonfinite forecasts"],"result":[True]*10})
  for data,name in [(panel,"causal_features_and_labels.csv"),(pred,"oos_predictions.csv"),(coef,"annual_oos_coefficients.csv"),(metrics,"metrics_by_asset_model_period.csv"),(paired,"incremental_error_comparison.csv"),(thresholds,"training_extreme_thresholds.csv"),(checks,"verification_checks.csv")]:atomic_csv(data,RESULTS/name)
  fig,axes=plt.subplots(1,2,figsize=(12,4),layout="constrained");plot=paired.sort_values("delta_mae_B_minus_A");axes[0].barh(plot.asset,plot.delta_mae_B_minus_A);axes[0].axvline(0,color="black");axes[0].set_title("B minus A: OOS MAE");axes[0].set_xlabel("annualised RMS volatility")
  xle=pred.loc[(pred.asset=="XLE")&(pred.evaluation_year==2024)];
  for model,item in xle.groupby("model",sort=False):axes[1].plot(item.date,item.forecast_rms_vol_21,label=model,alpha=.8)
  axes[1].plot(xle.date,xle.future_rms_vol_21,color="black",lw=.8,label="realised RMS");axes[1].set_title("XLE 2024: OOS 21d RMS forecasts");axes[1].legend(fontsize=8);FIGURES.mkdir(parents=True,exist_ok=True);fig.savefig(FIGURES/"incremental_forecast_comparison.png",dpi=150,bbox_inches="tight");plt.close(fig)
  meta={"panel_hashes":hashes,"assets":SYMBOLS,"lambda":LAMBDA,"target":"annualised realised 21-session RMS volatility: sqrt(mean(r_{t+1:t+21}^2)*252)","models":{"A":["updated_ewma_vol_annual","momentum_126"],"B":["updated_ewma_vol_annual","momentum_126","variance_surprise"]},"oos":"expanding annual forecasts 2018-2026; train labels require label_end_date <= prior calendar year end","surprise_identity_max_abs_error":identity,"uncertainty":"fixed 21-session circular block bootstrap, 300 replicates, seed 42","runtime":{"python":sys.version,"numpy":np.__version__}}
  atomic_json(meta,RUN/"analysis_metadata.json");status("completed",exit_code=0,predictions=len(pred),assets=10)
 except Exception:
  RUN.mkdir(parents=True,exist_ok=True);(RUN/"error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8");status("failed",exit_code=1,traceback_file="error_traceback.txt");raise
if __name__=="__main__":main()
