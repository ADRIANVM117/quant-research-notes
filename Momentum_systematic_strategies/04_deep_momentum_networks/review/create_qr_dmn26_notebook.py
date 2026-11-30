"""Create the executed report for QR-DMN-26."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "19_factor_conditioned_momentum_risk.ipynb"

def markdown(source, cell_id):
    cell = new_markdown_cell(source)
    cell["id"] = cell_id
    return cell

def code(source, cell_id):
    cell = new_code_cell(source)
    cell["id"] = cell_id
    return cell

cells = [
    markdown("""# Deep Momentum Networks — Laboratorio 19

# Momentum y riesgo condicionados por factores

> Pregunta: ¿la composición sistemática y residual de una tendencia aporta información incremental sobre continuación y riesgo futuro respecto al momentum total y la volatilidad EWMA? El análisis es exploratorio, no una política de trading.

Se utiliza exclusivamente el panel congelado `dmn_historical_2010_v1`. XLE y XLF son los activos de estudio; los factores observables son MKT = SPY, SIZE = IWM − SPY y GV = IWF − IWD, todos en retornos logarítmicos ajustados.""", "title"),
    markdown("""## <b>Block 01 — Atribución causal y variables</b>

> Para explicar el retorno logarítmico realizado en $t$, se estima OLS móvil con 252 sesiones terminadas en $t-1$, incluyendo intercepto. Con los retornos factoriales contemporáneos observados al cierre de $t$, el componente sistemático es $\\hat{r}^{sys}_t=\\hat{\\alpha}_{t-1}+\\hat{\\beta}_{t-1}'F_t$ y el residual es $\\hat{r}^{res}_t=r_t-\\hat{r}^{sys}_t$.

El intercepto se incluye dentro del retorno sistemático. Por construcción, $r_t=\\hat{r}^{sys}_t+\\hat{r}^{res}_t$ hasta tolerancia numérica. Esta atribución contemporánea no pretende predecir $r_t$ antes de conocer los factores de la sesión.

Se acumulan los tres retornos durante 126 sesiones. H1 añade momentum residual 126d a los controles; H2 añade RMS residual 21d. No se introducen simultáneamente momentum total, sistemático y residual como regresores, evitando la colinealidad exacta.""", "attribution"),
    code("""import json
from pathlib import Path
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir():
            return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn26_run_v4'
RESULTS = RUN / 'results'
meta = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
assert checks.result.all() and meta['rolling_ols']['window_sessions'] == 252
assert meta['reconstruction_max_abs_error'] < 1e-14
display(checks)
print('Error máximo de reconstrucción:', f\"{meta['reconstruction_max_abs_error']:.2e}\")
print('Ventana OOS:', meta['oos'])""", "setup"),
    markdown("""## <b>Block 02 — Pronóstico incremental fuera de muestra</b>

> H1 predice continuación de 21 sesiones alineada con el signo del momentum total 126d. H2 predice, por separado, volatilidad RMS anualizada y pérdida acumulada no negativa de las 21 sesiones siguientes. Las etiquetas comienzan en $t+1$.

Cada pronóstico anual se ajusta sólo con etiquetas completas antes del cierre del año anterior. A usa momentum total y EWMA actualizada; B añade la característica factorial correspondiente. La comparación se hace en las mismas fechas, mediante MAE y RMSE fuera de muestra.""", "oos"),
    code("""import matplotlib.pyplot as plt

paired = pd.read_csv(RESULTS / 'incremental_error_comparison.csv')
metrics = pd.read_csv(RESULTS / 'metrics_by_asset_model_period.csv')
pred = pd.read_csv(RESULTS / 'oos_predictions.csv', parse_dates=['date', 'label_end_date'])
display(paired[['asset','hypothesis','target_name','observations','delta_mae_B_minus_A','delta_rmse_B_minus_A','block_ci90_delta_mae_low','block_ci90_delta_mae_high','mae_improvement_pct']].round(5))
display(metrics.loc[metrics.period.eq('2024-2026')].round(4))

plot = paired.loc[paired.hypothesis.isin(['H1_continuation','H2_future_risk'])].copy()
labels = plot.asset + ' — ' + plot.hypothesis.str.replace('H1_', '').str.replace('H2_', '')
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.barh(labels, plot.delta_mae_B_minus_A, color=['#b64b4b' if value > 0 else '#397a62' for value in plot.delta_mae_B_minus_A])
ax.axvline(0, color='black', lw=.8)
ax.set(title='Cambio de MAE fuera de muestra: B − A', xlabel='unidades del objetivo')
plt.show()""", "oos-results"),
    markdown("""## <b>Block 03 — Períodos y característica extrema</b>

> El percentil 95 de la magnitud de la característica residual se calcula exclusivamente con el entrenamiento permitido de cada ciclo. Las comparaciones por períodos y extremos son descriptivas: los horizontes de 21 sesiones se solapan y los dos activos no son réplicas independientes.""", "stability"),
    code("""thresholds = pd.read_csv(RESULTS / 'training_feature_thresholds.csv')
extreme = pred.groupby(['asset','hypothesis','model','period','feature_extreme'], as_index=False).agg(observations=('error','size'), mae=('error', lambda x: x.abs().mean()), rmse=('error', lambda x: (x.pow(2).mean())**.5))
display(extreme.round(4))
display(thresholds.groupby(['hypothesis','evaluation_year'], as_index=False).training_abs_feature_q95.median().round(4))

panel = pd.read_csv(RESULTS / 'causal_factor_panel.csv', parse_dates=['date'])
xle = panel.loc[(panel.asset == 'XLE') & (panel.date >= '2024-01-01')]
fig, ax = plt.subplots(figsize=(9, 4))
ax.plot(xle.date, xle.momentum_total_126, label='total 126d', lw=.9)
ax.plot(xle.date, xle.momentum_systematic_126, label='sistemático 126d', lw=.9)
ax.plot(xle.date, xle.momentum_residual_126, label='residual 126d', lw=.9)
ax.axhline(0, color='black', lw=.6)
ax.set(title='XLE — composición de momentum', xlabel='fecha', ylabel='retorno log acumulado')
ax.legend(fontsize=8)
plt.show()""", "stability-results"),
    markdown("""## <b>Conclusión</b>

- La descomposición utiliza factores contemporáneos sólo para atribuir un retorno ya realizado; no equivale a una señal conocida antes de la sesión.
- La característica residual se evalúa como información estadística incremental frente a los mismos controles de momentum total y EWMA, mediante errores fuera de muestra, no sólo coeficientes internos.
- Las diferencias deben examinarse por activo, objetivo y período: una reducción aislada de MAE no establece estabilidad predictiva ni utilidad económica.
- El residual puede contener beta desactualizada, factores omitidos o ruido; no se interpreta automáticamente como componente idiosincrático puro.
- Ningún resultado demuestra una futura política rentable. 2024–2026 y ambos activos ya han sido examinados, por lo que esta evidencia sigue siendo exploratoria.""", "conclusion"),
]

notebook = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
