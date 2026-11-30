"""Diagnóstico offline de paridad LSTM entre DMN-05 y DMN-08, limitado al ciclo 2024."""
from __future__ import annotations
import hashlib, json, math, random, sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[3]
NB05 = ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"05_cross_asset_lstm_transfer.ipynb"
NB08 = ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"08_history_diversity_factorial.ipynb"
GOLD = ROOT/"Momentum_systematic_strategies"/"data"/"gold"/"daily_series"/"etf"
FROZEN = ROOT/"Momentum_systematic_strategies"/"data"/"gold_versions"/"dmn_historical_2010_v1"
OUT = ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"review"/"qr_dmn15_lstm_parity"
OUT.mkdir(parents=True, exist_ok=True)

SEED,EPOCHS,LR=42,80,.01
START=pd.Timestamp("2018-01-02")
LOOKBACK,LAMBDA,WARMUP,TARGET,LIMIT,COST=63,.94,20,.12,.20,.0005
ASSETS=["SPY","QQQ","IWM","IWD","IWF","XLE"]
TRANSFER="XLF"
FEATURES=["ret_1d","mom_21","mom_63","mom_126","ewma_vol_annual"]
TRAIN_END=pd.Timestamp("2023-12-31")
EVAL_START,EVAL_END=pd.Timestamp("2024-01-02"),pd.Timestamp("2024-12-31")
torch.set_num_threads(1)

def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def vector_hash(parts):
    h=hashlib.sha256()
    for array in parts:
        h.update(np.ascontiguousarray(array).tobytes())
    return h.hexdigest()

def old_frame(symbol):
    raw=pl.read_parquet(GOLD/(symbol+".parquet")).select("session_date","adjusted_close").sort("session_date")
    f=pd.DataFrame(raw.filter(pl.col("session_date")>=START.date()).to_dict(as_series=False)).rename(columns={"session_date":"date","adjusted_close":"price"})
    return features(f, "date", False)

def frozen_frame(prices,symbol):
    f=prices.loc[prices.date>=START,["date",symbol]].rename(columns={symbol:"price"}).copy()
    return features(f,"date",True)

def features(f,date_column,trim):
    f=f.copy()
    f[date_column]=pd.to_datetime(f[date_column])
    f["ret_1d"]=f.price.pct_change()
    for horizon in (21,63,126): f["mom_"+str(horizon)]=np.log(f.price/f.price.shift(horizon))
    returns=f.ret_1d.to_numpy(float); variance=np.full(len(f),np.nan)
    first=np.flatnonzero(np.isfinite(returns))[0]; initial=first+WARMUP-1
    variance[initial]=np.mean(returns[first:initial+1]**2)
    for index in range(initial+1,len(f)): variance[index]=LAMBDA*variance[index-1]+(1-LAMBDA)*returns[index]**2
    f["ewma_vol_annual"]=np.sqrt(variance*252)
    f["baseline"]=np.where(f.mom_126>0,np.minimum(1.,TARGET/f.ewma_vol_annual),0.)
    f["return_date"]=f[date_column].shift(-1)
    f["next_return"]=f.ret_1d.shift(-1)
    eligible=f[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK) & f.next_return.notna()
    f["eligible"]=eligible
    if trim:
        first_eligible=np.flatnonzero(eligible.to_numpy())[0]
        f=f.iloc[first_eligible-LOOKBACK+1:].reset_index(drop=True)
    f["row"]=np.arange(len(f))
    return f

def common_samples(frames):
    dates=set.intersection(*(set(frames[s].loc[frames[s].eligible,"date"]) for s in ASSETS))
    samples={s:frames[s].loc[frames[s].eligible & frames[s].date.isin(dates)].reset_index(drop=True) for s in ASSETS}
    xlf=frames[TRANSFER].loc[frames[TRANSFER].eligible].reset_index(drop=True)
    return samples,xlf,dates

