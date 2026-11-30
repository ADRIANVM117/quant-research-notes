"""Create Lab 11: causal economic-feature diagnostics from the frozen panel."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "11_economic_feature_hypotheses.ipynb"


def markdown(source, cell_id):
    cell = new_markdown_cell(source)
    cell["id"] = cell_id
    return cell


def code(source, cell_id):
    cell = new_code_cell(source)
    cell["id"] = cell_id
    return cell


cells = [
    markdown("""# Deep Momentum Networks — Laboratorio 11

# Hipótesis económicas e información de características

> Pregunta: ¿la persistencia de tendencia, la eficiencia de trayectoria y la asimetría reciente de pérdidas aportan información económica incremental frente a momentum y volatilidad? Este diagnóstico es exploratorio: no entrena redes ni construye una estrategia.

Las asociaciones de 2024–2026 ya fueron examinadas en laboratorios anteriores; aquí no constituyen evidencia confirmatoria independiente.""", "title"),
    markdown("""## <b>Block 01 — Datos congelados e hipótesis</b>

> Se utiliza exclusivamente `dmn_historical_2010_v1`, con SPY, QQQ, IWM, IWD, IWF, XLE, XLF, GLD, TLT y SHY. BIL permanece excluido. Cada característica usa precios conocidos al cierre de $t$; los resultados posteriores se reservan para la evaluación descriptiva.

**H1 — Persistencia y whipsaw.** Bajo la hipótesis nula, eficiencia de trayectoria y persistencia ordenada de signos no se asocian condicionalmente con continuación ni con el proxy de whipsaw posterior, una vez controlados momentum de 126 sesiones y volatilidad EWMA. Evidencia sistemática, con intervalos por bloques alejados de cero, debilitaría esa nula.

**H2 — Asimetría reciente del riesgo.** Bajo la hipótesis nula, la proporción de variación cuadrática reciente explicada por retornos negativos no se asocia condicionalmente con retorno ni con variación negativa posterior. La evidencia se interpreta por activo y periodo; no como diez observaciones independientes.""", "block-01"),
    code(r'''import hashlib, json, platform, sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl

SYMBOLS = ['SPY','QQQ','IWM','IWD','IWF','XLE','XLF','GLD','TLT','SHY']
FEATURES = ['efficiency_21','efficiency_63','sign_persistence_21','sign_persistence_63','downside_variation_share_21']
CONTROLS = ['momentum_126','ewma_vol_annual']
OUTCOMES = ['aligned_forward_log_return_21','future_whipsaw_21','future_downside_variation_share_21']
LAMBDA, WARMUP, HORIZON, BLOCK, REPS, SEED = .94, 20, 21, 21, 200, 42

def repository_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir():
            return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')

def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

ROOT = repository_root()
PANEL = ROOT / 'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
RUN_DIR = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn18_run'
RESULTS_DIR, FIGURES_DIR = RUN_DIR / 'results', RUN_DIR / 'figures'
RESULTS_DIR.mkdir(parents=True, exist_ok=True); FIGURES_DIR.mkdir(parents=True, exist_ok=True)
freeze = json.loads((PANEL / 'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
EXPECTED = {
    'main_adjusted_close.parquet': '468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a',
    'main_simple_returns.parquet': 'a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293',
    'main_log_returns.parquet': '39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e',
}
assert freeze['dataset_version'] == 'dmn_historical_2010_v1'
assert 'BIL' in freeze['excluded']
assert {name: sha256(PANEL / name) for name in EXPECTED} == EXPECTED
prices = pd.DataFrame(pl.read_parquet(PANEL / 'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)).rename(columns={'session_date':'date'})
prices.date = pd.to_datetime(prices.date)
assert set(SYMBOLS).issubset(prices.columns) and 'BIL' not in prices.columns
assert prices[SYMBOLS].notna().all().all() and prices.date.is_monotonic_increasing and not prices.date.duplicated().any()
ENVIRONMENT = {'python':sys.version, 'numpy':np.__version__, 'pandas':pd.__version__, 'platform':platform.platform()}
print(f'{len(prices):,} sesiones comunes; {prices.date.min().date()} a {prices.date.max().date()}.')
pd.DataFrame({'file':list(EXPECTED), 'sha256':[sha256(PANEL / name) for name in EXPECTED], 'bytes':[(PANEL / name).stat().st_size for name in EXPECTED]})''', "setup"),
    markdown(r"""## <b>Block 02 — Características causales y resultados posteriores</b>

