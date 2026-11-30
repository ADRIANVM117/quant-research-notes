"""Build the compact, result-reading notebook for QR-DMN-28."""
from pathlib import Path
import nbformat as nbf

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn28_run"
TARGET = DMN / "notebooks" / "21_cash_carry_sensitivity.ipynb"

if TARGET.exists():
    raise FileExistsError(f"Refusing to overwrite {TARGET}")

nb = nbf.v4.new_notebook()
nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python", "pygments_lexer": "ipython3"}}
nb.cells = [
    nbf.v4.new_markdown_cell("# Laboratorio 21 — Cash Carry & Exposure Incentives\n\n> Sensibilidad económica de trayectorias XLF ya congeladas. No se reentrenan redes ni se alteran posiciones, costes o fechas."),
    nbf.v4.new_markdown_cell("## <b>Block 01 — Convención de efectivo</b>\n\n> Para cada intervalo entre la decisión en $t$ y el retorno realizado en $t+1$, el efectivo usa una tasa efectiva anual ilustrativa convertida con días calendario: $r_{cash,t}=(1+r_{anual})^{d_t/365}-1$. Así, fines de semana, festivos y sesiones puente acumulan carry sin generar operaciones.\n\nLa contabilidad es $r_{net}=w_t r_{ETF,t+1}+(1-w_t)r_{cash,t}-coste_t$. Las tasas 0%, 3% y 5% no representan tipos históricos ni condiciones de IBKR."),
    nbf.v4.new_code_cell("from pathlib import Path\nimport json\nimport pandas as pd\nfrom IPython.display import display, Image\n\nroot = Path.cwd()\nwhile not (root / 'Momentum_systematic_strategies').exists():\n    root = root.parent\nrun = root / 'Momentum_systematic_strategies' / '04_deep_momentum_networks' / 'review' / 'qr_dmn28_run'\nresults = run / 'results'\nmetadata = json.loads((run / 'analysis_metadata.json').read_text(encoding='utf-8'))\nmetrics = pd.read_csv(results / 'policy_metrics.csv')\nadvantages = pd.read_csv(results / 'relative_advantages.csv')\nchecks = pd.read_csv(results / 'verification_checks.csv')\nintervals = pd.read_csv(results / 'calendar_interval_checks.csv')\nprint('Dataset:', metadata['dataset_version'])\nprint('Trayectorias por política:', metadata['period']['returns_per_path'])\nprint('Convención:', metadata['cash_assumptions']['convention'])"),
    nbf.v4.new_markdown_cell("## <b>Block 02 — Reconciliación de trayectorias</b>\n\n> El escenario 0% debe ser idéntico al P&L ya registrado. Las sesiones puente conservan su posición heredada y turnover cero; no se fabrican rebalanceos."),
    nbf.v4.new_code_cell("display(checks)\nprint('Intervalos de días calendario entre decisión y retorno:')\ndisplay(intervals)"),
    nbf.v4.new_markdown_cell("## <b>Block 03 — Resultados económicos</b>\n\n> Se reportan Sharpe sobre retorno total y Sharpe sobre retorno excedente al efectivo por separado. El segundo elimina mecánicamente el carry común del intervalo, pero ambos siguen siendo resultados exploratorios."),
    nbf.v4.new_code_cell("columns = ['scenario', 'policy', 'compound_net_return', 'sharpe_total', 'sharpe_excess_cash', 'annualized_volatility', 'max_drawdown', 'mean_exposure', 'cumulative_turnover', 'cumulative_costs']\ndisplay(metrics[columns].round(4))\nImage(filename=str(run / 'figures' / 'compound_return_sensitivity.png'))"),
    nbf.v4.new_markdown_cell("## <b>Block 04 — Diferenciales de política</b>\n\n> Los diferenciales se calculan sobre las mismas fechas. Una remuneración de efectivo puede cambiar la comparación porque las políticas mantienen fracciones distintas fuera de XLF; no constituye evidencia de una tasa realizable."),
    nbf.v4.new_code_cell("display(advantages.round(5))\nImage(filename=str(run / 'figures' / 'lstm_vs_constant_daily_difference.png'))"),
    nbf.v4.new_markdown_cell("## <b>Conclusión</b>\n\n- El caso 0% reconstruye las trayectorias netas originales exactamente.\n- El carry recompensa mecánicamente las fracciones en efectivo, incluidas las sesiones puente y los intervalos no bursátiles.\n- La comparación LSTM, corrección constante y TSMOM debe leerse junto con exposición, turnover y costes, no sólo con retorno compuesto.\n- Para una réplica histórica causal harían falta rendimientos de efectivo fechados, reglas de devengo, hora de disponibilidad, tipo de cuenta, impuestos y condiciones de settlement.\n\n> Esta sensibilidad no convierte las trayectorias exploratorias en una simulación operativa de IBKR.")
]
TARGET.parent.mkdir(parents=True, exist_ok=True)
nbf.write(nb, TARGET)
print(TARGET)
