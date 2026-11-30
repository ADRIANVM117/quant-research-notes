"""Create Lab 13: LSTM temporal-order ablation under the frozen condition B."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "13_temporal_order_ablation.ipynb"


def md(source, cell_id):
    cell = new_markdown_cell(source); cell["id"] = cell_id; return cell


def py(source, cell_id):
    cell = new_code_cell(source); cell["id"] = cell_id; return cell


cells = [
    md("""# Deep Momentum Networks — Laboratorio 13

# Información temporal y ablación del orden de secuencia

> Pregunta: ¿qué contribución tiene el orden cronológico de las observaciones sobre decisiones y resultados económicos de una LSTM? Las tres secuencias son controles metodológicos; no son políticas de producción ni estrategias seleccionadas retrospectivamente.""", "title"),
    md("""## <b>Block 01 — Diseño congelado</b>

> Se reproduce la condición B: historia desde 2010, entrenamiento compartido con SPY, QQQ, IWM, IWD, IWF y XLE; XLF queda excluido de calendario, normalización, pérdida y gradientes. La evaluación de transferencia usa XLF, walk-forward anual 2024–2026 y semillas 42, 101 y 202.

Las tres variantes tienen la misma LSTM de 489 parámetros, la misma pérdida Sharpe neto, 63 pasos, cinco variables, coste de 5 bps, inicialización residual nula, 80 épocas y `learning_rate=0.01`.

- **Cronológica:** ventana causal en orden temporal.
- **Orden alterado:** permuta determinista de los primeros 62 pasos; el paso actual permanece intacto.
- **Información actual:** repite $x_t$ durante los 63 pasos.
""", "block-01"),
    py(r'''import hashlib, json, math, os, platform, random, sys, traceback
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

torch.set_num_threads(1)
TRAIN_ASSETS, XLF = ['SPY','QQQ','IWM','IWD','IWF','XLE'], 'XLF'
SEEDS, VARIANTS = [42,101,202], ['cronologica','orden_alterado','informacion_actual']
EPOCHS, LR, LOOKBACK, LAMBDA, WARMUP, TARGET, LIMIT, COST = 80, .01, 63, .94, 20, .12, .20, .0005
EVAL_START, EVAL_END = pd.Timestamp('2024-01-02'), pd.Timestamp('2026-11-17')
CYCLES = [('2024',pd.Timestamp('2023-12-31')),('2025',pd.Timestamp('2024-12-31')),('2026',pd.Timestamp('2025-12-31'))]
FEATURES = ['ret_1d','mom_21','mom_63','mom_126','ewma_vol_annual']

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir(): return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')
def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(1024*1024),b''): digest.update(block)
    return digest.hexdigest()
ROOT=repo_root(); DATA=ROOT/'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
RUN_DIR=ROOT/'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run'
RESULTS_DIR, CHECKPOINT_DIR, FIGURES_DIR = RUN_DIR/'results', RUN_DIR/'checkpoints', RUN_DIR/'figures'
for folder in [RESULTS_DIR,CHECKPOINT_DIR,FIGURES_DIR]: folder.mkdir(parents=True,exist_ok=True)
freeze=json.loads((DATA/'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
EXPECTED={'main_adjusted_close.parquet':'468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a','main_simple_returns.parquet':'a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293','main_log_returns.parquet':'39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e'}
assert freeze['dataset_version']=='dmn_historical_2010_v1' and 'BIL' in freeze['excluded']
assert {name:sha256(DATA/name) for name in EXPECTED}==EXPECTED
prices=pd.DataFrame(pl.read_parquet(DATA/'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)).rename(columns={'session_date':'date'}); prices.date=pd.to_datetime(prices.date)
assert set(TRAIN_ASSETS+[XLF]).issubset(prices.columns) and prices[TRAIN_ASSETS+[XLF]].notna().all().all()
ENVIRONMENT={'python':sys.version,'numpy':np.__version__,'torch':torch.__version__,'platform':platform.platform(),'threads':torch.get_num_threads(),'deterministic_algorithms':torch.are_deterministic_algorithms_enabled(),'mkldnn_enabled':torch.backends.mkldnn.enabled,'cuda_available':torch.cuda.is_available()}
print('Panel y entorno congelados verificados.'); ENVIRONMENT''', "setup"),
    md("""## <b>Block 02 — Secuencias causales y pruebas sintéticas</b>