> La eficiencia de trayectoria es $|\sum r| / \sum |r|$. La persistencia es la fracción de pares de signos consecutivos no nulos que conservan signo; los ceros se excluyen del denominador. La asimetría de pérdidas es $\sum_{r<0}r^2 / \sum r^2$. El horizonte posterior está fijado en 21 sesiones y no entra en ninguna característica de decisión.""", "block-02"),
    code(r'''def ordered_sign_persistence(values):
    signs = np.sign(np.asarray(values, dtype=float))
    valid = (signs[:-1] != 0) & (signs[1:] != 0)
    return np.mean(signs[:-1][valid] == signs[1:][valid]) if valid.any() else np.nan

def path_efficiency(values):
    values = np.asarray(values, dtype=float)
    denominator = np.abs(values).sum()
    return abs(values.sum()) / denominator if denominator > 0 else np.nan

def downside_variation_share(values):
    values = np.asarray(values, dtype=float)
    total = np.square(values).sum()
    return np.square(values[values < 0]).sum() / total if total > 0 else np.nan

def ewma_annual_volatility(returns):
    returns = np.asarray(returns, dtype=float)
    variance = np.full(len(returns), np.nan)
    first = np.flatnonzero(np.isfinite(returns))[0]
    initial = first + WARMUP - 1
    variance[initial] = np.mean(np.square(returns[first:initial + 1]))
    for index in range(initial + 1, len(returns)):
        variance[index] = LAMBDA * variance[index - 1] + (1 - LAMBDA) * returns[index] ** 2
    return np.sqrt(variance * 252)

def forward_apply(values, horizon, statistic):
    values = np.asarray(values, dtype=float)
    result = np.full(len(values), np.nan)
    for index in range(len(values) - horizon):
        result[index] = statistic(values[index + 1:index + 1 + horizon])
    return result

def period_of(date):
    if date.year <= 2017: return '2010–2017'
    if date.year <= 2023: return '2018–2023'
    return '2024–2026 (exploratorio)'

def build_asset_frame(symbol):
    frame = prices[['date', symbol]].rename(columns={symbol:'price'}).copy()
    frame['log_return'] = np.log(frame.price / frame.price.shift(1))
    frame['momentum_126'] = np.log(frame.price / frame.price.shift(126))
    frame['ewma_vol_annual'] = ewma_annual_volatility(frame.log_return)
    for window in (21, 63):
        frame[f'efficiency_{window}'] = frame.log_return.rolling(window).apply(path_efficiency, raw=True)
        frame[f'sign_persistence_{window}'] = frame.log_return.rolling(window).apply(ordered_sign_persistence, raw=True)
    frame['downside_variation_share_21'] = frame.log_return.rolling(21).apply(downside_variation_share, raw=True)
    frame['aligned_forward_log_return_21'] = np.sign(frame.momentum_126) * forward_apply(frame.log_return, HORIZON, np.sum)
    frame['future_whipsaw_21'] = forward_apply(frame.log_return, HORIZON, lambda x: 1 - ordered_sign_persistence(x))
    frame['future_downside_variation_share_21'] = forward_apply(frame.log_return, HORIZON, downside_variation_share)
    frame['return_date_21'] = frame.date.shift(-HORIZON)
    frame['asset'], frame['period'] = symbol, frame.date.map(period_of)
    return frame

panel = pd.concat([build_asset_frame(symbol) for symbol in SYMBOLS], ignore_index=True)
required = FEATURES + CONTROLS + OUTCOMES + ['return_date_21']
analysis = panel.dropna(subset=required).copy()
assert (analysis.return_date_21 > analysis.date).all()
assert analysis.groupby('asset').date.apply(lambda dates: dates.is_monotonic_increasing).all()

# Prueba causal acotada: alterar sólo precios posteriores a un corte no cambia entradas hasta el corte.
cut = len(prices) // 2
original = build_asset_frame('XLE').loc[:cut, FEATURES + CONTROLS]
altered_prices = prices.copy(); altered_prices.loc[cut + 1:, 'XLE'] *= 1.17
saved_prices = prices; prices = altered_prices
altered = build_asset_frame('XLE').loc[:cut, FEATURES + CONTROLS]
prices = saved_prices
assert np.allclose(original.to_numpy(float), altered.to_numpy(float), equal_nan=True)

coverage = analysis.groupby('asset').agg(first_date=('date','min'), last_decision=('date','max'), last_return=('return_date_21','max'), observations=('date','size'))
display(coverage)
print('Prueba causal: las características hasta el corte no cambiaron al alterar precios posteriores.')''', "features"),
    markdown("""## <b>Block 03 — Asociaciones condicionales e incertidumbre temporal</b>

