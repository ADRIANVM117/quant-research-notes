# Interest Rate Risk & Scenario Revaluation Lab

**Estado:** `RESEARCH SETUP / NOT IMPLEMENTED`

## Pregunta central

¿En qué medida el DV01 agregado, el Key Rate DV01 y la revaluación completa explican el P&L teórico de un portafolio de bonos ante movimientos paralelos y no paralelos de una curva de tasas?

El laboratorio estudiará bonos bullet sintéticos y curvas nominales Treasury de EE. UU. con convenciones de valoración explícitas. Las sensibilidades serán aproximaciones diagnósticas; la revaluación completa será la referencia para contrastarlas.

## Relación con el Quant Desk

Este laboratorio es una pieza de investigación independiente que puede alimentar un Quant Desk: transforma escenarios de curva en cambios de valor, riesgo marginal y diagnósticos de portafolio. No genera recomendaciones de trading ni usa precios ejecutables; sus resultados son P&L y medidas de riesgo teóricos bajo supuestos documentados.

## Notebooks planificadas

1. `01_Bond_Pricing_and_Yield_Curves` — contrato de datos de curva, factores de descuento y valoración de bonos.
2. `02_DV01_Convexity_and_Key_Rate_Risk` — DV01, convexidad y sensibilidades por nodo.
3. `03_Curve_Shocks_and_Portfolio_Revaluation` — shocks paralelos/no paralelos, revaluación y diagnóstico de aproximaciones.

Las notebooks todavía no se han creado. La lógica reutilizable se incorporará gradualmente en `src/` solo cuando exista código común real.

## Datos y reproducibilidad

- Los datos descargados, datos RAW privados, archivos Parquet generados, resultados de calidad, series derivadas y temporales se ignoran en Git.
- `data/manifests/` puede contener manifiestos versionables de procedencia: fuente, identificador de serie, fecha/hora de obtención, unidades, metodología, versión y hash cuando exista una descarga real.
- No se inventarán fechas de descarga, hashes, curvas procesadas ni resultados experimentales.
- Cada notebook deberá declarar convenciones de curva, interpolación, compounding, fechas de flujos y tratamiento de precio limpio/sucio antes de producir resultados.

## Estructura inicial

```text
notebooks/       # análisis reproducibles; aún vacío
src/             # funciones reutilizables cuando sean necesarias
data/manifests/  # procedencia versionable; aún vacío
fuentes/         # documentos de alcance y referencias
```

El alcance, instrumentos sintéticos, convenciones, escenarios, controles de calidad y gates de investigación están definidos en [Research Charter v0.1](fuentes/Interest_Rate_Risk_Scenario_Revaluation_Lab_Charter_v0.1.md).