> La permutación usa solamente `activo`, fecha de decisión y semilla para construir un generador determinista. No reordena el paso final $x_t$, ni incorpora valores posteriores a $t$. La variante de información actual conserva la arquitectura, pero elimina el historial al repetir $x_t$.""", "block-02"),
    py(r'''def make_frame(symbol):
    frame=prices[['date',symbol]].rename(columns={symbol:'price'}).copy()
    frame['ret_1d']=frame.price.pct_change()
    for horizon in (21,63,126): frame[f'mom_{horizon}']=np.log(frame.price/frame.price.shift(horizon))
    returns=frame.ret_1d.to_numpy(float); variance=np.full(len(frame),np.nan)
    first=np.flatnonzero(np.isfinite(returns))[0]; initial=first+WARMUP-1
    variance[initial]=np.mean(returns[first:initial+1]**2)
    for index in range(initial+1,len(frame)): variance[index]=LAMBDA*variance[index-1]+(1-LAMBDA)*returns[index]**2
    frame['ewma_vol_annual']=np.sqrt(variance*252)
    frame['baseline']=np.where(frame.mom_126>0,np.minimum(1.,TARGET/frame.ewma_vol_annual),0.)
    frame['return_date'],frame['next_return']=frame.date.shift(-1),frame.ret_1d.shift(-1)
    frame['eligible']=frame[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK)&frame.next_return.notna()
    first_eligible=np.flatnonzero(frame.eligible.to_numpy())[0]
    frame=frame.iloc[first_eligible-LOOKBACK+1:].reset_index(drop=True); frame['row']=np.arange(len(frame))
    return frame

def arrays(frame,mean,std,rows):
    full=(frame[FEATURES].to_numpy(np.float32)-mean)/std
    padded=np.vstack((np.repeat(full[:1],LOOKBACK-1,axis=0),full))
    sequence=np.stack([padded[index:index+LOOKBACK] for index in rows])
    return sequence,frame.baseline.to_numpy(np.float32)[rows],frame.next_return.to_numpy(np.float32)[rows]

def permutation(asset,date,seed):
    text=f'{asset}|{pd.Timestamp(date).isoformat()}|{seed}'.encode('utf-8')
    return np.random.default_rng(int.from_bytes(hashlib.sha256(text).digest()[:8],'little')).permutation(LOOKBACK-1)

def transform_sequence(sequence,asset,dates,seed,variant):
    sequence=np.array(sequence,copy=True)
    if variant=='cronologica': return sequence
    if variant=='informacion_actual': return np.repeat(sequence[:,-1:,:],LOOKBACK,axis=1)
    if variant=='orden_alterado':
        for index,date in enumerate(dates): sequence[index,:-1,:]=sequence[index,permutation(asset,date,seed),:]
        return sequence
    raise ValueError(variant)

# Prueba sintética: conserva multiconjunto histórico, paso final y determinismo; la variante actual repite x_t.
synthetic=np.arange(2*LOOKBACK*5,dtype=np.float32).reshape(2,LOOKBACK,5); dates=pd.to_datetime(['2024-01-02','2024-01-03'])
chronological=transform_sequence(synthetic,'SPY',dates,42,'cronologica'); shuffled=transform_sequence(synthetic,'SPY',dates,42,'orden_alterado'); current=transform_sequence(synthetic,'SPY',dates,42,'informacion_actual')
assert np.array_equal(chronological,synthetic) and np.array_equal(shuffled[:,-1],synthetic[:,-1])
assert all(np.array_equal(np.sort(shuffled[i,:-1],axis=0),np.sort(synthetic[i,:-1],axis=0)) for i in range(2))
assert np.array_equal(shuffled,transform_sequence(synthetic,'SPY',dates,42,'orden_alterado')) and np.all(current==synthetic[:,-1:,:])
assert not np.array_equal(shuffled[:,:-1],synthetic[:,:-1])
print('Pruebas sintéticas de las tres secuencias: OK.')''', "sequences"),
    md("""## <b>Block 03 — Entrenamiento compartido y continuidad económica</b>

