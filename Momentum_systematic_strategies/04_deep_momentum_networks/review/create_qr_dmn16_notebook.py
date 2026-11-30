"""Genera la notebook 09 de estabilidad; no modifica notebooks previas."""
from pathlib import Path
import nbformat as nbf

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"09_training_stability.ipynb"

cells=[]
def md(source,identifier): cells.append(nbf.v4.new_markdown_cell(source,id=identifier))
def code(source,identifier): cells.append(nbf.v4.new_code_cell(source,id=identifier))

md("""# Deep Momentum Networks — Laboratorio 09

## <b>Estabilidad del entrenamiento</b>

> ¿Cuánto depende el comportamiento económico de las redes de su inicialización aleatoria y qué tan estable es la aparente contribución de historia adicional?

La comparación usa solamente las condiciones A y B del panel congelado. Los años 2024–2026 y XLF ya fueron examinados: todos los resultados son exploratorios.""","title")

md("""## <b>Block 01 — Datos, contrato y entorno</b>

> Se verifica el manifiesto y los hashes del panel congelado antes de crear entradas. XLF queda fuera de calendario, normalización y gradientes de entrenamiento.""","block-01")
code("""import hashlib, json, math, os, platform, random, sys
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

torch.set_num_threads(1)
SEEDS=[42,101,202]
EPOCHS,LR=80,.01
LOOKBACK,LAMBDA,WARMUP,TARGET,LIMIT,COST=63,.94,20,.12,.20,.0005
EVAL_START,EVAL_END=pd.Timestamp('2024-01-02'),pd.Timestamp('2026-11-17')
XLF='XLF'
CONDITIONS={
    'A · 2018+ / equity styles':(pd.Timestamp('2018-01-02'),['SPY','QQQ','IWM','IWD','IWF','XLE']),
    'B · 2010+ / equity styles':(pd.Timestamp('2010-01-04'),['SPY','QQQ','IWM','IWD','IWF','XLE']),
}
CYCLES=[('2024',pd.Timestamp('2023-12-31')),('2025',pd.Timestamp('2024-12-31')),('2026',pd.Timestamp('2025-12-31'))]
FEATURES=['ret_1d','mom_21','mom_63','mom_126','ewma_vol_annual']

def repo_root():
    for p in (Path.cwd().resolve(),*Path.cwd().resolve().parents):
        if (p/'Momentum_systematic_strategies').is_dir(): return p
    raise FileNotFoundError('No se encontró la raíz.')
def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()
ROOT=repo_root()
DATA=ROOT/'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
RUN_DIR=ROOT/'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn16_run'
RUN_DIR.mkdir(parents=True,exist_ok=True)
freeze=json.loads((DATA/'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
assert freeze['dataset_version']=='dmn_historical_2010_v1' and 'BIL' in freeze['excluded']
for name in ('main_adjusted_close.parquet','main_simple_returns.parquet','main_log_returns.parquet'):
    assert sha256(DATA/name)==freeze['sha256'][name],name
raw=pl.read_parquet(DATA/'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)
prices=pd.DataFrame(raw).rename(columns={'session_date':'date'}); prices.date=pd.to_datetime(prices.date)
ENVIRONMENT={
    'python':sys.version,'numpy':np.__version__,'torch':torch.__version__,'platform':platform.platform(),
    'threads':torch.get_num_threads(),'deterministic_algorithms':torch.are_deterministic_algorithms_enabled(),
    'mkldnn_enabled':torch.backends.mkldnn.enabled,'cuda_available':torch.cuda.is_available(),
}
print('Panel congelado y entorno verificados.'); ENVIRONMENT""","setup")

