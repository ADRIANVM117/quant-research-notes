"""Generate the executed-free notebook source for QR-DMN-17."""
from pathlib import Path
import nbformat as nbf

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "10_path_dependence_diagnostics.ipynb"


def markdown(source, cell_id):
    return nbf.v4.new_markdown_cell(source, id=cell_id)


def code(source, cell_id):
    return nbf.v4.new_code_cell(source, id=cell_id)


cells = [
markdown("""# Deep Momentum Networks — Laboratorio 10

## <b>Diagnóstico de dependencia de trayectoria</b>

> ¿Las decisiones LSTM presentan relaciones con la trayectoria histórica que no parecen explicarse únicamente por los indicadores actuales?

Este cuaderno reutiliza resultados persistidos de QR-DMN-16. No reentrena redes. La evaluación 2024–2026 ya fue examinada: todo resultado sigue siendo exploratorio.""", "title"),
markdown("""## <b>Block 01 — Contrato de datos y reconstrucción causal</b>

> Cada fila se une por fecha de decisión con variables conocidas al cierre de esa fecha. Se verifican hashes del panel congelado y las identidades económicas de QR-DMN-16 antes del diagnóstico.""", "block-01"),
code(r'''import hashlib, json, platform, sys
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl

LOOKBACK, LAMBDA, WARMUP, TARGET = 63, .94, 20, .12
FEATURES = ['ret_1d', 'mom_21', 'mom_63', 'mom_126', 'ewma_vol_annual']
EXPECTED = {
    'main_adjusted_close.parquet': '468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a',
    'main_simple_returns.parquet': 'a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293',
    'main_log_returns.parquet': '39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e',
}
def repo_root():
    for path in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (path / 'Momentum_systematic_strategies').is_dir(): return path
    raise FileNotFoundError('No se encontró la raíz del repositorio.')
def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''): digest.update(block)
    return digest.hexdigest()
ROOT = repo_root()
PANEL = ROOT / 'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
QR16 = ROOT / 'QR-DMN-16-training-stability-review'
RESULTS = QR16 / 'results'
freeze = json.loads((PANEL / 'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
assert freeze['dataset_version'] == 'dmn_historical_2010_v1' and 'BIL' in freeze['excluded']
for name, expected in EXPECTED.items(): assert sha256(PANEL / name) == expected, name
daily = pd.read_csv(RESULTS / 'daily_all.csv', parse_dates=['decision_date', 'return_date'])
assert len(daily) == 13_014 and not daily.duplicated(['condition','seed','strategy','return_date']).any()
assert np.allclose(daily.net, daily.gross - daily.costs, rtol=0, atol=1e-15)
assert set(daily.seed) == {42,101,202} and set(daily.strategy) == {'TSMOM','Feedforward','LSTM'}
assert daily.return_date.min() == pd.Timestamp('2024-01-02') and daily.return_date.max() == pd.Timestamp('2026-11-17')
prices = pd.DataFrame(pl.read_parquet(PANEL / 'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)).rename(columns={'session_date':'date'})
prices.date = pd.to_datetime(prices.date)
ENVIRONMENT = {'python':sys.version, 'numpy':np.__version__, 'platform':platform.platform()}
print('Panel y resultados QR-DMN-16 verificados.'); ENVIRONMENT''', "setup"),
code(r'''def make_xlf_frame(start):
    frame = prices.loc[prices.date >= start, ['date','XLF']].rename(columns={'XLF':'price'}).copy()
    frame['ret_1d'] = frame.price.pct_change()
    for horizon in (21,63,126): frame[f'mom_{horizon}'] = np.log(frame.price / frame.price.shift(horizon))
    ret, variance = frame.ret_1d.to_numpy(float), np.full(len(frame), np.nan)
    first = np.flatnonzero(np.isfinite(ret))[0]; initial = first + WARMUP - 1
    variance[initial] = np.mean(ret[first:initial + 1] ** 2)
    for index in range(initial + 1, len(frame)): variance[index] = LAMBDA * variance[index-1] + (1-LAMBDA) * ret[index] ** 2
    frame['ewma_vol_annual'] = np.sqrt(variance * 252)
    frame['baseline'] = np.where(frame.mom_126 > 0, np.minimum(1., TARGET / frame.ewma_vol_annual), 0.)
    frame['return_date'], frame['next_return'] = frame.date.shift(-1), frame.ret_1d.shift(-1)
    frame['eligible'] = frame[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK) & frame.next_return.notna()
    # Descriptores causales, no usados por los modelos ya entrenados.
    frame['sign_persistence_21'] = frame.ret_1d.rolling(21).apply(lambda x: abs(np.mean(np.sign(x))), raw=True)
    frame['recent_5d'] = np.log(frame.price / frame.price.shift(5))
    frame['prior_21d'] = np.log(frame.price.shift(5) / frame.price.shift(26))
    frame['recent_reversal'] = (np.sign(frame.recent_5d) * np.sign(frame.prior_21d) < 0).astype(float)
    frame['drawdown_63'] = frame.price / frame.price.rolling(63).max() - 1
    frame['vol_change_21'] = frame.ewma_vol_annual / frame.ewma_vol_annual.shift(21) - 1
    return frame

frames = {'A':make_xlf_frame(pd.Timestamp('2018-01-02')), 'B':make_xlf_frame(pd.Timestamp('2010-01-04'))}
columns = ['date','return_date','baseline','next_return',*FEATURES,'sign_persistence_21','recent_5d','prior_21d','recent_reversal','drawdown_63','vol_change_21']
inputs = pd.concat([frame.loc[frame.eligible, columns].assign(condition_code=key) for key,frame in frames.items()], ignore_index=True).rename(columns={'date':'decision_date'})
analysis = daily.assign(condition_code=daily.condition.astype(str).str[0]).merge(inputs, on=['condition_code','decision_date','return_date'], how='left', validate='many_to_one')
assert analysis[FEATURES].notna().all().all()
tsmom = analysis.loc[analysis.strategy == 'TSMOM', ['condition','seed','return_date','position','baseline']].copy()
tsmom['model_decision'] = np.isclose(tsmom.position, tsmom.baseline, rtol=0, atol=1e-6)
analysis = analysis.merge(tsmom[['condition','seed','return_date','model_decision']], on=['condition','seed','return_date'], how='left', validate='many_to_one')
analysis['effective_correction'] = analysis.position - analysis.baseline
analysis['baseline_state'] = np.where(analysis.baseline > 0, 'long', 'cash')
active = analysis.loc[analysis.model_decision].copy()
assert np.allclose(active.loc[active.strategy == 'TSMOM','effective_correction'], 0, atol=1e-6)
assert active.groupby(['condition','seed','strategy']).size().nunique() == 1
reconciliation = pd.DataFrame({'item':['QR-DMN-16 rows','model decisions per strategy','bridge rows per strategy','five inputs complete'],
    'value':[len(daily), int(active.groupby(['condition','seed','strategy']).size().iloc[0]), int((~analysis.model_decision).sum()/18), bool(analysis[FEATURES].notna().all().all())]})
display(reconciliation)''', "reconstruct"),
markdown("""## <b>Block 02 — Trayectorias y correcciones efectivas</b>

> La corrección efectiva es $w_t-w_t^{baseline}$ después del `clip`. Puede diferir del residual interno no persistido. Las sesiones puente preservan la posición heredada y no se atribuyen a una decisión nueva.""", "block-02"),
code(r'''correction_summary = active.groupby(['condition','seed','strategy','baseline_state']).agg(
    sessions=('return_date','size'), mean_effective_correction=('effective_correction','mean'),
    mean_abs_effective_correction=('effective_correction',lambda x:np.mean(np.abs(x))), mean_position=('position','mean'), turnover=('turnover','sum')).reset_index()
descriptor_summary = active.loc[active.strategy == 'LSTM'].groupby(['condition','seed','baseline_state']).agg(
    sign_persistence_21=('sign_persistence_21','mean'), recent_reversal_rate=('recent_reversal','mean'), drawdown_63=('drawdown_63','mean'),
    vol_change_21=('vol_change_21','mean'), mean_effective_correction=('effective_correction','mean')).reset_index()
display(correction_summary.round(4)); display(descriptor_summary.round(4))''', "corrections"),
markdown("""## <b>Block 03 — Pares con indicadores actuales similares</b>

> Se seleccionan pares reales de A mecánicamente: cada una de las cinco variables actuales debe diferir a lo sumo 0.50 rangos intercuartílicos y luego se prioriza contraste de trayectoria. Son comparaciones observacionales, no contrafactuales exactos.""", "block-03"),
code(r'''base = active.loc[(active.condition_code == 'A') & (active.strategy == 'TSMOM') & (active.seed == 42)].sort_values('decision_date').reset_index(drop=True)
scale = (base[FEATURES].quantile(.75) - base[FEATURES].quantile(.25)).replace(0, np.nan)
standardized = (base[FEATURES] - base[FEATURES].median()) / scale
candidates = []
for left in range(len(base)):
    for right in range(left + 21, len(base)):
        gap = (standardized.iloc[left] - standardized.iloc[right]).abs()
        if gap.max() > .50: continue
        contrast = abs(base.loc[left,'sign_persistence_21']-base.loc[right,'sign_persistence_21'])/.25 + abs(base.loc[left,'drawdown_63']-base.loc[right,'drawdown_63'])/.04 + abs(base.loc[left,'vol_change_21']-base.loc[right,'vol_change_21'])/.10 + float(base.loc[left,'recent_reversal'] != base.loc[right,'recent_reversal'])
        candidates.append((left,right,gap.max(),contrast))
candidates = sorted(candidates, key=lambda x:(-x[3],x[2]))
selected, used = [], set()
for left,right,gap,contrast in candidates:
    if left in used or right in used: continue
    selected.append((left,right,gap,contrast)); used.update([left,right])
    if len(selected) == 4: break
assert len(selected) == 4
pair_rows=[]
for number,(left,right,gap,contrast) in enumerate(selected,1):
    for side,index in [('left',left),('right',right)]:
        source=base.iloc[index]
        pair_rows.append({'pair':number,'side':side,'decision_date':source.decision_date,'return_date':source.return_date,'max_current_gap_iqr':gap,'path_contrast_score':contrast,**{name:source[name] for name in FEATURES},'sign_persistence_21':source.sign_persistence_21,'recent_reversal':source.recent_reversal,'drawdown_63':source.drawdown_63,'vol_change_21':source.vol_change_21})
pairs=pd.DataFrame(pair_rows)
pair_corrections=[]
for pair, dates in pairs.groupby('pair'):
    left_date=dates.loc[dates.side=='left','return_date'].iloc[0]; right_date=dates.loc[dates.side=='right','return_date'].iloc[0]
    for condition in sorted(active.condition.unique()):
        for seed in sorted(active.seed.unique()):
            for strategy in ['Feedforward','LSTM']:
                sample=active.loc[(active.condition==condition)&(active.seed==seed)&(active.strategy==strategy)].set_index('return_date')
                pair_corrections.append({'pair':pair,'condition':condition,'seed':seed,'strategy':strategy,'left_correction':sample.loc[left_date,'effective_correction'],'right_correction':sample.loc[right_date,'effective_correction']})
pair_corrections=pd.DataFrame(pair_corrections); pair_corrections['right_minus_left']=pair_corrections.right_correction-pair_corrections.left_correction
consistency=pair_corrections.loc[pair_corrections.strategy=='LSTM'].groupby(['pair','condition']).agg(mean_difference=('right_minus_left','mean'),std_difference=('right_minus_left','std'),signs_agree=('right_minus_left',lambda x:np.sign(x).nunique()==1)).reset_index()
display(pairs.round(4)); display(pair_corrections.round(4)); display(consistency.round(4))''', "pairs"),
code(r'''fig, axes = plt.subplots(2,2,figsize=(11,6),layout='constrained')
frame = frames['A'].set_index('date')
for axis,pair in zip(axes.ravel(),sorted(pairs.pair.unique())):
    for date,label in zip(pairs.loc[pairs.pair==pair,'decision_date'],['izquierda','derecha']):
        window=frame.loc[(frame.index>=date-pd.offsets.BDay(62))&(frame.index<=date),'price']
        axis.plot(np.arange(len(window))-len(window)+1,window/window.iloc[0],label=label)
    axis.axvline(0,color='black',lw=.7); axis.set_title(f'Par {pair}: trayectoria previa'); axis.set_xlabel('sesiones antes de decidir'); axis.set_ylabel('$P_t/P_{t-63}$'); axis.legend()
plt.show()''', "pair-figure"),
markdown("""## <b>Block 04 — Separación ex post y lectura</b>

> El signo de $r_{t+1}$ se observa después de decidir. Esta partición descriptiva no participó en la selección de pares ni en ninguna posición.""", "block-04"),
code(r'''ex_post=active.loc[active.strategy.isin(['Feedforward','LSTM'])].copy()
ex_post['next_return_sign']=np.where(ex_post.next_return>=0,'positivo','negativo')
ex_post_summary=ex_post.groupby(['condition','seed','strategy','next_return_sign']).agg(sessions=('return_date','size'),mean_effective_correction=('effective_correction','mean'),mean_net_return=('net','mean')).reset_index()
OUT=ROOT/'QR-DMN-17-path-dependence-review'/'results'; OUT.mkdir(parents=True,exist_ok=True)
for frame,name in [(active,'reconstructed_decision_panel.csv'),(reconciliation,'input_reconciliation.csv'),(correction_summary,'correction_summary.csv'),(descriptor_summary,'trajectory_descriptor_summary.csv'),(pairs,'selected_observational_pairs.csv'),(pair_corrections,'pair_correction_differences.csv'),(consistency,'pair_seed_consistency.csv'),(ex_post_summary,'ex_post_return_partition.csv')]: frame.to_csv(OUT/name,index=False)
display(ex_post_summary.round(5))
print('Diferencias LSTM entre trayectorias similares describen sensibilidad de esta arquitectura. No prueban memoria útil exclusiva: también intervienen capacidad, optimización e interacción con el clip.')
print('Los retornos posteriores se mantienen separados de la información disponible al decidir.')''', "ex-post"),
markdown("""## <b>Conclusión</b>

- Las cinco entradas y los descriptores se reconstruyen con información disponible en cada fecha de decisión.
- Las correcciones son efectivas tras el límite long/cash; no se infiere un residual interno que no fue guardado.
- Los pares usan una regla fija y son observacionales, no contrafactuales.
- La consistencia entre semillas describe estabilidad bajo este entorno; no demuestra valor económico ni memoria exclusiva.
- Los retornos posteriores se analizan únicamente ex post.""", "conclusion"),
]

notebook = nbf.v4.new_notebook(cells=cells, metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.13'}})
nbf.write(notebook, OUT)
print(OUT)