def arrays_v05(frame, sample, mean, std):
    full=(frame[FEATURES].to_numpy(np.float32)-mean)/std
    rows=sample.row.to_numpy()
    seq=np.stack([full[index-LOOKBACK+1:index+1] for index in rows])
    return seq,full[rows],sample.baseline.to_numpy(np.float32),sample.next_return.to_numpy(np.float32)

def arrays_v08(frame, sample, mean, std):
    full=(frame[FEATURES].to_numpy(np.float32)-mean)/std
    padded=np.vstack((np.repeat(full[:1],LOOKBACK-1,axis=0),full))
    rows=sample.row.to_numpy()
    seq=np.stack([padded[index:index+LOOKBACK] for index in rows])
    return seq,full[rows],sample.baseline.to_numpy(np.float32),sample.next_return.to_numpy(np.float32)

def build_old():
    frames={s:old_frame(s) for s in ASSETS+[TRANSFER]}
    samples,xlf,dates=common_samples(frames)
    gold_end=min(samples[s].return_date.max() for s in ASSETS)
    xlf=xlf.loc[xlf.return_date<=gold_end].reset_index(drop=True)
    return frames,samples,xlf,dates,arrays_v05

def build_frozen():
    raw=pl.read_parquet(FROZEN/"main_adjusted_close.parquet").sort("session_date").to_dict(as_series=False)
    prices=pd.DataFrame(raw).rename(columns={"session_date":"date"});prices.date=pd.to_datetime(prices.date)
    frames={s:frozen_frame(prices,s) for s in ASSETS+[TRANSFER]}
    samples,xlf,dates=common_samples(frames)
    return frames,samples,xlf,dates,arrays_v08

class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__();self.lstm=nn.LSTM(5,8,num_layers=1,batch_first=True);self.residual=nn.Linear(8,1);nn.init.zeros_(self.residual.weight);nn.init.zeros_(self.residual.bias)
    def forward(self,x):
        hidden,_=self.lstm(x);return LIMIT*torch.tanh(self.residual(hidden[:,-1,:]).squeeze(-1))

def predict(model,x):
    assets,time=x.shape[:2]
    return model(x.reshape(assets*time,*x.shape[2:])).reshape(assets,time)

def state_hash(model):
    return vector_hash([value.detach().cpu().numpy() for value in model.state_dict().values()])

def loss_and_grads(x,base,returns,indices):
    np.random.seed(SEED);random.seed(SEED);torch.manual_seed(SEED)
    model=SharedLSTM();initial=state_hash(model)
    optimizer=torch.optim.Adam(model.parameters(),lr=LR)
    ix=torch.tensor(indices,dtype=torch.long)
    optimizer.zero_grad()
    position=torch.clamp(base[:,ix]+predict(model,x[:,ix]),0,1)
    turnover=(position[:,1:]-position[:,:-1]).abs()
    net=position[:,1:]*returns[:,ix][:,1:]-COST*turnover
    portfolio=net.mean(0)
    loss=-(portfolio.mean()/portfolio.std(unbiased=False).clamp_min(1e-6)*math.sqrt(252))
    loss.backward()
    gradients={name:parameter.grad.detach().cpu().numpy().copy() for name,parameter in model.named_parameters()}
    return model,initial,float(loss.detach()),gradients

def train_exact(x,base,returns,indices):
    model,initial,_,_=loss_and_grads(x,base,returns,indices)
    optimizer=torch.optim.Adam(model.parameters(),lr=LR);ix=torch.tensor(indices,dtype=torch.long)
    for _ in range(EPOCHS):
        optimizer.zero_grad()
        position=torch.clamp(base[:,ix]+predict(model,x[:,ix]),0,1)
        turnover=(position[:,1:]-position[:,:-1]).abs()
        portfolio=(position[:,1:]*returns[:,ix][:,1:]-COST*turnover).mean(0)
        loss=-(portfolio.mean()/portfolio.std(unbiased=False).clamp_min(1e-6)*math.sqrt(252))
        loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);optimizer.step()
    return model,initial

