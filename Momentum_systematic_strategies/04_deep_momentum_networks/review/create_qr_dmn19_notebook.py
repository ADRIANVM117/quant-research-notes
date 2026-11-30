"""Create Lab 12: trend-direction alignment diagnostic from the frozen panel."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "12_trend_direction_alignment.ipynb"


def md(source, cell_id):
    cell = new_markdown_cell(source); cell["id"] = cell_id; return cell


def py(source, cell_id):
    cell = new_code_cell(source); cell["id"] = cell_id; return cell


cells = [
    md("""# Deep Momentum Networks — Laboratorio 12

# Alineación de dirección de tendencia

> Pregunta: ¿la asociación entre eficiencia de trayectoria a 63 sesiones y continuación posterior depende de que los momentum de 63 y 126 sesiones coincidan o se contradigan? Es un análisis exploratorio posterior al Laboratorio 11; no entrena una red ni construye una estrategia.""", "title"),
    md("""## <b>Block 01 — Datos, estados e hipótesis</b>

> Se consume exclusivamente el panel congelado `dmn_historical_2010_v1`: diez ETFs principales y sin BIL. `concordante` requiere que los signos de $m_{63}$ y $m_{126}$ sean ambos no nulos e iguales; `discordante` requiere ambos no nulos y opuestos. Cualquier cero se conserva como `cero` y se reporta, pero no entra en la comparación binaria.

Hipótesis nula exploratoria: la relación condicional de eficiencia 63d con continuación posterior no cambia entre los estados. Una interacción distinta de cero o diferencias de signo consistentes entre activos debilitarían esa nula; no demostrarían causalidad ni una regla de inversión.""", "block-01"),
    py(r'''import hashlib, json, platform, sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl

SYMBOLS = ['SPY','QQQ','IWM','IWD','IWF','XLE','XLF','GLD','TLT','SHY']
LAB11_FEATURES = ['efficiency_21','efficiency_63','sign_persistence_21','sign_persistence_63','downside_variation_share_21']
CONTROLS = ['momentum_126','ewma_vol_annual']
HORIZON, LAMBDA, WARMUP, BLOCK, REPS, SEED = 21, .94, 20, 21, 200, 42

def repository_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir(): return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')

def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''): digest.update(block)
    return digest.hexdigest()

ROOT = repository_root()
PANEL = ROOT / 'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
RUN_DIR = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn19_run'
RESULTS_DIR, FIGURES_DIR = RUN_DIR / 'results', RUN_DIR / 'figures'
RESULTS_DIR.mkdir(parents=True, exist_ok=True); FIGURES_DIR.mkdir(parents=True, exist_ok=True)
freeze = json.loads((PANEL / 'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
EXPECTED = {
    'main_adjusted_close.parquet': '468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a',
    'main_simple_returns.parquet': 'a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293',
    'main_log_returns.parquet': '39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e',
}
assert freeze['dataset_version'] == 'dmn_historical_2010_v1' and 'BIL' in freeze['excluded']
assert {name: sha256(PANEL / name) for name in EXPECTED} == EXPECTED
prices = pd.DataFrame(pl.read_parquet(PANEL / 'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)).rename(columns={'session_date':'date'})
prices.date = pd.to_datetime(prices.date)
assert set(SYMBOLS).issubset(prices.columns) and 'BIL' not in prices.columns
assert prices[SYMBOLS].notna().all().all() and prices.date.is_monotonic_increasing and not prices.date.duplicated().any()
ENVIRONMENT = {'python':sys.version, 'numpy':np.__version__, 'pandas':pd.__version__, 'platform':platform.platform()}
print(f'Panel verificado: {len(prices):,} sesiones comunes y {len(SYMBOLS)} ETFs.')''', "setup"),
    md(r"""## <b>Block 02 — Variables causales y continuación por dirección</b>