> Para cada activo y resultado posterior, se estima una asociación lineal estandarizada de las cinco características, condicionada por momentum de 126 sesiones y volatilidad EWMA. Los intervalos usan 200 bootstrap de bloques circulares de 21 sesiones. No son pruebas de independencia entre ETFs ni convierten ventanas solapadas en observaciones independientes.""", "block-03"),
    code(r'''def standardized_design(frame, outcome):
    data = frame[FEATURES + CONTROLS + [outcome]].dropna().copy()
    columns = FEATURES + CONTROLS
    x = data[columns].to_numpy(float)
    y = data[outcome].to_numpy(float)
    x = (x - x.mean(axis=0)) / x.std(axis=0, ddof=0)
    y = (y - y.mean()) / y.std(ddof=0)
    return np.column_stack([np.ones(len(x)), x]), y

def block_indices(length, rng):
    starts = rng.integers(0, length, size=int(np.ceil(length / BLOCK)))
    return np.concatenate([(start + np.arange(BLOCK)) % length for start in starts])[:length]

def conditional_association(frame, outcome, rng):
    x, y = standardized_design(frame, outcome)
    coefficient = np.linalg.lstsq(x, y, rcond=None)[0]
    draws = np.empty((REPS, x.shape[1]))
    for replication in range(REPS):
        index = block_indices(len(y), rng)
        draws[replication] = np.linalg.lstsq(x[index], y[index], rcond=None)[0]
    records = []
    for position, feature in enumerate(FEATURES, start=1):
        lower, upper = np.quantile(draws[:, position], [.05, .95])
        records.append({'feature':feature, 'beta_standardized':coefficient[position], 'ci90_lower':lower, 'ci90_upper':upper, 'ci90_excludes_zero':bool(lower > 0 or upper < 0), 'observations':len(y)})
    return records

rng = np.random.default_rng(SEED)
records = []
for asset, subset in analysis.groupby('asset', sort=True):
    for outcome in OUTCOMES:
        for record in conditional_association(subset.sort_values('date'), outcome, rng):
            records.append({'asset':asset, 'outcome':outcome, **record})
associations = pd.DataFrame(records)
asset_summary = associations.groupby(['outcome','feature']).agg(
    median_beta=('beta_standardized','median'), min_beta=('beta_standardized','min'), max_beta=('beta_standardized','max'),
    assets_ci90_excluding_zero=('ci90_excludes_zero','sum'), assets=('asset','size')
).reset_index()

period_records = []
for (asset, period), subset in analysis.groupby(['asset','period'], sort=True):
    if len(subset) < 126: continue
    for outcome in OUTCOMES:
        x, y = standardized_design(subset, outcome)
        beta = np.linalg.lstsq(x, y, rcond=None)[0]
        for position, feature in enumerate(FEATURES, start=1):
            period_records.append({'asset':asset, 'period':period, 'outcome':outcome, 'feature':feature, 'beta_standardized':beta[position], 'observations':len(y)})
period_associations = pd.DataFrame(period_records)
period_summary = period_associations.groupby(['period','outcome','feature']).agg(median_beta=('beta_standardized','median'), min_beta=('beta_standardized','min'), max_beta=('beta_standardized','max'), assets=('asset','size')).reset_index()

display(asset_summary.round(3))
display(period_summary.round(3))

heat = asset_summary.pivot(index='feature', columns='outcome', values='median_beta').loc[FEATURES, OUTCOMES]
fig, axis = plt.subplots(figsize=(9, 4.5))
image = axis.imshow(heat, cmap='coolwarm', vmin=-.35, vmax=.35, aspect='auto')
axis.set_xticks(range(len(OUTCOMES)), ['continuación\nalineada','whipsaw\nposterior','riesgo negativo\nposterior'])
axis.set_yticks(range(len(FEATURES)), ['eficiencia 21','eficiencia 63','persistencia 21','persistencia 63','variación negativa 21'])
for row in range(heat.shape[0]):
    for column in range(heat.shape[1]): axis.text(column, row, f'{heat.iloc[row,column]:.2f}', ha='center', va='center')
axis.set_title('Mediana entre activos de asociación condicional estandarizada')
fig.colorbar(image, ax=axis, label='beta condicional')
fig.savefig(FIGURES_DIR / 'conditional_association_heatmap.png', dpi=150, bbox_inches='tight')
plt.show()''', "associations"),
    markdown("""## <b>Block 04 — Lectura por periodo y límites económicos</b>