def build_tensors(frames,samples,xlf,arrays):
    training_index=np.flatnonzero((samples[ASSETS[0]].return_date<=TRAIN_END).to_numpy())
    raw=np.concatenate([frames[s].loc[samples[s].row.to_numpy()[training_index],FEATURES].to_numpy(np.float32) for s in ASSETS])
    mean,std=raw.mean(0),np.maximum(raw.std(0),1e-8)
    seq=[];current=[];base=[];returns=[]
    for symbol in ASSETS:
        a,b,c,d=arrays(frames[symbol],samples[symbol],mean,std)
        seq.append(a);current.append(b);base.append(c);returns.append(d)
    xseq,xcurrent,xbase,xreturns=arrays(frames[TRANSFER],xlf,mean,std)
    return {"mean":mean,"std":std,"train_idx":training_index,"xseq":np.stack(seq),"xcur":np.stack(current),"base":np.stack(base),"returns":np.stack(returns),"xlf_seq":xseq,"xlf_base":xbase,"xlf_ret":xreturns}

def replay_2024(bundle,xlf):
    x=torch.tensor(bundle["xseq"]);base=torch.tensor(bundle["base"]);returns=torch.tensor(bundle["returns"])
    model,initial=train_exact(x,base,returns,bundle["train_idx"])
    with torch.no_grad():
        position=np.clip(bundle["xlf_base"]+predict(model,torch.tensor(bundle["xlf_seq"][None])).numpy().ravel(),0,1)
    target=np.flatnonzero((xlf.return_date>=EVAL_START)&(xlf.return_date<=EVAL_END))
    available=xlf.loc[bundle["train_idx"],"return_date"].max()
    bridge=target[xlf.loc[target,"date"].to_numpy()<=available]
    active=target[xlf.loc[target,"date"].to_numpy()>available]
    held=np.r_[np.zeros(len(bridge)),position[active]]
    turnover=np.r_[np.zeros(len(bridge)),abs(position[active][0]),abs(np.diff(position[active]))]
    net=held*xlf.loc[target,"next_return"].to_numpy()-COST*turnover
    nav=np.r_[1.,np.cumprod(1+net)]
    return {"initial_hash":initial,"sessions":len(target),"bridge_sessions":len(bridge),"active_sessions":len(active),"compound_return_pct":float((nav[-1]-1)*100),"sharpe":float(net.mean()/max(net.std(ddof=0),1e-8)*math.sqrt(252)),"position_hash":vector_hash([position.astype(np.float32)]),"net_hash":vector_hash([net.astype(np.float32)])}

def aligned_training_comparison(old,frozen):
    old_index=old["train_idx"]; frozen_index=frozen["train_idx"]
    return {
        "xseq_train":max_difference(old["xseq"][:,old_index],frozen["xseq"][:,frozen_index]),
        "xcur_train":max_difference(old["xcur"][:,old_index],frozen["xcur"][:,frozen_index]),
        "baseline_train":max_difference(old["base"][:,old_index],frozen["base"][:,frozen_index]),
        "returns_train":max_difference(old["returns"][:,old_index],frozen["returns"][:,frozen_index]),
    }

def max_difference(left,right):
    if left.shape != right.shape:return {"same_shape":False,"left_shape":list(left.shape),"right_shape":list(right.shape)}
    delta=np.asarray(left,dtype=float)-np.asarray(right,dtype=float)
    return {"same_shape":True,"max_abs":float(np.nanmax(np.abs(delta))),"mean_abs":float(np.nanmean(np.abs(delta))),"exact":bool(np.array_equal(left,right))}