> Eficiencia 63d, $m_{63}$, $m_{126}$ y volatilidad EWMA se conocen al cierre de $t$. Se comparan dos resultados posteriores de 21 sesiones: $\mathrm{sign}(m_{126,t})\sum_{j=1}^{21}r_{t+j}$ y $\mathrm{sign}(m_{63,t})\sum_{j=1}^{21}r_{t+j}$. Ninguno se utiliza para definir el estado ni como entrada.""", "block-02"),
    py(r'''def ordered_sign_persistence(values):
    signs = np.sign(np.asarray(values, dtype=float))
    valid = (signs[:-1] != 0) & (signs[1:] != 0)
    return np.mean(signs[:-1][valid] == signs[1:][valid]) if valid.any() else np.nan

def path_efficiency(values):
    values = np.asarray(values, dtype=float); denominator = np.abs(values).sum()
    return abs(values.sum()) / denominator if denominator > 0 else np.nan

def downside_variation_share(values):
    values = np.asarray(values, dtype=float); total = np.square(values).sum()
    return np.square(values[values < 0]).sum() / total if total > 0 else np.nan

def ewma_volatility(returns):
    returns = np.asarray(returns, dtype=float); variance = np.full(len(returns), np.nan)
    first = np.flatnonzero(np.isfinite(returns))[0]; initial = first + WARMUP - 1
    variance[initial] = np.mean(np.square(returns[first:initial + 1]))
    for index in range(initial + 1, len(returns)): variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    return np.sqrt(variance * 252)

def forward_sum(values):
    values = np.asarray(values, dtype=float); output = np.full(len(values), np.nan)
    for index in range(len(values) - HORIZON): output[index] = values[index + 1:index + 1 + HORIZON].sum()
    return output

def period_of(date):
    if date.year <= 2017: return '2010–2017'
    if date.year <= 2023: return '2018–2023'
    return '2024–2026 (exploratorio)'

def build_frame(symbol):
    frame = prices[['date', symbol]].rename(columns={symbol:'price'}).copy()
    frame['log_return'] = np.log(frame.price / frame.price.shift())
    frame['momentum_63'] = np.log(frame.price / frame.price.shift(63))
    frame['momentum_126'] = np.log(frame.price / frame.price.shift(126))
    frame['ewma_vol_annual'] = ewma_volatility(frame.log_return)
    for window in (21, 63):
        frame[f'efficiency_{window}'] = frame.log_return.rolling(window).apply(path_efficiency, raw=True)
        frame[f'sign_persistence_{window}'] = frame.log_return.rolling(window).apply(ordered_sign_persistence, raw=True)
    frame['downside_variation_share_21'] = frame.log_return.rolling(21).apply(downside_variation_share, raw=True)
    signs = np.sign(frame.momentum_63) * np.sign(frame.momentum_126)
    frame['trend_state'] = np.select([signs > 0, signs < 0], ['concordante','discordante'], default='cero')
    future = forward_sum(frame.log_return)
    frame['continuation_126_21'] = np.sign(frame.momentum_126) * future
    frame['continuation_63_21'] = np.sign(frame.momentum_63) * future
    frame['return_date_21'] = frame.date.shift(-HORIZON)
    frame['asset'], frame['period'] = symbol, frame.date.map(period_of)
    return frame

panel = pd.concat([build_frame(symbol) for symbol in SYMBOLS], ignore_index=True)
required = LAB11_FEATURES + CONTROLS + ['momentum_63','continuation_126_21','continuation_63_21','return_date_21']
analysis = panel.dropna(subset=required).copy()
assert (analysis.return_date_21 > analysis.date).all()
assert analysis.groupby('asset').date.apply(lambda x: x.is_monotonic_increasing).all()

# Prueba causal: cambiar precios estrictamente posteriores al corte no modifica entradas hasta el corte.
cut = len(prices) // 2
reference = build_frame('XLE').loc[:cut, ['momentum_63','momentum_126','efficiency_63','ewma_vol_annual','trend_state']]
mutated = prices.copy(); mutated.loc[cut + 1:, 'XLE'] *= 1.11
saved = prices; prices = mutated
comparison = build_frame('XLE').loc[:cut, ['momentum_63','momentum_126','efficiency_63','ewma_vol_annual','trend_state']]
prices = saved
assert (reference.trend_state == comparison.trend_state).all()
assert np.allclose(reference.drop(columns='trend_state').to_numpy(float), comparison.drop(columns='trend_state').to_numpy(float), equal_nan=True)

states = analysis.groupby(['asset','trend_state']).agg(observations=('date','size'), first=('date','min'), last=('date','max')).reset_index()
display(states)
print('Los estados cero se documentan y quedan fuera de la comparación concordante/discordante.')''', "features"),
    md("""## <b>Block 03 — Asociación por estado e interacción</b>

