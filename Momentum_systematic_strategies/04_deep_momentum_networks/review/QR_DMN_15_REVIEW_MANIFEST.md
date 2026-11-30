# QR-DMN-15 — Manifest de revisión

## Alcance

- Notebook: `04_deep_momentum_networks/notebooks/08_history_diversity_factorial.ipynb`.
- Dataset previsto: `data/gold_versions/dmn_historical_2010_v1`.
- No se incluye ningún Parquet, credencial ni dataset en el paquete.
- Rama / HEAD al cierre: `main` / `65649ccdceb3fe8161a045a305383c5463432a43`.
- Entorno observado: Python 3.13.2 y PyTorch 2.12.0+cpu.

## Especificación congelada

- Condiciones A–D, XLF excluido de entrenamiento y normalización.
- Feedforward de 57 parámetros y LSTM de 489 parámetros.
- Semilla 42; 80 épocas; learning rate 0.01; coste de 5 bps por unidad de turnover; residual máximo ±0.20.
- Evaluación prevista: decisiones desde 2024-01-02 hasta 2026-11-17.

## Integridad de los datos prevista en la notebook

La notebook comprueba `FREEZE_MANIFEST.json` y los SHA-256 de `main_adjusted_close.parquet`, `main_simple_returns.parquet` y `main_log_returns.parquet` antes de utilizarlos. No consume staging, BIL ni el Gold previo.

Los tres hashes se verificaron nuevamente al cierre: `468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a`, `a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293` y `39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e`, respectivamente.

## Resultado operativo

La ejecución no persistió outputs verificables. Por ello este paquete se clasifica como `EXECUTION_OUTPUTS_UNAVAILABLE`, no como revisión científica completa. No contiene resultados, figuras ni afirmaciones cuantitativas.

## Limitación y siguiente paso

Una ejecución futura debe usar un kernel que guarde de forma comprobable el `.ipynb` ejecutado, verificar 24 ajustes terminados y exportar tablas/figuras antes de permitir interpretación económica.
