# Interest Rate Risk & Scenario Revaluation Lab

## Project Overview

Laboratorio incremental de aprendizaje activo para construir capacidades de valoración, análisis de riesgo, modelación factorial, revaluación por escenarios y calibración de modelos de tasas. Desarrolla conocimiento matemático, intuición financiera y experiencia computacional propia para responsabilidades de un **Quant Analyst Fixed Income**.

No es un sistema productivo ni una estrategia de trading. Instrumentos, parámetros y P&L se identificarán explícitamente como observados, sintéticos, experimentales o modelados.

## Learning Objectives

- Financial instrument pricing.
- Yield curve construction.
- Interest rate risk sensitivities.
- Factor modeling and hedging.
- P&L attribution.
- Credit and portfolio risk.
- Interest rate derivatives.
- Stochastic interest rate modeling.
- Model calibration and validation.

## Active Learning Methodology

Cada laboratorio sigue este ciclo: Concepto → Matemáticas → Implementación propia → Experimentación → Validación → Interpretación financiera.

El autor realiza derivaciones, implementaciones, experimentos y conclusiones. La IA actúa como tutor, revisor y auditor, pero no implementa automáticamente las soluciones. No se promueve código a src/ antes de comprenderlo y validarlo en su laboratorio correspondiente.

### Shared ingestion infrastructure

Lab 00 es una excepción limitada: la capa src/ingest/ centraliza adquisición explícita y lectura offline de datos para que los Labs 01–07 se concentren en trabajo científico propio. Esta infraestructura no implementa pricing, construcción de curvas, sensibilidades, optimización ni modelos; sus snapshots RAW y manifiestos conservan procedencia y reproducibilidad.

## Incremental Research Roadmap

| Lab | Objetivo y problema financiero | Matemáticas y experimentos | Entregable y aceptación | Dependencia y limitaciones |
|---|---|---|---|---|
| **Lab 01 — Curve Construction & Pricing** | Transformar observaciones de tasas en una curva de descuento consistente para valorar bonos fijos. | Curvas par, spot y forward; bootstrapping, factores de descuento, interpolación, capitalización, YTM y repricing; malla semestral simplificada. | Curva de descuento y pricer básico; supuestos documentados, repricing y pruebas cero cupón/par. | Inicia el programa. Las convenciones, datos e interpolación limitan el resultado. |
| **Lab 02 — Interest Rate Sensitivities** | Medir cambios de valor y comparar bullet/barbell con igual valor y duración. | Duración, Yield DV01, Curve DV01, convexidad, Key Rate DV01, diferencias finitas y full revaluation. | Motor de sensibilidades y error de aproximación; bumps, signo, unidades y tolerancias definidos. | Requiere Lab 01. Depende de curva, bump e interpolación. |
| **Lab 03 — Factor Risk & Hedging** | Representar cambios de curva y coberturas con riesgo residual explícito. | Cambios históricos, covarianza, PCA, nivel/pendiente/curvatura, estabilidad, neutralidad DV01, nodos y factores; validación sin look-ahead. | Representación factorial y metodología de cobertura; comparación DV01, KRD, PCA y full revaluation. | Requiere Lab 02. Factores históricos no son necesariamente estables. |
| **Lab 04 — P&L Attribution** | Reconciliar carry, roll-down, devengo y movimientos de curva sin doble contabilización. | Precio limpio/sucio, day-count, calendario, flujos, carry, roll-down y revaluación. | Motor de atribución con reconciliación bajo supuestos declarados. | Requiere Labs 01–02. P&L modelado no equivale a P&L negociado. |
| **Lab 05 — Credit & Portfolio Risk** | Evaluar tasas y crédito a nivel de instrumento y portafolio. | Spread duration, CS01, Duration-Times-Spread, escenarios conjuntos, stress IG/HY, CVaR y contribuciones. | Matriz de P&L por escenario/instrumento y análisis de portafolio. | Requiere Labs 02–04. Tasas, crédito y liquidez son factores diferentes. |
| **Lab 06 — Interest Rate Swaps** | Valorar swaps fixed-for-floating bajo supuestos controlados. | Piernas fija/flotante, descuento/proyección, fair swap rate, DV01 y nodos; extensión multicurva; validación con QuantLib bajo convenciones equivalentes. | Pricer de swaps y validación numérica. | Requiere Labs 01–03. Curva única inicial es didáctica, no infraestructura de mercado. |
| **Lab 07 — Interest Rate Model Calibration** | Modelar opcionalidad, dinámica y riesgo de modelo de tasas. | Hull–White de un factor, medidas física/neutral, curva inicial, parámetros, duración/convexidad efectivas y sensibilidad. | Laboratorio de modelación estocástica, opcionalidad y calibración. | Requiere Labs 01–06. Sin cotizaciones apropiadas, parámetros son experimentales, no calibrados al mercado. |

