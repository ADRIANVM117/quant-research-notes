# DMN Operational Bridge 02 — Daily Shadow Runner

## Dictamen de readiness

| Área | Estado | Evidencia / bloqueo |
|---|---|---|
| Inferencia congelada | PASS | Paridad en tres fechas históricas y artefactos SHA-256 |
| Datos EOD locales finales | PASS | Contrato estricto de snapshot, timestamps y hash |
| Fuente prospectiva de datos | BLOCKED | No hay proveedor operativo autorizado/configurado |
| Ledger append-only e idempotente | PASS | SQLite transaccional, claves únicas y prueba de reinicio |
| Fill de apertura siguiente | PASS | Señal pendiente; sólo se rellena con apertura observada posterior |
| Eventos corporativos | PARTIAL | Crédito de dividendo en ex-date; fecha de pago no está disponible |
| Riesgo long/cash | PASS | Pesos 0–1, efectivo y acciones no negativos, sizing entero |
| Broker / IBKR Paper | BLOCKED | No existe conexión, contrato de órdenes ni reconciliación de cuenta |

El modo configurado es `LOCAL_EOD_ADAPTER_ONLY`. No hay shadow mode prospectivo activo: los fixtures históricos sirven sólo para probar cronología y persistencia.

## Primeras revisiones prospectivas

- Tras 20 sesiones válidas: calidad/frescura de snapshots, señales pendientes, fills y conciliación del ledger.
- Tras 60 sesiones válidas: las mismas comprobaciones operativas; no es evidencia suficiente de alpha.

## Bloqueos mínimos antes de IBKR Paper

1. Fuente EOD final con contrato de disponibilidad, calendario y correcciones versionadas.
2. Protocolo de control de cambios para sustituir el checkpoint 2026 después de su horizonte autorizado.
3. Especificación de órdenes, precios de ejecución, costes y reconciliación independiente de posiciones/cash.
4. Límites operativos, alertas y procedimiento de recuperación revisados manualmente.
