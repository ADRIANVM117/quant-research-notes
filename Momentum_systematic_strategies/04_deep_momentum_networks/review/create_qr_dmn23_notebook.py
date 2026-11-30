"""Create the compact executed report for QR-DMN-23."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "16_risk_comparable_attribution.ipynb"


def md(text, cell_id):
    c = new_markdown_cell(text); c["id"] = cell_id; return c


def py(text, cell_id):
    c = new_code_cell(text); c["id"] = cell_id; return c


cells = [
    md("""# Deep Momentum Networks - Laboratorio 16

# Atribucion de politicas con riesgo comparable

> Pregunta: la variacion temporal de la LSTM conserva alguna diferencia economica frente a controles simples cuando se compara bajo un presupuesto comun de riesgo? Es un analisis secundario, exploratorio y no reentrena ninguna red.""", "title"),
    md("""## <b>Block 01 - Escalamiento causal por ciclo</b>

> Cada ciclo calcula para cada politica una escala igual a objetivo de 12% dividido por la media historica, disponible antes del ciclo, de `position x EWMA volatility annual`. La posicion resultante se limita a $[0,1]$. La volatilidad EWMA, posiciones historicas y datos usados para calibrar pertenecen al periodo anterior al ciclo; no se usa volatilidad realizada futura de XLF.

Las sesiones puente conservan la posicion escalada heredada. El primer peso nuevo entra unicamente en la primera decision activa del modelo correspondiente.""", "method"),
    py(r'''import json
from pathlib import Path
import numpy as np
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir(): return candidate
    raise FileNotFoundError('No se encontro la raiz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn23_run_v2'
RESULTS = RUN / 'results'
meta = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
assert checks.result.all() and meta['risk_target_annual_pct'] == 12.0
display(checks)
print('Integridad del panel, causalidad de escala y continuidad de sesiones puente: verificadas.')''', "setup"),
    md("""## <b>Block 02 - Riesgo previsto y riesgo realizado</b>

> La comparacion conserva TSMOM, correccion constante y las tres LSTM cronologicas. Se muestran por separado la meta comun, la volatilidad forecast despues del limite 1x y la volatilidad observada en la evaluacion. El limite puede impedir alcanzar la meta, por lo que igualdad perfecta de riesgo no se presume.""", "risk"),
    py(r'''risk = pd.read_csv(RESULTS / 'risk_calibration.csv')
metrics = pd.read_csv(RESULTS / 'metrics_original_and_risk_comparable.csv')
display(risk.round(4))
display(metrics.round(3))

comparison = metrics.pivot(index=['strategy','seed'], columns='comparison', values=['compound_net_pct','sharpe_net','annual_vol_pct','mean_exposure_pct','turnover_total','costs_total_pct']).reset_index()
display(comparison.round(3))''', "risk-results"),
    md("""## <b>Block 03 - Atribucion y diferencias diarias</b>

> Para la version escalada se descompone $Delta neto = Delta bruto - Delta costes$ contra TSMOM. Las diferencias LSTM menos correccion constante se emparejan fecha a fecha. Los dias extremos son resultados ex post: sirven para describir concentracion, no para una decision disponible en tiempo real.""", "attribution"),
    py(r'''state = pd.read_csv(RESULTS / 'risk_comparable_attribution_by_state.csv')
pairs = pd.read_csv(RESULTS / 'lstm_vs_constant_paired_daily.csv')
extremes = pd.read_csv(RESULTS / 'lstm_vs_constant_extremes.csv', parse_dates=['return_date'])
display(state.round(4)); display(pairs.round(4)); display(extremes.round(3))
print('La escala comun no identifica causalmente alpha temporal: aun pueden influir timing, nivel de exposicion, costes y sensibilidad de semilla.')''', "attribution-results"),
    md("""## <b>Conclusion</b>

- El escalamiento se calibra antes de cada ciclo y mantiene posiciones long/cash sin apalancamiento.
- El limite 1x puede dejar la volatilidad forecast por debajo de la meta; la volatilidad realizada se reporta, no se usa para calibrar.
- Se separan nivel de exposicion, retorno bruto y costes antes de interpretar diferencias LSTM-control.
- La evaluacion 2024-2026 fue examinada previamente y sigue siendo exploratoria; no selecciona una semilla ni una politica para produccion.""", "conclusion"),
]
nb = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True); nbformat.write(nb, NOTEBOOK); print(NOTEBOOK)