md("""## <b>Block 02 — Modelo y construcción causal</b>

> Feedforward y LSTM conservan las cinco variables, pérdida Sharpe neto, coste de 5 bps, exposición long/cash y el límite residual de ±0.20. La primera actualización mantiene la cronología original; se registra el gradiente recurrente calculado inmediatamente después de ella.""","block-02")
code("""def make_frame(symbol,start):
    f=prices.loc[prices.date>=start,['date',symbol]].rename(columns={symbol:'price'}).copy()
    f['ret_1d']=f.price.pct_change()
    for h in (21,63,126): f[f'mom_{h}']=np.log(f.price/f.price.shift(h))
    r=f.ret_1d.to_numpy(float); v=np.full(len(f),np.nan); first=np.flatnonzero(np.isfinite(r))[0]; initial=first+WARMUP-1
    v[initial]=np.mean(r[first:initial+1]**2)
    for i in range(initial+1,len(f)): v[i]=LAMBDA*v[i-1]+(1-LAMBDA)*r[i]**2
    f['ewma_vol_annual']=np.sqrt(v*252)
    f['baseline']=np.where(f.mom_126>0,np.minimum(1.,TARGET/f.ewma_vol_annual),0.)
    f['return_date']=f.date.shift(-1); f['next_return']=f.ret_1d.shift(-1)
    f['eligible']=f[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK)&f.next_return.notna()
    first_eligible=np.flatnonzero(f.eligible.to_numpy())[0]
    f=f.iloc[first_eligible-LOOKBACK+1:].reset_index(drop=True); f['row']=np.arange(len(f))
    return f
def arrays(frame,mean,std,rows):
    full=(frame[FEATURES].to_numpy(np.float32)-mean)/std
    padded=np.vstack((np.repeat(full[:1],LOOKBACK-1,axis=0),full))
    return np.stack([padded[i:i+LOOKBACK] for i in rows]),full[rows],frame.baseline.to_numpy(np.float32)[rows],frame.next_return.to_numpy(np.float32)[rows]
class SharedFF(nn.Module):
    def __init__(self):
        super().__init__();self.hidden=nn.Linear(5,8);self.residual=nn.Linear(8,1)
        nn.init.zeros_(self.residual.weight);nn.init.zeros_(self.residual.bias)
    def forward(self,x): return LIMIT*torch.tanh(self.residual(torch.tanh(self.hidden(x))).squeeze(-1))
class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__();self.lstm=nn.LSTM(5,8,num_layers=1,batch_first=True);self.residual=nn.Linear(8,1)
        nn.init.zeros_(self.residual.weight);nn.init.zeros_(self.residual.bias)
    def forward(self,x):
        h,_=self.lstm(x);return LIMIT*torch.tanh(self.residual(h[:,-1,:]).squeeze(-1))
def pred(model,x):
    a,t=x.shape[:2];return model(x.reshape(a*t,*x.shape[2:])).reshape(a,t)
def state_hash(model):
    h=hashlib.sha256()
    for value in model.state_dict().values(): h.update(np.ascontiguousarray(value.detach().cpu().numpy()).tobytes())
    return h.hexdigest()
def objective(model,x,base,rets,ix):
    p=torch.clamp(base[:,ix]+pred(model,x[:,ix]),0,1)
    turnover=(p[:,1:]-p[:,:-1]).abs()
    portfolio=(p[:,1:]*rets[:,ix][:,1:]-COST*turnover).mean(0)
    return -(portfolio.mean()/portfolio.std(unbiased=False).clamp_min(1e-6)*math.sqrt(252))
def fit(model,x,base,rets,index):
    optimizer=torch.optim.Adam(model.parameters(),lr=LR); ix=torch.tensor(index,dtype=torch.long)
    initial_hash=state_hash(model); recurrent_norm=np.nan
    for epoch in range(EPOCHS):
        optimizer.zero_grad();loss=objective(model,x,base,rets,ix);loss.backward()
        if epoch==1 and isinstance(model,SharedLSTM):
            recurrent_norm=float(torch.sqrt(sum((p.grad.detach()**2).sum() for n,p in model.named_parameters() if n.startswith('lstm.'))))
        torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);optimizer.step()
    return model,initial_hash,recurrent_norm
def seed_all(seed):
    np.random.seed(seed);random.seed(seed);torch.manual_seed(seed)
print(pd.DataFrame({'model':['Feedforward','LSTM'],'trainable_parameters':[57,489]}))""","model")