> En cada ciclo, los seis ETFs determinan calendario, normalización y pérdida. XLF se usa únicamente para inferencia. La primera sesión de 2024 permanece en efectivo; en 2025 y 2026 se conserva la posición heredada durante la sesión puente, sin rebalanceo ni coste ficticio. Las salidas de cada ciclo, pérdidas y checkpoints se persisten atómicamente.""", "block-03"),
    py(r'''class SharedLSTM(nn.Module):
    def __init__(self):
        super().__init__(); self.lstm=nn.LSTM(5,8,num_layers=1,batch_first=True); self.residual=nn.Linear(8,1)
        nn.init.zeros_(self.residual.weight); nn.init.zeros_(self.residual.bias)
    def forward(self,x):
        hidden,_=self.lstm(x); return LIMIT*torch.tanh(self.residual(hidden[:,-1,:]).squeeze(-1))

def parameter_hash(model):
    digest=hashlib.sha256()
    for value in model.state_dict().values(): digest.update(np.ascontiguousarray(value.detach().cpu().numpy()).tobytes())
    return digest.hexdigest()
def predict(model,x):
    assets,steps=x.shape[:2]; return model(x.reshape(assets*steps,*x.shape[2:])).reshape(assets,steps)
def objective(model,x,base,returns,index):
    position=torch.clamp(base[:,index]+predict(model,x[:,index]),0,1)
    turnover=(position[:,1:]-position[:,:-1]).abs()
    net=(position[:,1:]*returns[:,index][:,1:]-COST*turnover).mean(0)
    return -(net.mean()/net.std(unbiased=False).clamp_min(1e-6)*math.sqrt(252))
def seed_all(seed): np.random.seed(seed); random.seed(seed); torch.manual_seed(seed)
def atomic_csv(frame,path):
    temporary=path.with_name(path.name+'.tmp'); frame.to_csv(temporary,index=False); os.replace(temporary,path)
def atomic_json(value,path):
    temporary=path.with_name(path.name+'.tmp'); temporary.write_text(json.dumps(value,indent=2,default=str),encoding='utf-8'); os.replace(temporary,path)
def atomic_checkpoint(payload,path):
    temporary=path.with_name(path.name+'.tmp'); torch.save(payload,temporary); os.replace(temporary,path)
def fit(sequence,base,returns,index,seed):
    seed_all(seed); model=SharedLSTM(); initial_hash=parameter_hash(model); optimizer=torch.optim.Adam(model.parameters(),lr=LR); ix=torch.tensor(index,dtype=torch.long); history=[]; gradient=np.nan
    for epoch in range(EPOCHS):
        optimizer.zero_grad(); loss=objective(model,sequence,base,returns,ix); loss.backward()
        if epoch==1: gradient=float(torch.sqrt(sum((parameter.grad.detach()**2).sum() for name,parameter in model.named_parameters() if name.startswith('lstm.'))))
        torch.nn.utils.clip_grad_norm_(model.parameters(),1.0); optimizer.step(); history.append({'epoch':epoch+1,'loss':float(loss.detach())})
    return model,initial_hash,parameter_hash(model),gradient,history
def economic_rows(sample,positions,previous,bridge,active):
    pieces=[]
    for subset,held,costed in ((bridge,np.full(len(bridge),previous),False),(active,positions[active],True)):
        if not len(subset): continue
        turnover=np.r_[abs(held[0]-previous),abs(np.diff(held))] if costed else np.zeros(len(subset))
        pieces.append(pd.DataFrame({'decision_date':sample.loc[subset,'date'].to_numpy(),'return_date':sample.loc[subset,'return_date'].to_numpy(),'position':held,'gross':held*sample.loc[subset,'next_return'].to_numpy(),'costs':COST*turnover,'turnover':turnover,'is_bridge':not costed}))
        if costed: previous=held[-1]
    output=pd.concat(pieces,ignore_index=True); output['net']=output.gross-output.costs
    return output,previous

frames={asset:make_frame(asset) for asset in TRAIN_ASSETS+[XLF]}
train_dates=set.intersection(*(set(frames[asset].loc[frames[asset].eligible,'date']) for asset in TRAIN_ASSETS))
samples={asset:frames[asset].loc[frames[asset].eligible&frames[asset].date.isin(train_dates)].reset_index(drop=True) for asset in TRAIN_ASSETS}
assert all(np.array_equal(samples[asset].date,samples[TRAIN_ASSETS[0]].date) for asset in TRAIN_ASSETS)
xlf_rows=np.flatnonzero(frames[XLF].eligible.to_numpy()); xlf_sample=frames[XLF].iloc[xlf_rows].reset_index(drop=True)
assert not set(xlf_sample.date).difference(frames[XLF].date) and len(train_dates)>0
print(f'Calendario de entrenamiento: {len(train_dates)} fechas, construido sin XLF.')''', "models"),
    py(r'''daily_parts, model_logs, learning_parts = [], [], []
for seed in SEEDS:
    previous={variant:0. for variant in VARIANTS}
    for cycle,train_end in CYCLES:
        train_index=np.flatnonzero((samples[TRAIN_ASSETS[0]].return_date<=train_end).to_numpy())
        raw_train=np.concatenate([frames[asset].loc[samples[asset].row.to_numpy()[train_index],FEATURES].to_numpy(np.float32) for asset in TRAIN_ASSETS])
        mean,std=raw_train.mean(0),np.maximum(raw_train.std(0),1e-8)
        train_sequences=[]; train_base=[]; train_returns=[]
        for asset in TRAIN_ASSETS:
            sequence,base,returns=arrays(frames[asset],mean,std,samples[asset].row.to_numpy())
            train_sequences.append(sequence); train_base.append(base); train_returns.append(returns)
        xlf_sequence,xlf_base,xlf_returns=arrays(frames[XLF],mean,std,xlf_sample.row.to_numpy())
        target=np.flatnonzero((xlf_sample.return_date>=max(EVAL_START,pd.Timestamp(f'{cycle}-01-01')))&(xlf_sample.return_date<=min(EVAL_END,pd.Timestamp(f'{cycle}-12-31'))))
        available=samples[TRAIN_ASSETS[0]].loc[train_index,'return_date'].max()
        bridge=target[xlf_sample.loc[target,'date'].to_numpy()<=available]; active=target[xlf_sample.loc[target,'date'].to_numpy()>available]
        assert len(bridge)==1 and len(active)+len(bridge)==len(target)
        for variant in VARIANTS:
            transformed_train=np.stack([transform_sequence(sequence,asset,samples[asset].date.to_numpy(),seed,variant) for asset,sequence in zip(TRAIN_ASSETS,train_sequences)])
            transformed_xlf=transform_sequence(xlf_sequence,XLF,xlf_sample.date.to_numpy(),seed,variant)
            model,initial_hash,final_hash,gradient,history=fit(torch.tensor(transformed_train),torch.tensor(np.stack(train_base)),torch.tensor(np.stack(train_returns)),train_index,seed)
            with torch.no_grad(): position=np.clip(xlf_base+predict(model,torch.tensor(transformed_xlf[None])).numpy().ravel(),0,1)
            rows,previous[variant]=economic_rows(xlf_sample,position,previous[variant],bridge,active)
            rows.insert(0,'variant',variant); rows.insert(0,'seed',seed); rows.insert(0,'cycle',cycle); daily_parts.append(rows)
            checkpoint=CHECKPOINT_DIR/f'lstm_{variant}_cycle_{cycle}_seed_{seed}.pt'
            atomic_checkpoint({'state_dict':{key:value.detach().cpu() for key,value in model.state_dict().items()},'variant':variant,'seed':seed,'cycle':cycle,'initial_hash':initial_hash,'final_hash':final_hash,'normalization_mean':mean.tolist(),'normalization_std':std.tolist(),'config':{'lookback':LOOKBACK,'features':FEATURES,'epochs':EPOCHS,'learning_rate':LR,'cost':COST}},checkpoint)
            model_logs.append({'variant':variant,'seed':seed,'cycle':cycle,'training_dates':len(train_dates),'train_observations':len(train_index),'bridge_returns':len(bridge),'active_returns':len(active),'initial_hash':initial_hash,'final_hash':final_hash,'checkpoint':checkpoint.relative_to(RUN_DIR).as_posix(),'checkpoint_sha256':sha256(checkpoint),'recurrent_gradient_norm_after_first_update':gradient})
            learning_parts.append(pd.DataFrame(history).assign(variant=variant,seed=seed,cycle=cycle))
            cycle_file=RESULTS_DIR/f'daily_{variant}_cycle_{cycle}_seed_{seed}.csv'; atomic_csv(rows,cycle_file)
            atomic_json({'status':'completed_cycle','variant':variant,'seed':seed,'cycle':cycle,'rows':len(rows)},RUN_DIR/'progress.json')
daily=pd.concat(daily_parts,ignore_index=True); model_log=pd.DataFrame(model_logs); learning=pd.concat(learning_parts,ignore_index=True)
assert not daily.duplicated(['variant','seed','return_date']).any() and np.allclose(daily.net,daily.gross-daily.costs)
counts=daily.groupby(['variant','seed']).agg(returns=('return_date','size'),bridges=('is_bridge','sum'),decisions=('is_bridge',lambda x:(~x).sum()))
assert (counts.returns==723).all() and (counts.bridges==3).all() and (counts.decisions==720).all()
assert np.allclose(daily.loc[daily.is_bridge,['costs','turnover']],0)
assert (model_log.recurrent_gradient_norm_after_first_update>0).all() and model_log.initial_hash.groupby([model_log.seed,model_log.cycle]).nunique().eq(1).all()
atomic_csv(daily,RESULTS_DIR/'daily_all.csv'); atomic_csv(model_log,RESULTS_DIR/'model_log.csv'); atomic_csv(learning,RESULTS_DIR/'learning_curves.csv'); atomic_csv(counts.reset_index(),RESULTS_DIR/'temporal_reconciliation.csv')
atomic_json({'status':'completed','trainings':len(model_log),'variants':VARIANTS,'seeds':SEEDS,'cycles':[x[0] for x in CYCLES],'daily_rows':len(daily)},RUN_DIR/'runner_progress.json')
print(f'{len(model_log)} entrenamientos completos; {len(daily):,} filas económicas guardadas.')''', "walk-forward"),
    md("""## <b>Block 04 — Comparación económica y estabilidad</b>