def main():
    old_frames,old_samples,old_xlf,old_dates,old_arrays=build_old()
    frozen_frames,frozen_samples,frozen_xlf,frozen_dates,frozen_arrays=build_frozen()
    old=build_tensors(old_frames,old_samples,old_xlf,old_arrays)
    frozen=build_tensors(frozen_frames,frozen_samples,frozen_xlf,frozen_arrays)
    comparison={"calendar_train_equal":sorted(old_dates)==sorted(frozen_dates),"train_dates_old":len(old_dates),"train_dates_frozen":len(frozen_dates),"xlf_dates_old":len(old_xlf),"xlf_dates_frozen":len(frozen_xlf)}
    for name in ["mean","std","xseq","xcur","base","returns","xlf_seq","xlf_base","xlf_ret"]:
        comparison[name]=max_difference(old[name],frozen[name])
    comparison["aligned_training"] = aligned_training_comparison(old,frozen)
    ix_old,ix_frozen=old["train_idx"],frozen["train_idx"]
    comparison["train_indices"]=max_difference(ix_old,ix_frozen)
    price_differences=[]
    for symbol in ASSETS+[TRANSFER]:
        a=old_frames[symbol][["date","price"]].rename(columns={"price":"old"})
        b=frozen_frames[symbol][["date","price"]].rename(columns={"price":"frozen"})
        joined=a.merge(b,on="date",how="inner");ratio=joined.frozen/joined.old
        old_ret=joined.old.pct_change();frozen_ret=joined.frozen.pct_change()
        price_differences.append({"symbol":symbol,"common_dates":len(joined),"ratio_min":float(ratio.min()),"ratio_median":float(ratio.median()),"ratio_max":float(ratio.max()),"ratio_std":float(ratio.std()),"max_abs_simple_return_difference":float((old_ret-frozen_ret).abs().max()),"float32_price_exact":bool(np.array_equal(joined.old.to_numpy(np.float32),joined.frozen.to_numpy(np.float32)))})
    old_x=torch.tensor(old["xseq"]);old_b=torch.tensor(old["base"]);old_r=torch.tensor(old["returns"])
    frozen_x=torch.tensor(frozen["xseq"]);frozen_b=torch.tensor(frozen["base"]);frozen_r=torch.tensor(frozen["returns"])
    old_model,old_init,old_loss,old_grad=loss_and_grads(old_x,old_b,old_r,old["train_idx"])
    frozen_model,frozen_init,frozen_loss,frozen_grad=loss_and_grads(frozen_x,frozen_b,frozen_r,frozen["train_idx"])
    gradients={name:max_difference(old_grad[name],frozen_grad[name]) for name in old_grad}
    replay_old=replay_2024(old,old_xlf)
    replay_old_repeat=replay_2024(old,old_xlf)
    replay_frozen=replay_2024(frozen,frozen_xlf)
    output={"created_utc":datetime.now(timezone.utc).isoformat(),"source_hashes":{"notebook_05":sha256(NB05),"notebook_08":sha256(NB08),"old_gold_xlf":sha256(GOLD/"XLF.parquet"),"frozen_adjusted_close":sha256(FROZEN/"main_adjusted_close.parquet")},"implementation":{"architecture":"LSTM(5, 8, one layer, batch_first) plus zero-initialized Linear(8,1), tanh residual limit 0.20","seed":SEED,"epochs":EPOCHS,"learning_rate":LR,"cost":COST,"lookback":LOOKBACK},"inputs":comparison,"price_vintage_comparison":price_differences,"initialization":{"old_initial_hash":old_init,"frozen_initial_hash":frozen_init,"equal":old_init==frozen_init},"one_step":{"old_loss":old_loss,"frozen_loss":frozen_loss,"gradient_differences":gradients},"controlled_replay_2024":{"old_gold":replay_old,"old_gold_repeat":replay_old_repeat,"frozen_panel":replay_frozen,"old_repeat_exact":replay_old==replay_old_repeat}}
    (OUT/"parity_report.json").write_text(json.dumps(output,indent=2),encoding="utf-8")
    pd.DataFrame(price_differences).to_csv(OUT/"price_vintage_comparison.csv",index=False)
    pd.DataFrame([{"source":"old_gold",**replay_old},{"source":"old_gold_repeat",**replay_old_repeat},{"source":"frozen_panel",**replay_frozen}]).to_csv(OUT/"controlled_replay_2024.csv",index=False)
    print(json.dumps(output,indent=2))
if __name__=="__main__":main()