md("""## <b>Block 03 — Prueba de persistencia y contabilidad</b>

> Cada archivo de condición, ciclo y semilla se sustituye atómicamente. La prueba no entrena redes y confirma que una sesión puente conserva la posición sin generar turnover ni coste ficticio.""","block-03")
code("""def atomic_csv(frame,path):
    temporary=path.with_name(path.name+'.tmp');frame.to_csv(temporary,index=False);os.replace(temporary,path)
def atomic_json(record,path):
    temporary=path.with_name(path.name+'.tmp');temporary.write_text(json.dumps(record,indent=2,default=str),encoding='utf-8');os.replace(temporary,path)
def economic_rows(sample,positions,previous,bridge,active):
    pieces=[]
    for subset,held,costed in ((bridge,np.full(len(bridge),previous),False),(active,positions[active],True)):
        if not len(subset):continue
        turnover=np.r_[abs(held[0]-previous),abs(np.diff(held))] if costed else np.zeros(len(subset))
        pieces.append(pd.DataFrame({'decision_date':sample.loc[subset,'date'].to_numpy(),'return_date':sample.loc[subset,'return_date'].to_numpy(),'position':held,'gross':held*sample.loc[subset,'next_return'].to_numpy(),'costs':COST*turnover,'turnover':turnover}))
        if costed:previous=held[-1]
    out=pd.concat(pieces,ignore_index=True);out['net']=out.gross-out.costs
    return out,previous
fixture=pd.DataFrame({'date':pd.to_datetime(['2023-12-29','2024-01-02']),'return_date':pd.to_datetime(['2024-01-02','2024-01-03']),'next_return':[.01,.02]})
check,held=economic_rows(fixture,np.array([.5,.5]),0.,np.array([0]),np.array([1]))
assert check.loc[0,'position']==0 and check.loc[0,'costs']==0 and check.loc[1,'turnover']==.5
probe=RUN_DIR/'persistence_probe.csv';atomic_csv(check,probe);assert probe.exists() and len(pd.read_csv(probe))==2;probe.unlink()
print('Persistencia y continuidad económica: OK')""","persistence")

