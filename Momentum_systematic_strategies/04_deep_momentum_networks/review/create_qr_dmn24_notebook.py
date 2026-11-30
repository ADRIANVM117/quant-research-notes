"""Create the executed report for QR-DMN-24."""
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT=Path(__file__).resolve().parents[3]
NOTEBOOK=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"17_volatility_forecast_errors.ipynb"
def md(text,id): c=new_markdown_cell(text);c["id"]=id;return c
def py(text,id): c=new_code_cell(text);c["id"]=id;return c

cells=[
md("""# Deep Momentum Networks - Laboratorio 17

# Errores de pronostico de volatilidad y riesgo condicional

> Pregunta: los errores recientes de estimacion de volatilidad contienen informacion incremental sobre el riesgo posterior, mas alla de momentum y EWMA? Este estudio describe riesgo posterior; no construye una senal de retorno ni una estrategia.""","title"),
md("""## <b>Block 01 - Cronologia causal</b>

> Para cada activo, la varianza previa $v_{t|t-1}$ usa retornos hasta $t-1$. Tras observar $r_t$, se actualiza $v_{t|t}=lambda v_{t|t-1}+(1-lambda)r_t^2$. La sorpresa interpretable es $r_t^2/v_{t|t-1}-1$. Los outcomes comienzan estrictamente en $t+1$ y abarcan 21 sesiones.

La regresion descriptiva condiciona por momentum 126d y volatilidad EWMA previa. Usa errores HAC Bartlett de 21 lags debido al solapamiento de outcomes; no convierte las observaciones ETF-fecha en muestras independientes.""","method"),
py(r'''import json
from pathlib import Path
import pandas as pd

def repo_root():
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate/'Momentum_systematic_strategies').is_dir(): return candidate
    raise FileNotFoundError('No se encontro la raiz del repositorio.')

ROOT=repo_root(); RUN=ROOT/'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn24_run'; RESULTS=RUN/'results'
meta=json.loads((RUN/'analysis_metadata.json').read_text(encoding='utf-8')); checks=pd.read_csv(RESULTS/'verification_checks.csv')
assert checks.result.all() and meta['lambda']==.94 and meta['future_horizon_sessions']==21
display(checks)
print('Panel congelado, orden temporal y prueba de perturbacion causal: verificados.')''','setup'),
md("""## <b>Block 02 - Magnitud, persistencia y asociacion condicional</b>

> Un beta positivo de sorpresa para volatilidad futura indica que un retorno con varianza inesperada se asocia con mayor riesgo posterior despues de controlar el nivel EWMA y momentum. No implica que la sorpresa prediga la direccion del retorno futuro.""","associations"),
py(r'''import matplotlib.pyplot as plt
full=pd.read_csv(RESULTS/'full_sample_associations.csv'); persistence=pd.read_csv(RESULTS/'surprise_persistence.csv'); by_period=pd.read_csv(RESULTS/'associations_by_asset_period.csv')
display(full.round(4)); display(persistence.round(4)); display(by_period.round(4))
heat=full.pivot(index='asset',columns='outcome',values='beta_surprise')
fig,ax=plt.subplots(figsize=(7,4)); image=ax.imshow(heat.to_numpy(),aspect='auto',cmap='coolwarm',vmin=-.5,vmax=.5); ax.set_xticks(range(2),['future vol 21d','future drawdown loss 21d']); ax.set_yticks(range(len(heat)),heat.index); ax.set_title('Beta condicional de sorpresa de varianza'); fig.colorbar(image,ax=ax); plt.show()''','results'),
md("""## <b>Block 03 - Episodios de riesgo elevado</b>

> Como descripcion fija, se resumen las fechas de cada activo cuyo riesgo realizado posterior de 21 sesiones cae en su decil superior historico. Esto caracteriza episodios altos; no crea un umbral operativo ni una regla de trading.""","episodes"),
py(r'''high=pd.read_csv(RESULTS/'high_future_volatility_descriptives.csv'); display(high.round(4))
print('La persistencia diaria de la sorpresa es baja; por tanto, la informacion incremental puede ser de magnitud reciente y no una variable altamente persistente.')''','episodes-results'),
md("""## <b>Conclusion</b>

- La sorpresa compara una prediccion de varianza disponible antes del retorno con el retorno observado despues; los outcomes posteriores empiezan en la siguiente sesion.
- La asociacion con volatilidad o drawdown futuros es una relacion de riesgo condicional, no evidencia de prediccion de retornos ni de alpha.
- Los resultados se separan por activo y periodo; los horizontes se solapan y los ETFs estan correlacionados.
- Los anos 2024-2026 permanecen exploratorios y no justifican anadir una entrada a la DMN sin evaluacion posterior independiente.""","conclusion")]
nb=new_notebook(cells=cells,metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},"language_info":{"name":"python","version":"3"}});NOTEBOOK.parent.mkdir(parents=True,exist_ok=True);nbformat.write(nb,NOTEBOOK);print(NOTEBOOK)
