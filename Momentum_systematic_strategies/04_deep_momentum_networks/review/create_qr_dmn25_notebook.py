"""Build the QR-DMN-25 executed-notebook source."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "18_incremental_volatility_information.ipynb"

def markdown(source, cell_id):
    cell = new_markdown_cell(source)
    cell["id"] = cell_id
    return cell

def code(source, cell_id):
    cell = new_code_cell(source)
    cell["id"] = cell_id
    return cell

cells = [
    markdown("""# Deep Momentum Networks — Laboratorio 18

# Información incremental para el pronóstico de volatilidad

> Pregunta: ¿la sorpresa de varianza añade capacidad predictiva para el riesgo posterior cuando la referencia ya conoce la volatilidad EWMA actualizada al cierre de $t$? Este laboratorio no entrena una DMN ni construye una estrategia.

La evaluación usa el panel congelado `dmn_historical_2010_v1`, sus diez ETFs principales y un objetivo de riesgo posterior de 21 sesiones. Los resultados, incluidos 2024–2026, son exploratorios.""", "title"),
    markdown("""## <b>Block 01 — Cronología, identidad y objetivo</b>

> La varianza previa $v_{t|t-1}$ sólo usa retornos hasta $t-1$. Tras observar $r_t$, la EWMA se actualiza al cierre: $v_{t|t}=\\lambda v_{t|t-1}+(1-\\lambda)r_t^2$. La sorpresa es $s_t=r_t^2/v_{t|t-1}-1$.

Por tanto, $v_{t|t}=v_{t|t-1}[1+(1-\\lambda)s_t]$: una vez conocidos la EWMA previa y la sorpresa, la actualización queda determinada. El modelo A ya recibe la volatilidad EWMA **actualizada** al cierre de $t$ y momentum 126d; el modelo B añade $s_t$ para comprobar si queda información incremental sobre el riesgo posterior.

El objetivo es la **volatilidad RMS realizada anualizada** de las 21 sesiones siguientes: $\\sqrt{252\\cdot\\operatorname{mean}(r_{t+1}^2,\\ldots,r_{t+21}^2)}$. No se sustituye inadvertidamente por una varianza. Las etiquetas empiezan estrictamente en $t+1$.""", "chronology"),
    code("""import json
from pathlib import Path
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir():
            return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn25_run_v2'
RESULTS = RUN / 'results'
meta = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
assert checks.result.all() and meta['lambda'] == .94 and 't+1' in meta['target']
display(checks)
print(meta['target'])
print('Identidad máxima de redondeo:', f\"{meta['surprise_identity_max_abs_error']:.2e}\")""", "setup"),
    markdown("""## <b>Block 02 — Evaluación cronológica fuera de muestra</b>

> Cada pronóstico anual se ajusta únicamente con etiquetas cuyo horizonte completo de 21 sesiones terminó antes del cierre del año calendario anterior. La normalización se estima exclusivamente con ese conjunto de entrenamiento. Se comparan los errores fuera de muestra, no sólo los coeficientes.

La incertidumbre de la diferencia de MAE usa un bootstrap circular de bloques de 21 sesiones, fijo y descriptivo. Las ventanas objetivo se solapan y los ETFs están correlacionados; por ello no se interpreta como una batería de pruebas independientes.""", "oos"),
    code("""import matplotlib.pyplot as plt

metrics = pd.read_csv(RESULTS / 'metrics_by_asset_model_period.csv')
paired = pd.read_csv(RESULTS / 'incremental_error_comparison.csv')
pred = pd.read_csv(RESULTS / 'oos_predictions.csv', parse_dates=['date', 'label_end_date'])
overall = metrics.loc[metrics.period == '2018-2026'].pivot(index='asset', columns='model', values=['mae', 'rmse'])
display(overall.round(4))
display(paired[['asset','observations','delta_mae_B_minus_A','delta_rmse_B_minus_A','block_ci90_delta_mae_low','block_ci90_delta_mae_high','mae_improvement_pct']].round(5))
plot = paired.sort_values('delta_mae_B_minus_A')
fig, ax = plt.subplots(figsize=(8, 4.5))
colors = ['#b64b4b' if value > 0 else '#397a62' for value in plot.delta_mae_B_minus_A]
ax.barh(plot.asset, plot.delta_mae_B_minus_A, color=colors)
ax.axvline(0, color='black', lw=.8)
ax.set(title='Cambio de MAE fuera de muestra: B − A', xlabel='Volatilidad RMS anualizada')
plt.show()
yearly = pred.groupby(['asset','evaluation_year','model'], as_index=False).agg(mae=('error',lambda x: x.abs().mean()), rmse=('error',lambda x: (x.pow(2).mean())**.5), observations=('error','size'))
display(yearly.round(4))""", "oos-results"),
    markdown("""## <b>Block 03 — Estabilidad y sorpresas extremas</b>

> El percentil 95 de sorpresa se calcula de nuevo en cada ciclo usando sólo el entrenamiento históricamente permitido. Esta partición pregunta si los errores cambian cerca de sorpresas grandes; no define un umbral operativo ni una regla de exposición.""", "stability"),
    code("""thresholds = pd.read_csv(RESULTS / 'training_extreme_thresholds.csv')
extreme = pred.groupby(['asset','model','period','extreme_surprise'], as_index=False).agg(observations=('error','size'), mae=('error',lambda x: x.abs().mean()), rmse=('error',lambda x:(x.pow(2).mean())**.5))
display(extreme.round(4))
display(thresholds.groupby('evaluation_year', as_index=False).surprise_q95_training.median().round(4))
xle = pred.loc[(pred.asset == 'XLE') & (pred.evaluation_year == 2024)]
fig, ax = plt.subplots(figsize=(9, 4))
for model, item in xle.groupby('model', sort=False):
    ax.plot(item.date, item.forecast_rms_vol_21, label=model, alpha=.85)
ax.plot(xle.date, xle.future_rms_vol_21, color='black', lw=.9, label='RMS realizada 21d')
ax.set(title='XLE 2024 — pronósticos fuera de muestra', xlabel='fecha de decisión', ylabel='volatilidad anualizada')
ax.legend(fontsize=8)
plt.show()""", "stability-results"),
    markdown("""## <b>Conclusión</b>

- La identidad EWMA se verificó numéricamente: la sorpresa no es una fuente independiente de la volatilidad actualizada; aporta la composición entre varianza previa y retorno sorprendente.
- A y B se estiman de forma cronológica con etiquetas completas antes de cada corte, y se comparan en las mismas fechas fuera de muestra.
- La evidencia debe leerse por activo, periodo y sorpresas extremas: una reducción aislada de MAE o RMSE no basta para afirmar utilidad económica material.
- Los objetivos se solapan y los activos comparten riesgo; el bootstrap de bloques es un diagnóstico descriptivo, no confirmación estadística independiente.
- Este laboratorio no demuestra una señal de retorno ni justifica añadir la variable a una DMN sin una evaluación posterior independiente.""", "conclusion"),
]

notebook = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