## Data Sources & Research Integrity

Fuentes previstas y sujetas a verificación de esquema, cobertura, unidades y convenciones:

1. **ThetaData Interest Rates**: tasas Treasury y SOFR adquiribles mediante el SDK de Python (autenticación HTTPS y consulta gRPC, sin Theta Terminal). Cada custodia local conserva el DataFrame decodificado por el SDK en `data/raw/` y un manifiesto versionable con parámetros, hash y esquema; no se afirma conservar el payload binario gRPC original.
2. **Federal Reserve Gürkaynak–Sack–Wright**: referencia histórica ya presente para curvas cero cupón estimadas.
3. **FRED u otras fuentes verificadas**: posibles proxies de spreads crediticios.
4. **Cotizaciones OIS, swaps y swaptions**: necesarias para extensiones concretas de valoración y calibración.

Se distinguirán observaciones reales, curvas construidas o estimadas, instrumentos sintéticos, parámetros experimentales, P&L modelado y P&L efectivamente negociado. No se afirmará disponibilidad o adquisición de datos no verificados.

Las tasas Treasury par no son tasas spot. SOFR overnight y Treasury yields no constituyen por sí solos una curva OIS calibrada. Sin cotizaciones adecuadas de opcionalidad, los parámetros de Hull–White no se describirán como calibrados al mercado. Se preservan controles de procedencia, fecha, hash, unidades, metodología y reproducibilidad.

## Repository Structure

    notebooks/
    ├── 01_Bond_Pricing_and_Yield_Curves.ipynb  # antecedente histórico preservado
    └── labs/
        ├── 00_Market_Data_Acquisition.ipynb  # infraestructura transversal
        └── 01_Curve_Construction_and_Pricing.ipynb  # guía vacía para implementación manual
    data/
    ├── raw/          # datos locales ignorados por Git
    └── manifests/    # procedencia versionable
    fuentes/
    └── Interest_Rate_Risk_Scenario_Revaluation_Lab_Charter_v0.1.md
    src/
    └── ingest/       # adquisición explícita y lectores offline compartidos

La notebook histórica de bond pricing permanece intacta como antecedente. El Research Charter v0.1 se conserva como documento histórico del alcance inicial; este README define el roadmap vigente.

## Project Status

- Research foundation: **EXISTING**.
- Previous bond pricing notebook: **PRESERVED**.
- Lab 01: **READY TO START / NOT IMPLEMENTED**.
- Labs 02–07: **PLANNED**.
- Scientific implementation: **NOT STARTED**.

## Definition of Done

Un laboratorio concluye únicamente cuando el autor comprende el problema financiero; documenta ecuaciones y supuestos; produce una implementación propia reproducible; demuestra consistencia matemática; realiza experimentos relevantes; interpreta resultados financiera y económicamente; documenta errores, supuestos y limitaciones; y deja entregables reutilizables para el siguiente laboratorio.