md("""## <b>Block 04 — Walk-forward por semilla</b>

> El calendario de entrenamiento se construye solo con los seis ETFs de cada condición. XLF se utiliza después para inferencia y evaluación. Los retornos se asignan por fecha de realización y las posiciones se heredan entre ciclos.""","block-04")
code("""def run_condition(label,start,assets,seed):
    frames={s:make_frame(s,start) for s in assets+[XLF]}
    train_dates=set.intersection(*(set(frames[s].loc[frames[s].eligible,'date']) for s in assets))
    samples={s:frames[s].loc[frames[s].eligible&frames[s].date.isin(train_dates)].reset_index(drop=True) for s in assets}
    assert all(np.array_equal(samples[s].date,samples[assets[0]].date) for s in assets)
    xlf_rows=np.flatnonzero(frames[XLF].eligible.to_numpy());xlf_sample=frames[XLF].iloc[xlf_rows].reset_index(drop=True)
    parts=[];model_log=[];previous={key:0. for key in ['TSMOM','Feedforward','LSTM']}
    for year,train_end in CYCLES:
        train_idx=np.flatnonzero((samples[assets[0]].return_date<=train_end).to_numpy())
        raw_train=np.concatenate([frames[s].loc[samples[s].row.to_numpy()[train_idx],FEATURES].to_numpy(np.float32) for s in assets])
        mean,std=raw_train.mean(0),np.maximum(raw_train.std(0),1e-8)
        seq=[];current=[];base=[];returns=[]
        for s in assets:
            a,b,c,d=arrays(frames[s],mean,std,samples[s].row.to_numpy());seq.append(a);current.append(b);base.append(c);returns.append(d)
        xseq,xcur,xbase,xret=arrays(frames[XLF],mean,std,xlf_sample.row.to_numpy())
        xseq_train=torch.tensor(np.stack(seq));xcur_train=torch.tensor(np.stack(current));b=torch.tensor(np.stack(base));r=torch.tensor(np.stack(returns))
        seed_all(seed);lstm,lstm_hash,lstm_grad=fit(SharedLSTM(),xseq_train,b,r,train_idx);ff,ff_hash,_=fit(SharedFF(),xcur_train,b,r,train_idx)
        with torch.no_grad():
            positions={'TSMOM':xbase,'Feedforward':np.clip(xbase+pred(ff,torch.tensor(xcur[None])).numpy().ravel(),0,1),'LSTM':np.clip(xbase+pred(lstm,torch.tensor(xseq[None])).numpy().ravel(),0,1)}
        target=np.flatnonzero((xlf_sample.return_date>=max(EVAL_START,pd.Timestamp(f'{year}-01-01')))&(xlf_sample.return_date<=min(EVAL_END,pd.Timestamp(f'{year}-12-31'))))
        available=samples[assets[0]].loc[train_idx,'return_date'].max();bridge=target[xlf_sample.loc[target,'date'].to_numpy()<=available];active=target[xlf_sample.loc[target,'date'].to_numpy()>available]
        cycle=[]
        for strategy,position in positions.items():
            rows,previous[strategy]=economic_rows(xlf_sample,position,previous[strategy],bridge,active)
            rows.insert(0,'strategy',strategy);rows.insert(0,'seed',seed);rows.insert(0,'cycle',year);rows.insert(0,'condition',label);cycle.append(rows)
        cycle=pd.concat(cycle,ignore_index=True)
        assert not cycle.duplicated(['strategy','return_date']).any() and np.allclose(cycle.net,cycle.gross-cycle.costs)
        atomic_csv(cycle,RUN_DIR/f'condition_{label[0]}_cycle_{year}_seed_{seed}.csv')
        model_log.append({'condition':label,'cycle':year,'seed':seed,'training_dates':len(train_dates),'train_observations':len(train_idx),'lstm_initial_hash':lstm_hash,'ff_initial_hash':ff_hash,'lstm_recurrent_gradient_norm_after_first_update':lstm_grad,'bridge_returns':len(bridge),'active_returns':len(active)})
        atomic_json({'status':'completed_cycle','condition':label,'cycle':year,'seed':seed,'rows':len(cycle)},RUN_DIR/'progress.json')
        parts.append(cycle)
    return pd.concat(parts,ignore_index=True),pd.DataFrame(model_log)

daily_parts=[];logs=[]
for label,(start,assets) in CONDITIONS.items():
    for seed in SEEDS:
        d,l=run_condition(label,start,assets,seed);daily_parts.append(d);logs.append(l)
daily=pd.concat(daily_parts,ignore_index=True);model_log=pd.concat(logs,ignore_index=True)
assert not daily.duplicated(['condition','seed','strategy','return_date']).any()
assert daily.groupby(['condition','seed','strategy']).size().nunique()==1
assert daily.groupby(['condition','seed','strategy']).size().iloc[0]==723
atomic_csv(daily,RUN_DIR/'daily_all.csv');atomic_csv(model_log,RUN_DIR/'model_log.csv')
atomic_json({'status':'completed','rows':len(daily),'executions':36,'seeds':SEEDS},RUN_DIR/'runner_progress.json')
print('Entrenamientos completados:',36,'; retornos por combinación:',723)
display(model_log)""","walk")