> Para cada activo y estado se estima eficiencia 63d condicionada por momentum 126d y volatilidad EWMA. La interacción usa la muestra no-cero completa, con un indicador de concordancia. Los intervalos al 90% provienen de bootstrap circular por bloques de 21 sesiones dentro de cada activo y estado; son diagnósticos de dependencia temporal, no evidencia confirmatoria transversal.""", "block-03"),
    py(r'''def standardize(values):
    values = np.asarray(values, dtype=float)
    return (values - values.mean(axis=0)) / values.std(axis=0, ddof=0)

def block_indices(length, rng):
    starts = rng.integers(0, length, size=int(np.ceil(length / BLOCK)))
    return np.concatenate([(start + np.arange(BLOCK)) % length for start in starts])[:length]

def fit_bootstrap(frame, outcome, columns, target='efficiency_63', rng=None):
    data = frame[columns + [outcome]].dropna().copy()
    x = standardize(data[columns].to_numpy(float)); y = standardize(data[[outcome]].to_numpy(float)).ravel()
    x = np.column_stack([np.ones(len(x)), x]); position = 1 + columns.index(target)
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    draws = np.empty(REPS)
    for rep in range(REPS):
        index = block_indices(len(y), rng)
        draws[rep] = np.linalg.lstsq(x[index], y[index], rcond=None)[0][position]
    low, high = np.quantile(draws, [.05, .95])
    return {'beta_standardized':beta[position], 'ci90_lower':low, 'ci90_upper':high, 'ci90_excludes_zero':bool(low > 0 or high < 0), 'observations':len(y)}

rng = np.random.default_rng(SEED)
state_records, interaction_records = [], []
for asset, asset_frame in analysis.groupby('asset', sort=True):
    nonzero = asset_frame.loc[asset_frame.trend_state != 'cero'].copy()
    nonzero['concordance'] = (nonzero.trend_state == 'concordante').astype(float)
    nonzero['efficiency_x_concordance'] = standardize(nonzero[['efficiency_63']]).ravel() * nonzero.concordance.to_numpy()
    for outcome in ['continuation_126_21','continuation_63_21']:
        for state in ['concordante','discordante']:
            sample = asset_frame.loc[asset_frame.trend_state == state].sort_values('date')
            state_records.append({'asset':asset, 'state':state, 'outcome':outcome, **fit_bootstrap(sample, outcome, ['efficiency_63','momentum_126','ewma_vol_annual'], rng=rng)})
        interaction_records.append({'asset':asset, 'outcome':outcome, **fit_bootstrap(nonzero.sort_values('date'), outcome, ['efficiency_63','concordance','momentum_126','ewma_vol_annual','efficiency_x_concordance'], target='efficiency_x_concordance', rng=rng)})
state_associations = pd.DataFrame(state_records)
interactions = pd.DataFrame(interaction_records)
state_summary = state_associations.groupby(['state','outcome']).agg(median_beta=('beta_standardized','median'), min_beta=('beta_standardized','min'), max_beta=('beta_standardized','max'), assets_ci90_excluding_zero=('ci90_excludes_zero','sum'), assets=('asset','size')).reset_index()
display(state_summary.round(3)); display(interactions.round(3))

heat = state_associations.pivot(index='asset', columns=['outcome','state'], values='beta_standardized').reindex(SYMBOLS)
fig, axis = plt.subplots(figsize=(11, 5))
image = axis.imshow(heat, cmap='coolwarm', vmin=-.45, vmax=.45, aspect='auto')
axis.set_yticks(range(len(SYMBOLS)), SYMBOLS)
axis.set_xticks(range(4), ['126d / concordante','126d / discordante','63d / concordante','63d / discordante'], rotation=20, ha='right')
for row in range(heat.shape[0]):
    for col in range(heat.shape[1]): axis.text(col, row, f'{heat.iloc[row,col]:.2f}', ha='center', va='center', fontsize=8)
axis.set_title('Eficiencia 63d: beta condicional por activo, estado y dirección de continuación')
fig.colorbar(image, ax=axis, label='beta estandarizada')
fig.savefig(FIGURES_DIR / 'efficiency63_by_alignment_state.png', dpi=150, bbox_inches='tight')
plt.show()''', "state-models"),
    md("""## <b>Block 04 — Periodos y sensibilidad a dirección reciente</b>

