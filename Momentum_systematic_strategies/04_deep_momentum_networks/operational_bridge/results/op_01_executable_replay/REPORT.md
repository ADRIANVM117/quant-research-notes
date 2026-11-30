# DMN Operational Bridge 01 — Executable Replay

## Alcance

Replay causal de pesos congelados de TSMOM, Constant, LSTM 42 y LSTM 101. La señal se toma tras el cierre de `signal_date` y la orden se rellena al `open` observado de la siguiente sesión (`return_date`). Es un escenario de precios oficiales de apertura: no representa fills garantizados ni una cuenta IBKR.

## Integridad

- Panel: `dmn_historical_2010_v1`; hashes verificados de sus tres matrices.
- Trayectorias LSTM conciliadas con Laboratorio 20: 1446 filas; diferencia máxima de posición `0`.
- Prueba dorada 2026-11-27: baseline `0.579302`, ajuste `0.198399`, target `0.777701`.
- Gold XLF vs panel congelado: 2233 sesiones comunes; ratio de adjusted close mediano `1`.

## Métricas

| compound_return | cagr | annualized_volatility | sharpe_zero_rf | max_drawdown | mean_exposure | turnover_notional_over_initial | total_transaction_cost | final_nav | n_return_sessions | policy | execution_reference | operations | total_dividend_cash |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.229145 | 0.074408 | 0.130292 | 0.617137 | -0.155734 | 0.807169 | 30.110921 | 150.554606 | 12291.447770 | 723 | Constant | fractional_events | 436 | 376.016924 |
| 0.191442 | 0.062827 | 0.129967 | 0.534786 | -0.169699 | 0.807169 | 29.428737 | 147.143687 | 11914.423735 | 723 | Constant | fractional_no_events | 431 | 0.000000 |
| 0.227426 | 0.073885 | 0.130016 | 0.614419 | -0.156051 | 0.805028 | 30.067746 | 150.338730 | 12274.263970 | 723 | Constant | integer_events | 357 | 374.482700 |
| 0.255339 | 0.082318 | 0.129406 | 0.677247 | -0.137415 | 0.807122 | 24.804658 | 124.023288 | 12553.388276 | 723 | Constant | research_close_to_close_fractional | 349 | 0.000000 |
| 0.292499 | 0.093356 | 0.134220 | 0.733541 | -0.136492 | 0.837060 | 31.276437 | 156.382185 | 12924.986518 | 723 | LSTM_101 | fractional_events | 355 | 406.871090 |
| 0.250651 | 0.080910 | 0.133876 | 0.649367 | -0.140973 | 0.837060 | 30.539218 | 152.696089 | 12506.507112 | 723 | LSTM_101 | fractional_no_events | 350 | 0.000000 |
| 0.291117 | 0.092950 | 0.133866 | 0.732341 | -0.136433 | 0.834783 | 31.202216 | 156.011080 | 12911.169720 | 723 | LSTM_101 | integer_events | 300 | 405.520800 |
| 0.310819 | 0.098723 | 0.133079 | 0.775510 | -0.131962 | 0.837012 | 24.883912 | 124.419565 | 13108.185624 | 723 | LSTM_101 | research_close_to_close_fractional | 349 | 0.000000 |
| 0.276596 | 0.088658 | 0.132798 | 0.707475 | -0.142136 | 0.819008 | 31.904819 | 159.524096 | 12765.957012 | 723 | LSTM_42 | fractional_events | 452 | 398.436360 |
| 0.235937 | 0.076469 | 0.132462 | 0.623736 | -0.152508 | 0.819008 | 31.213266 | 156.066332 | 12359.369646 | 723 | LSTM_42 | fractional_no_events | 447 | 0.000000 |
| 0.276034 | 0.088491 | 0.132466 | 0.707753 | -0.141712 | 0.816782 | 31.884923 | 159.424618 | 12760.344383 | 723 | LSTM_42 | integer_events | 391 | 397.364000 |
| 0.301989 | 0.096142 | 0.131703 | 0.764348 | -0.131086 | 0.818954 | 25.935170 | 129.675857 | 13019.892091 | 723 | LSTM_42 | research_close_to_close_fractional | 446 | 0.000000 |
| 0.188757 | 0.061993 | 0.118245 | 0.568800 | -0.165979 | 0.725837 | 35.434235 | 177.171173 | 11887.574594 | 723 | TSMOM | fractional_events | 516 | 329.845074 |
| 0.156164 | 0.051772 | 0.117934 | 0.487809 | -0.177781 | 0.725837 | 34.727229 | 173.636147 | 11561.641620 | 723 | TSMOM | fractional_no_events | 514 | 0.000000 |
| 0.188926 | 0.062046 | 0.117937 | 0.570396 | -0.165402 | 0.723966 | 35.366625 | 176.833127 | 11889.263872 | 723 | TSMOM | integer_events | 497 | 329.012000 |
| 0.212144 | 0.069215 | 0.117370 | 0.630001 | -0.145544 | 0.725835 | 29.877404 | 149.387020 | 12121.440364 | 723 | TSMOM | research_close_to_close_fractional | 513 | 0.000000 |