md("""## <b>Block 05 — Estabilidad económica y de posiciones</b>

> La dispersión entre semillas describe sensibilidad de inicialización bajo este runtime. No convierte las diferencias en evidencia confirmatoria ni permite escoger una semilla ganadora.""","block-05")
code("""def metrics(part):
    n=part.net.to_numpy();nav=np.r_[1.,np.cumprod(1+n)];sd=n.std(ddof=0)
    return pd.Series({'retorno neto compuesto (%)':(nav[-1]-1)*100,'Sharpe neto':n.mean()/max(sd,1e-8)*math.sqrt(252),'volatilidad anual (%)':sd*math.sqrt(252)*100,'max drawdown (%)':(nav/np.maximum.accumulate(nav)-1).min()*100,'exposición media (%)':part.position.mean()*100,'turnover total':part.turnover.sum(),'costes totales (%)':part.costs.sum()*100})
summary=daily.groupby(['condition','seed','strategy'],sort=False).apply(metrics,include_groups=False).reset_index()
dispersion=summary.loc[summary.strategy!='TSMOM'].groupby(['condition','strategy']).agg(['mean','std','min','max'],numeric_only=True).reset_index()
pairs=[]
for condition,p in daily.groupby('condition'):
    for seed,q in p.groupby('seed'):
        ff=q.loc[q.strategy=='Feedforward'].set_index('return_date');lstm=q.loc[q.strategy=='LSTM'].set_index('return_date')
        pairs.append({'condition':condition,'seed':seed,'mean_daily_lstm_minus_ff_bps':((lstm.net-ff.net)*1e4).mean(),'std_daily_lstm_minus_ff_bps':((lstm.net-ff.net)*1e4).std(ddof=0),'position_correlation':lstm.position.corr(ff.position),'mean_abs_position_difference':(lstm.position-ff.position).abs().mean()})
pair_summary=pd.DataFrame(pairs)
ba=[]
a_label,b_label=list(CONDITIONS)
for seed in SEEDS:
    for strategy in ['Feedforward','LSTM']:
        a=daily.loc[(daily.condition==a_label)&(daily.seed==seed)&(daily.strategy==strategy)].set_index('return_date')
        b_=daily.loc[(daily.condition==b_label)&(daily.seed==seed)&(daily.strategy==strategy)].set_index('return_date')
        ba.append({'seed':seed,'strategy':strategy,'mean_daily_B_minus_A_bps':((b_.net-a.net)*1e4).mean(),'std_daily_B_minus_A_bps':((b_.net-a.net)*1e4).std(ddof=0),'mean_abs_position_B_minus_A':(b_.position-a.position).abs().mean()})
ba_summary=pd.DataFrame(ba)
display(summary.round(3));display(pair_summary.round(4));display(ba_summary.round(4))
fig,axes=plt.subplots(1,2,figsize=(12,4),sharey=True,layout='constrained')
for axis,(condition,p) in zip(axes,daily.loc[daily.strategy=='LSTM'].groupby('condition',sort=False)):
    for seed,q in p.groupby('seed'): axis.plot(q.return_date,q.position,label=f'seed {seed}',lw=1)
    axis.set_title(condition);axis.set_xlabel('fecha de retorno');axis.set_ylabel('exposición LSTM');axis.legend()
plt.show()
print('Gradientes recurrentes no nulos tras la primera actualización:',bool((model_log.lstm_recurrent_gradient_norm_after_first_update>0).all()))
print('Interpretación: variación entre semillas describe sensibilidad del entrenamiento bajo este entorno; no identifica por sí sola memoria útil ni valor económico estable.')""","results")

md("""## <b>Conclusión</b>

- Las condiciones A y B se evalúan con los mismos años y contabilidad causal.
- Las tablas separan dispersión entre semillas, diferencias LSTM–feedforward y B–A.
- Los gradientes recurrentes posteriores a la actualización inicial permiten comprobar que la parte recurrente recibe señal de entrenamiento.
- Los resultados son exploratorios: no seleccionan una semilla, una arquitectura ni una condición como candidata confirmada.
- La reproducibilidad futura depende de conservar hashes de inputs, versiones y configuración del backend junto con cada ejecución.""","conclusion")

nb=nbf.v4.new_notebook(cells=cells,metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3.13.2"}})
nbf.write(nb,OUT)
print(OUT)

