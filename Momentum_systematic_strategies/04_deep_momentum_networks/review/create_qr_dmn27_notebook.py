"""Create the executed report for QR-DMN-27."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "20_sharpe_loss_diagnostics.ipynb"

def markdown(source, cell_id):
    cell = new_markdown_cell(source)
    cell["id"] = cell_id
    return cell

def code(source, cell_id):
    cell = new_code_cell(source)
    cell["id"] = cell_id
    return cell

cells = [
    markdown("""# Deep Momentum Networks — Laboratorio 20

# Diagnóstico de pérdida Sharpe y gradientes de política

> Pregunta: ¿la pérdida Sharpe neto y las restricciones de exposición favorecen una política con sesgo positivo y reducen la sensibilidad local de la LSTM? Se inspeccionan checkpoints existentes; no se reentrena ningún modelo.

El foco es el ciclo de 2024: seis ETFs equity de entrenamiento, información disponible hasta 2023 y LSTM cronológicas de semillas 42, 101 y 202.""", "title"),
    markdown("""## <b>Block 01 — Pérdida original y reconstrucción</b>

> Para cada fecha de decisión, la política usa $w_t=\\operatorname{clip}(w_t^{TSMOM}+0.20\\tanh(z_t),0,1)$. El retorno neto agregado es el promedio de $w_t r_{t+1}-0.0005|w_t-w_{t-1}|$ entre los seis ETFs. La pérdida es el negativo de su Sharpe anualizado.

Los checkpoints del ciclo 2024 se cargan por hash. Las posiciones de XLF almacenadas por el Laboratorio 13 se reproducen como verificación de inferencia, no como selección de una modificación basada en su desempeño posterior.""", "loss"),
    code("""import json
from pathlib import Path
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / 'Momentum_systematic_strategies').is_dir():
            return candidate
    raise FileNotFoundError('No se encontró la raíz del repositorio.')

ROOT = repo_root()
RUN = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn27_run'
RESULTS = RUN / 'results'
meta = json.loads((RUN / 'analysis_metadata.json').read_text(encoding='utf-8'))
checks = pd.read_csv(RESULTS / 'verification_checks.csv')
reproduction = pd.read_csv(RESULTS / 'xlf_position_reproduction.csv')
assert checks.result.all() and meta['no_retraining']
assert reproduction.max_abs_position_difference.max() <= 1e-6
display(checks)
display(reproduction)
print('Entrenamiento finalizado:', meta['training']['end'])
print('Perturbaciones crudas predefinidas:', meta['perturbations_raw_output_bias'])""", "setup"),
    markdown("""## <b>Block 02 — Saturación y gradientes locales</b>

> La saturación de `tanh` se mide como $|\\tanh(z)|\\geq0.95$. La sensibilidad local antes del `clip` es $0.20[1-\\tanh(z)^2]$; después del `clip` es cero cuando el límite long/cash está activo. Estas derivadas son locales: no identifican por sí solas todo el mecanismo de aprendizaje.

Los gradientes se evalúan en el checkpoint final sobre el entrenamiento pre-2024, sin realizar un paso de optimización.""", "saturation"),
    code("""import matplotlib.pyplot as plt

saturation = pd.read_csv(RESULTS / 'saturation_and_sensitivity.csv')
gradients = pd.read_csv(RESULTS / 'gradient_norms.csv')
policies = pd.read_csv(RESULTS / 'exposure_level_vs_variation.csv')
display(saturation.round(4))
display(gradients.round(5))
display(policies.round(4))

fig, axes = plt.subplots(1, 2, figsize=(12, 4))
axes[0].bar(saturation.seed.astype(str), saturation.pct_tanh_abs_ge_095, label='|tanh| ≥ .95')
axes[0].bar(saturation.seed.astype(str), saturation.pct_clip_upper, alpha=.55, label='clip superior')
axes[0].set(title='Saturación en entrenamiento pre-2024', xlabel='semilla', ylabel='proporción')
axes[0].legend(fontsize=8)
for group, item in gradients.groupby('group'):
    axes[1].plot(item.seed.astype(str), item.gradient_norm, marker='o', label=group)
axes[1].set(title='Normas de gradiente en el checkpoint final', xlabel='semilla', ylabel='norma L2')
axes[1].legend(fontsize=8)
plt.tight_layout(); plt.show()""", "saturation-results"),
    markdown("""## <b>Block 03 — Sensibilidad del sesgo y nivel de exposición</b>

> Se desplaza sólo el sesgo crudo de la capa residual en $[-0.05,-0.02,0,0.02,0.05]$, simétricamente y sin actualizar parámetros. La corrección constante de Laboratorio 15 se usa únicamente como referencia fija. También se muestra una versión con el ajuste medio de cada LSTM para distinguir nivel de exposición de variación temporal.

Estas perturbaciones describen la superficie local de la pérdida observada; no se usan para escoger sesgos, políticas o hiperparámetros.""", "perturbations"),
    code("""perturbation = pd.read_csv(RESULTS / 'bias_perturbation_sensitivity.csv')
display(perturbation.round(5))

fig, ax = plt.subplots(figsize=(8, 4))
for seed, item in perturbation.groupby('seed', sort=False):
    ax.plot(item.bias_delta_raw, item.training_sharpe, marker='o', label=str(seed))
ax.axvline(0, color='black', lw=.7)
ax.set(title='Sensibilidad diagnóstica al sesgo residual', xlabel='perturbación simétrica del sesgo crudo', ylabel='Sharpe neto de entrenamiento')
ax.legend(title='semilla', fontsize=8)
plt.show()""", "perturbation-results"),
    markdown("""## <b>Conclusión</b>

- Los hashes de los checkpoints y las posiciones almacenadas se reprodujeron sin reentrenamiento; el análisis usa únicamente información de entrenamiento anterior a 2024.
- Una proporción elevada de propuestas se acerca a la saturación y el `clip` elimina sensibilidad efectiva cuando la posición alcanza 0 o 1. Esto puede hacer que diferencias en propuestas no se traduzcan completamente en diferencias de exposición.
- Los parámetros recurrentes conservan gradientes no nulos en los checkpoints, pero ello sólo muestra sensibilidad local de la pérdida, no prueba que la memoria recurrente genere valor económico incremental.
- La comparación entre LSTM, ajuste medio y corrección constante ayuda a separar sesgo de exposición de variación temporal, pero es descriptiva y dentro de muestra.
- Las perturbaciones simétricas no seleccionan una nueva política; la evaluación prospectiva continúa siendo necesaria antes de cualquier conclusión económica.""", "conclusion"),
]

notebook = new_notebook(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}})
NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