## Conciliación de retorno compuesto

La referencia científica usa retornos de cierre ajustados, mientras que el ledger usa OHLC no ajustado. Por ello `execution_and_price_basis_delta` no se interpreta como timing puro.

| policy | research_close_to_close_compound | next_open_fractional_events_compound | next_open_integer_events_compound | execution_and_price_basis_delta | integer_rounding_delta | corporate_events_delta_vs_no_events | combined_delta_integer_vs_research | reconciliation_residual |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Constant | 0.255339 | 0.229145 | 0.227426 | -0.063896 | -0.001718 | 0.037702 | -0.027912 | 0.000000 |
| LSTM_101 | 0.310819 | 0.292499 | 0.291117 | -0.060168 | -0.001382 | 0.041848 | -0.019702 | 0.000000 |
| LSTM_42 | 0.301989 | 0.276596 | 0.276034 | -0.066052 | -0.000561 | 0.040659 | -0.025955 | 0.000000 |
| TSMOM | 0.212144 | 0.188757 | 0.188926 | -0.055980 | 0.000169 | 0.032593 | -0.023218 | 0.000000 |

## Convenciones y límites

- `research_close_to_close_fractional` reproduce la contabilidad idealizada de retornos de los laboratorios.
- `fractional_events` cambia sólo la convención de ejecución a apertura siguiente y acredita dividendos en fecha ex-dividendo a las acciones mantenidas antes de la apertura. Gold no contiene fecha de pago, por lo que es una aproximación explícita.
- `integer_events` es el escenario operativo principal: USD 10,000, acciones enteras, efectivo no negativo y sin margen.
- La fricción de 5.0 bps es el supuesto de investigación heredado; la comisión es USD 0.00. No son costes verificados de IBKR.

## Readiness

| Área | Estado | Evidencia / bloqueo restante |
|---|---|---|
| Artefactos, configuración y señal congelada | PASS | hashes, pesos y prueba dorada verificados |
| Cronología señal → fill | PASS | orden al siguiente open; el tramo close→open queda en la posición previa |
| Ledger cash/shares y redondeo | PASS | pruebas unitarias y conciliación por sesión |
| Eventos corporativos | PARTIAL | dividendos acreditados en ex-date; falta fecha de pago/settlement de broker |
| Fills y costes de mercado | PARTIAL | sólo OHLC; faltan spread, liquidez, órdenes y slippage medido |
| Riesgo, broker, reconciliación de cuenta | BLOCKED | aún no hay shadow ledger diario, datos broker ni integración de órdenes |

Para shadow mode faltan como mínimo un corte EOD versionado de datos, una inferencia diaria que use el checkpoint vigente, un ledger persistente idempotente, límites de riesgo y reconciliación con posiciones/cash de paper. No se declara alpha ni viabilidad operativa a partir de este replay histórico.

Estado de comprobaciones: **PASS**.