> Las diferencias diarias se calculan sobre las mismas fechas de XLF. La comparación muestra controles de memoria: ninguna variante se propone para producción y los años evaluados ya se examinaron anteriormente.""", "block-04"),
    py(r'''def metrics(part):
    net=part.net.to_numpy(); nav=np.r_[1.,np.cumprod(1+net)]; volatility=net.std(ddof=0)
    return pd.Series({'retorno neto compuesto (%)':(nav[-1]-1)*100,'Sharpe neto':net.mean()/max(volatility,1e-8)*math.sqrt(252),'volatilidad anual (%)':volatility*math.sqrt(252)*100,'max drawdown (%)':(nav/np.maximum.accumulate(nav)-1).min()*100,'exposición media (%)':part.position.mean()*100,'turnover total':part.turnover.sum(),'costes totales (%)':part.costs.sum()*100})
summary=daily.groupby(['variant','seed'],sort=False).apply(metrics,include_groups=False).reset_index()
paired=[]
for seed in SEEDS:
    matrices={variant:daily.loc[(daily.variant==variant)&(daily.seed==seed)].set_index('return_date') for variant in VARIANTS}
    for left,right in [('cronologica','orden_alterado'),('cronologica','informacion_actual'),('orden_alterado','informacion_actual')]:
        paired.append({'seed':seed,'left':left,'right':right,'mean_daily_net_left_minus_right_bps':((matrices[left].net-matrices[right].net)*1e4).mean(),'std_daily_net_left_minus_right_bps':((matrices[left].net-matrices[right].net)*1e4).std(ddof=0),'position_correlation':matrices[left].position.corr(matrices[right].position),'mean_abs_position_difference':(matrices[left].position-matrices[right].position).abs().mean()})
paired=pd.DataFrame(paired)
stability=[]
for variant,part in daily.groupby('variant'):
    paths={seed:part.loc[part.seed==seed].set_index('return_date').position for seed in SEEDS}
    for index,left in enumerate(SEEDS):
        for right in SEEDS[index+1:]: stability.append({'variant':variant,'seed_left':left,'seed_right':right,'position_correlation':paths[left].corr(paths[right]),'mean_abs_position_difference':(paths[left]-paths[right]).abs().mean()})
stability=pd.DataFrame(stability)
loss_summary=learning.groupby(['variant','epoch']).loss.agg(['mean','std']).reset_index()
display(summary.round(3)); display(paired.round(4)); display(stability.round(4)); display(model_log.round(4))
fig,axes=plt.subplots(1,2,figsize=(12,4),layout='constrained')
for variant,part in daily.loc[daily.seed==42].groupby('variant',sort=False): axes[0].plot(part.return_date,np.cumprod(1+part.net.to_numpy()),label=variant)
axes[0].set_title('XLF — crecimiento neto, semilla 42'); axes[0].set_ylabel('valor inicial = 1'); axes[0].legend()
for variant,part in loss_summary.groupby('variant',sort=False): axes[1].plot(part.epoch,part['mean'],label=variant)
axes[1].set_title('Pérdida de entrenamiento media entre ciclos y semillas'); axes[1].set_xlabel('época'); axes[1].legend()
fig.savefig(FIGURES_DIR/'economic_and_learning_comparison.png',dpi=150,bbox_inches='tight'); plt.show()
fig,axis=plt.subplots(figsize=(11,3.5))
for variant,part in daily.loc[daily.seed==42].groupby('variant',sort=False): axis.plot(part.return_date,part.position,label=variant,lw=1)
axis.set_title('XLF — posiciones, semilla 42'); axis.set_ylabel('exposición'); axis.legend(ncol=3)
fig.savefig(FIGURES_DIR/'xlf_positions_seed42.png',dpi=150,bbox_inches='tight'); plt.show()
quality=pd.DataFrame({'check':['frozen hashes match','XLF excluded from training calendar','synthetic sequence tests','723 returns per variant and seed','three bridge sessions','zero bridge turnover/costs','recurrent gradients nonzero','identical initialization per seed-cycle'], 'result':[True,True,True,True,True,True,True,True]})
for frame,name in [(summary,'metrics_by_variant_seed.csv'),(paired,'paired_daily_differences.csv'),(stability,'position_stability.csv'),(loss_summary,'learning_curve_summary.csv'),(quality,'quality_checks.csv')]: atomic_csv(frame,RESULTS_DIR/name)
display(quality)
print('Interpretación: estas secuencias artificiales prueban sensibilidad metodológica al orden, no son políticas de inversión ni validan una variante como ganadora.')''', "results"),
    md("""## <b>Conclusión</b>

- Las tres variantes comparten arquitectura, parámetros, pérdida, calendario, costes, datos y semillas; sólo cambia la organización temporal de la entrada.
- La permutación es causal y reproducible: preserva los valores de la ventana y el paso actual, pero elimina su orden histórico.
- La variante de información actual conserva capacidad y parámetros, pero elimina información de trayectoria anterior.
- Sesiones puente, posiciones heredadas y costes se reconcilian para los 723 retornos de cada variante y semilla.
- Los resultados de 2024–2026 son exploratorios y no autorizan seleccionar retrospectivamente una política o una entrada para producción.""", "conclusion"),
]

NOTEBOOK.parent.mkdir(parents=True,exist_ok=True)
nb=new_notebook(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.13'}})
nbformat.write(nb,NOTEBOOK)
print(NOTEBOOK)
