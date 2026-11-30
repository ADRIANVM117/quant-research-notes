"""Create the compact executed report for QR-DMN-22."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "15_exposure_bias_ablation.ipynb"


def md(text, cell_id):
    cell = new_markdown_cell(text); cell["id"] = cell_id; return cell


def py(text, cell_id):
    cell = new_code_cell(text); cell["id"] = cell_id; return cell


cells = [
    md("""# Deep Momentum Networks - Laboratorio 15

# Sesgo de exposicion frente a valor de politica temporal

> Pregunta: la LSTM mejora economicamente por variacion temporal de decisiones o sobre todo por elevar la exposicion del TSMOM? Esta ablacion es exploratoria y fue motivada por resultados ya observados en los laboratorios 13 y 14.""", "title"),
    md("""## <b>Block 01 - Diseno congelado</b>

> La condicion B se conserva: SPY, QQQ, IWM, IWD, IWF y XLE entrenan los controles; XLF queda reservado para transferencia. Se reutilizan sin reentrenamiento las tres trayectorias LSTM cronologicas de QR-DMN-20. Los controles constante y long/cash se ajustan por ciclo exclusivamente con los seis ETFs, 80 epocas, `learning_rate=0.01`, limite residual de 0.20 y coste de 5 bps.

Los retornos corresponden a la sesion posterior a cada decision. La primera sesion de 2024 permanece en efectivo; las sesiones puente 2025 y 2026 conservan la posicion heredada sin rebalanceo ni coste ficticio.""", "design"),
    py(r'''import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir(): return candidate
    raise FileNotFoundError('No se encontro la raiz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn22_run'
RESULTS = RUN / 'results'
metadata = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
assert checks.result.all() and metadata['source_lstm_rows'] == 2169
display(checks)
print('Panel congelado, sesgo de XLF y trayectorias LSTM reutilizadas: verificados.')''', "setup"),
    md("""## <b>Block 02 - Controles aprendidos y comparacion economica</b>

> El control constante aprende un solo ajuste residual. El control por estado aprende un ajuste para cash y otro para long. Ninguno recibe XLF al entrenar. Las metricas LSTM son las salidas originales QR-DMN-20; no se sustituyen ni recalculan con nuevos checkpoints.""", "economic"),
    py(r'''parameters = pd.read_csv(RESULTS / 'control_parameters.csv')
metrics = pd.read_csv(RESULTS / 'metrics.csv')
paired = pd.read_csv(RESULTS / 'paired_daily_differences.csv')
display(parameters.round(4)); display(metrics.round(3)); display(paired.round(4))

daily = pd.read_csv(RESULTS / 'daily_results.csv', parse_dates=['return_date'])
fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout='constrained')
for strategy, part in daily.loc[(daily.strategy != 'LSTM') | (daily.seed.astype(str) == '42')].groupby('strategy', sort=False):
    axes[0].plot(part.return_date, np.cumprod(1 + part.net.to_numpy()), label=strategy)
axes[0].set_title('XLF - crecimiento neto; LSTM semilla 42'); axes[0].set_ylabel('valor inicial = 1'); axes[0].legend()
state = pd.read_csv(RESULTS / 'attribution_by_state.csv')
chart = state.groupby(['strategy','baseline_state'], as_index=False).mean(numeric_only=True).pivot(index='strategy', columns='baseline_state', values='mean_delta_exposure')
chart.plot.bar(ax=axes[1]); axes[1].set_title('Exposicion adicional media por estado TSMOM'); axes[1].set_ylabel('delta de exposicion')
plt.show()''', "comparison"),
    md("""## <b>Block 03 - Atribucion frente a TSMOM</b>

> Para cada fecha se verifica $Delta neto = Delta bruto - Delta costes$. La separacion long/cash describe donde cambia la exposicion respecto al baseline; no constituye una senal disponible antes de la decision ni una atribucion causal de alpha.""", "attribution"),
    py(r'''attribution = pd.read_csv(RESULTS / 'attribution_by_state.csv')
display(attribution.round(4))
print('Interpretacion: si los controles de uno o dos parametros capturan una parte importante de la mejora LSTM, la evidencia favorece una explicacion de sesgo de exposicion. Las diferencias restantes siguen siendo exploratorias y pueden reflejar timing, capacidad, optimizacion o dependencia de la semilla.')''', "results"),
    md("""## <b>Conclusion</b>

- Los controles simples se ajustaron exclusivamente con los seis ETFs de entrenamiento; XLF no participa en sus parametros.
- La LSTM cronologica se reutiliza desde QR-DMN-20 sin reentrenamiento y se compara sobre las mismas 723 sesiones.
- La ablacion separa exposicion adicional, retorno bruto y coste, pero no valida una estrategia ni selecciona un ganador.
- Los anos 2024-2026 y XLF ya fueron examinados; cualquier lectura economica permanece exploratoria.""", "conclusion"),
]
nb = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(nb, NOTEBOOK)
print(NOTEBOOK)