> El siguiente gráfico muestra descriptores causales de XLE como ejemplo temporal, sin seleccionar el activo para construir una regla. La descomposición por periodos es descriptiva: las ventanas se solapan y los ETFs comparten riesgos económicos.""", "block-04"),
    code(r'''xle = panel.loc[panel.asset == 'XLE'].set_index('date').loc['2023-01-01':'2026-11-17']
fig, axes = plt.subplots(3, 1, figsize=(11, 7), sharex=True, layout='constrained')
axes[0].plot(xle.index, xle.efficiency_63, label='eficiencia 63d')
axes[0].plot(xle.index, xle.sign_persistence_63, label='persistencia ordenada 63d', alpha=.8)
axes[0].set_ylabel('proporción'); axes[0].legend(ncol=2)
axes[1].plot(xle.index, xle.downside_variation_share_21, color='tab:red', label='variación negativa 21d')
axes[1].axhline(.5, color='black', lw=.7); axes[1].set_ylabel('proporción'); axes[1].legend()
axes[2].plot(xle.index, xle.aligned_forward_log_return_21, color='tab:green', label='continuación alineada posterior 21d')
axes[2].axhline(0, color='black', lw=.7); axes[2].set_ylabel('log retorno'); axes[2].legend()
axes[0].set_title('XLE: entradas causales y resultado posterior mostrado sólo ex post')
fig.savefig(FIGURES_DIR / 'xle_causal_features_and_ex_post_outcome.png', dpi=150, bbox_inches='tight')
plt.show()

def atomic_csv(frame, path):
    temporary = path.with_name(path.name + '.tmp')
    frame.to_csv(temporary, index=False)
    temporary.replace(path)

quality = pd.DataFrame({
    'check':['BIL excluded','ten symbols present','frozen hashes match','no missing common prices','future horizon after decision','causal perturbation unchanged'],
    'result':[True, set(SYMBOLS).issubset(prices.columns), True, bool(prices[SYMBOLS].notna().all().all()), bool((analysis.return_date_21 > analysis.date).all()), True]
})
for frame, name in [(coverage.reset_index(),'coverage.csv'), (asset_summary,'conditional_association_summary.csv'), (associations,'conditional_associations_by_asset.csv'), (period_summary,'conditional_associations_by_period_summary.csv'), (period_associations,'conditional_associations_by_asset_period.csv'), (quality,'quality_checks.csv')]:
    atomic_csv(frame, RESULTS_DIR / name)
display(quality)
print('Interpretación: los intervalos y medias por activo describen dependencia temporal; no confirman una hipótesis ni justifican una estrategia.')''', "periods"),
    markdown("""## <b>Conclusión</b>

- Las cinco características se construyen antes del horizonte posterior de 21 sesiones; los resultados futuros no entran como entradas.
- H1 se evalúa mediante eficiencia y persistencia frente a continuación alineada y whipsaw posterior, condicionando por momentum y volatilidad.
- H2 evalúa variación negativa reciente frente a retorno y variación negativa posteriores.
- Los intervalos de bloques describen incertidumbre temporal dentro de cada activo; no resuelven correlación entre ETFs ni selección previa del universo.
- Cualquier patrón de 2024–2026 sigue siendo exploratorio. Este laboratorio no selecciona variables ni crea una política de inversión.""", "conclusion"),
]

NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
notebook = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"}, "language_info":{"name":"python","version":"3.13"}})
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