> La sensibilidad conserva la especificación de características del Laboratorio 11 y compara el coeficiente de eficiencia 63d antes y después de añadir $m_{63}$. Es una lectura descriptiva posterior al hallazgo original, no una réplica confirmatoria ni una selección de variable.""", "block-04"),
    py(r'''period_records, sensitivity_records = [], []
for (asset, period), subset in analysis.groupby(['asset','period'], sort=True):
    for outcome in ['continuation_126_21','continuation_63_21']:
        for state in ['concordante','discordante']:
            sample = subset.loc[subset.trend_state == state]
            if len(sample) >= 126:
                result = fit_bootstrap(sample.sort_values('date'), outcome, ['efficiency_63','momentum_126','ewma_vol_annual'], rng=np.random.default_rng(SEED))
                period_records.append({'asset':asset, 'period':period, 'state':state, 'outcome':outcome, **result})
        base = fit_bootstrap(subset.sort_values('date'), outcome, LAB11_FEATURES + CONTROLS, rng=np.random.default_rng(SEED))
        extended = fit_bootstrap(subset.sort_values('date'), outcome, LAB11_FEATURES + CONTROLS + ['momentum_63'], rng=np.random.default_rng(SEED))
        sensitivity_records.extend([{'asset':asset,'period':period,'outcome':outcome,'model':'Lab11 feature set','efficiency63_beta':base['beta_standardized'],'observations':base['observations']}, {'asset':asset,'period':period,'outcome':outcome,'model':'Lab11 set + momentum 63d','efficiency63_beta':extended['beta_standardized'],'observations':extended['observations']}])
period_associations = pd.DataFrame(period_records)
sensitivity = pd.DataFrame(sensitivity_records)
period_summary = period_associations.groupby(['period','state','outcome']).agg(median_beta=('beta_standardized','median'), min_beta=('beta_standardized','min'), max_beta=('beta_standardized','max'), assets=('asset','size')).reset_index()
sensitivity_wide = sensitivity.pivot(index=['asset','period','outcome'], columns='model', values='efficiency63_beta').reset_index()
sensitivity_wide['change_after_momentum63'] = sensitivity_wide['Lab11 set + momentum 63d'] - sensitivity_wide['Lab11 feature set']
display(period_summary.round(3)); display(sensitivity_wide.round(3))

period_heat = period_summary.loc[period_summary.outcome == 'continuation_126_21'].pivot(index='period', columns='state', values='median_beta').reindex(columns=['concordante','discordante'])
fig, axis = plt.subplots(figsize=(7, 3.5))
image = axis.imshow(period_heat, cmap='coolwarm', vmin=-.35, vmax=.35, aspect='auto')
axis.set_xticks(range(2), ['concordante','discordante']); axis.set_yticks(range(len(period_heat)), period_heat.index)
for row in range(period_heat.shape[0]):
    for col in range(period_heat.shape[1]): axis.text(col, row, f'{period_heat.iloc[row,col]:.2f}', ha='center', va='center')
axis.set_title('Mediana por activo: eficiencia 63d y continuación 126d')
fig.colorbar(image, ax=axis, label='beta estandarizada')
fig.savefig(FIGURES_DIR / 'efficiency63_alignment_by_period.png', dpi=150, bbox_inches='tight')
plt.show()

def atomic_csv(frame, path):
    temporary = path.with_name(path.name + '.tmp'); frame.to_csv(temporary, index=False); temporary.replace(path)

quality = pd.DataFrame({'check':['BIL excluded','ten symbols present','frozen hashes match','common prices complete','future outcomes after decision','causal perturbation unchanged','zero-sign state reported'], 'result':[True, set(SYMBOLS).issubset(prices.columns), True, bool(prices[SYMBOLS].notna().all().all()), bool((analysis.return_date_21 > analysis.date).all()), True, 'cero' in states.trend_state.unique()]})
for frame, name in [(states,'state_coverage.csv'), (state_associations,'efficiency63_associations_by_asset_state.csv'), (state_summary,'efficiency63_state_summary.csv'), (interactions,'efficiency63_concordance_interactions.csv'), (period_associations,'efficiency63_by_asset_period_state.csv'), (period_summary,'efficiency63_period_summary.csv'), (sensitivity,'efficiency63_direction_sensitivity.csv'), (sensitivity_wide,'efficiency63_direction_sensitivity_wide.csv'), (quality,'quality_checks.csv')]: atomic_csv(frame, RESULTS_DIR / name)
display(quality)
print('Los resultados son asociaciones exploratorias: no identifican una causa ni justifican añadir una característica a la DMN.')''', "periods-sensitivity"),
    md("""## <b>Conclusión</b>

- La separación concordante/discordante usa únicamente información disponible al cierre de la decisión; los casos cero se documentan aparte.
- Se distinguen explícitamente continuación alineada con $m_{126}$ y con $m_{63}$.
- La interacción y las asociaciones por estado se reportan por activo y periodo con incertidumbre temporal de bloques.
- La sensibilidad que añade dirección reciente sirve para interpretar el hallazgo previo, no para sustituirlo retrospectivamente.
- Las ventanas se solapan, los ETFs son dependientes y 2024–2026 ya fue estudiado: ninguna diferencia se presenta como evidencia confirmatoria o señal operable.""", "conclusion"),
]

NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nb = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3.13"}})
nbformat.write(nb, NOTEBOOK)
print(NOTEBOOK)
