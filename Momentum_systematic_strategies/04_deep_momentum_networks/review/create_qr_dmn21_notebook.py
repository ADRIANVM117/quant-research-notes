"""Create the executed-report notebook for QR-DMN-21 without training models."""
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "14_residual_saturation_diagnostics.ipynb"


def markdown(source, cell_id):
    cell = new_markdown_cell(source)
    cell["id"] = cell_id
    return cell


def code(source, cell_id):
    cell = new_code_cell(source)
    cell["id"] = cell_id
    return cell


cells = [
    markdown("""# Deep Momentum Networks - Laboratorio 14

# Diagnostico de politica residual y saturacion de exposicion

> Pregunta: cuando las redes residuales proponen un ajuste, cuanto de ese ajuste llega realmente a la posicion despues de aplicar `clip(baseline + adjustment, 0, 1)`? Este laboratorio es exclusivamente de inferencia sobre los 27 checkpoints de QR-DMN-20; no reentrena ni modifica los resultados economicos anteriores.""", "title"),
    markdown("""## <b>Block 01 - Reproduccion congelada</b>

> Se verifica el manifiesto y los hashes del panel `dmn_historical_2010_v1`, se recargan los checkpoints de las tres variantes, tres semillas y tres ciclos, y se reconstruyen las posiciones activas de XLF. Las tres sesiones puente por variante-semilla conservan una posicion heredada y no se atribuyen a un checkpoint nuevo.

El ajuste **propuesto** es la salida acotada de la LSTM, en $[-0.20, 0.20]$. El ajuste **efectivo** es `position - baseline` despues del recorte final. Una saturacion se define cuando la posicion cruda alcanza o supera 0 o 1 antes del recorte.""", "design"),
    code(r'''import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir():
            return candidate
    raise FileNotFoundError('No se encontro la raiz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn21_run'
RESULTS = RUN / 'results'
metadata = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
assert checks.result.all()
assert metadata['source_checkpoints'] == 27 and metadata['active_decisions'] == 6480
display(checks)
print(f"Panel congelado verificado; {metadata['source_checkpoints']} checkpoints y {metadata['active_decisions']:,} decisiones activas reproducidas.")''', "setup"),
    markdown("""## <b>Block 02 - Ajuste propuesto, ajuste efectivo y limites</b>

> Las estadisticas se separan segun el estado del baseline TSMOM en la fecha de decision. La diferencia entre ajuste propuesto y efectivo mide exactamente la compresion creada por los limites de exposicion, no un coste ni un cambio de datos.""", "saturation"),
    code(r'''state = pd.read_csv(RESULTS / 'saturation_by_variant_seed_state.csv')
total = pd.read_csv(RESULTS / 'saturation_by_variant_seed.csv')
display(total.round(4))
display(state.round(4))

average = total.groupby('variant', as_index=False).mean(numeric_only=True)
fig, axes = plt.subplots(1, 2, figsize=(11, 3.6), layout='constrained')
for column, title in [('upper_saturation_pct', 'Saturacion superior'), ('clipping_removed_abs_mean', 'Ajuste abs. eliminado por clip')]:
    pivot = average.set_index('variant')[column].sort_values()
    axes[0 if column == 'upper_saturation_pct' else 1].bar(pivot.index, pivot.values)
    axes[0 if column == 'upper_saturation_pct' else 1].set_title(title)
    axes[0 if column == 'upper_saturation_pct' else 1].tick_params(axis='x', rotation=20)
axes[0].set_ylabel('% de decisiones activas')
axes[1].set_ylabel('exposicion')
plt.show()''', "saturation-results"),
    markdown("""## <b>Block 03 - Diferencias comprimidas y relacion economica</b>

> Para cada par de variantes y semilla, se compara la diferencia absoluta entre ajustes propuestos con la diferencia absoluta despues del `clip`. El porcentaje eliminado describe la fraccion de discrepancia de la red que no se transmite a la exposicion final. Turnover y costes se toman de los registros QR-DMN-20, sin recalcular PnL.""", "compression"),
    code(r'''pairs = pd.read_csv(RESULTS / 'pairwise_clip_compression.csv')
replay = pd.read_csv(RESULTS / 'residual_replay_active_decisions.csv', parse_dates=['decision_date', 'return_date'])
display(pairs.round(4))

economic = replay.groupby(['variant', 'seed'], as_index=False).agg(
    exposure=('position', 'mean'), turnover=('turnover', 'sum'), costs=('costs', 'sum'),
    proposed_abs=('proposed_adjustment', lambda x: x.abs().mean()),
    effective_abs=('effective_adjustment', lambda x: x.abs().mean()),
    clipped_abs=('clip_removed', lambda x: x.abs().mean())
)
display(economic.round(4))
print('Las correlaciones son descriptivas: exposicion, turnover y costes pertenecen al PnL congelado de QR-DMN-20.')''', "economic"),
    markdown("""## <b>Conclusion</b>

- Las posiciones activas reconstruidas desde los 27 checkpoints coinciden con QR-DMN-20 dentro de una tolerancia de $2\times10^{-7}$.
- La saturacion superior es frecuente; por ello, una parte de los ajustes residuales propuestos no llega a la exposicion realizada.
- La compresion se cuantifica entre variantes sin sustituir sus posiciones, costes o retornos historicos.
- Los resultados describen una politica residual ya seleccionada y anos previamente examinados; no son evidencia de una nueva estrategia ni de valor economico confirmatorio.""", "conclusion"),
]

notebook = new_notebook(cells=cells, metadata={"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python", "version": "3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
