"""Build QR-DMN-29's compact executed notebook from persisted inference outputs."""
from pathlib import Path
import nbformat as nbf

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn29_run"
TARGET = DMN / "notebooks" / "22_cross_asset_risk_information.ipynb"
if TARGET.exists():
    raise FileExistsError(f"Refusing to overwrite {TARGET}")

nb = nbf.v4.new_notebook()
nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python", "pygments_lexer": "ipython3"}}
nb.cells = [
    nbf.v4.new_markdown_cell("# Laboratorio 22 — Cross-Asset Bond-to-Equity Risk Information\n\n> Diagnóstico exploratorio de si el rendimiento relativo TLT–SHY añade información para pronosticar semivolatilidad negativa futura de XLF. No se entrenan redes ni se construye una estrategia."),
    nbf.v4.new_markdown_cell("## <b>Block 01 — Variable y cronología</b>\n\n> La variable causal es $m^{bond}_{t,21}=\\ln(TLT_t/TLT_{t-21})-\\ln(SHY_t/SHY_{t-21})$. No es una pendiente observada de la curva de rendimientos.\n\nLa etiqueta es $\\sqrt{(252/21)\\sum_{j=1}^{21}\\min(r_{t+j},0)^2}$: semivolatilidad negativa anualizada, no CVaR ni drawdown. Cada corte anual entrena sólo con etiquetas cuyo horizonte ya había terminado."),
    nbf.v4.new_code_cell("from pathlib import Path\nimport json\nimport pandas as pd\nfrom IPython.display import display, Image\n\nroot = Path.cwd()\nwhile not (root / 'Momentum_systematic_strategies').exists():\n    root = root.parent\nrun = root / 'Momentum_systematic_strategies' / '04_deep_momentum_networks' / 'review' / 'qr_dmn29_run'\nresults = run / 'results'\nmeta = json.loads((run / 'analysis_metadata.json').read_text(encoding='utf-8'))\nmetrics = pd.read_csv(results / 'metrics_by_period.csv')\npaired = pd.read_csv(results / 'paired_error_comparison.csv')\nchecks = pd.read_csv(results / 'verification_checks.csv')\nprint('Panel:', meta['dataset_version'])\nprint('Regularización Ridge fija:', meta['ridge_alpha_fixed'])\nprint('Evaluación:', meta['evaluation'])"),
    nbf.v4.new_markdown_cell("## <b>Block 02 — Modelos comparados</b>\n\n> El modelo A usa momentum 126d y EWMA de XLF, más momentum 21d de SPY. El modelo B añade únicamente el rendimiento relativo de bonos predefinido. Ambos usan la misma estandarización de entrenamiento, Ridge fijo y fechas de evaluación."),
    nbf.v4.new_code_cell("display(checks)\ndisplay(metrics.round(5))\nImage(filename=str(run / 'figures' / 'oos_bond_information_comparison.png'))"),
    nbf.v4.new_markdown_cell("## <b>Block 03 — Información incremental</b>\n\n> Los diferenciales B − A se calculan en las mismas fechas. El intervalo procede de bootstrap circular de bloques de 21 sesiones; es un diagnóstico de dependencia temporal, no una prueba confirmatoria independiente."),
    nbf.v4.new_code_cell("display(paired.round(6))\npredictions = pd.read_csv(results / 'oos_predictions.csv', parse_dates=['date', 'label_end_date'])\nprint('Predicciones OOS:', len(predictions), '| fechas por modelo:', predictions.groupby('model').size().to_dict())"),
    nbf.v4.new_markdown_cell("## <b>Conclusión</b>\n\n- La atribución usa información observada al cierre de la fecha de decisión; las etiquetas empiezan en la sesión siguiente.\n- Una reducción de MAE o RMSE describiría información incremental de riesgo bajo esta especificación, no una señal de retorno ni una mejora automática de una DMN.\n- La revisión separa episodios de downside elevado usando un umbral calculado sólo con entrenamiento para comprobar concentración descriptiva.\n- Este experimento continúa siendo exploratorio, especialmente porque la historia ya fue examinada en laboratorios previos.")
]
TARGET.parent.mkdir(parents=True, exist_ok=True)
nbf.write(nb, TARGET)
print(TARGET)
