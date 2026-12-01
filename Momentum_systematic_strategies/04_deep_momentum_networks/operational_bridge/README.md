# DMN Operational Bridge

Esta línea convierte políticas congeladas de Deep Momentum Networks en
procesos operativos auditables. No modifica los 22 laboratorios científicos,
no reentrena modelos y no declara alpha confirmado.

## OP-01 — Executable Replay

`OP-01` reproduce las señales históricas de XLF con fills simulados en la
apertura de la siguiente sesión. Las características usan `adjusted_close`; el
ledger usa únicamente OHLC no ajustado, dividendos y splits de Gold.

```powershell
python run_op01.py
```

El resultado se guarda en `results/op_01_executable_replay/` y el paquete de
revisión en `review/op_01_executable_replay/`. La apertura oficial diaria es
un escenario de replay, no un fill garantizado; los 5 bps y la comisión USD 0
son supuestos de investigación, no tarifas verificadas de IBKR.

## OP-02 — Daily Shadow Runner

`OP-02` no descarga datos, no contacta IBKR y no transmite órdenes. Acepta un
snapshot local de XLF ya marcado como final por un proveedor externo. Valida su
hash, timestamps de disponibilidad, OHLC, `adjusted_close` y eventos antes de
calcular las cuatro políticas congeladas: LSTM 101, LSTM 42, Constant y TSMOM.
El contrato declarativo es `config/op02_eod_snapshot_schema.json`: el snapshot
incluye historial ordenado de al menos 189 sesiones, identificador/versionado
del proveedor y las horas con zona horaria de recepción y finalización.

La señal generada tras el cierre de `t` queda `PENDING`; sólo puede rellenarse
al `open` observado de la siguiente sesión. El ledger SQLite es transaccional,
usa acciones enteras, efectivo no negativo y evita duplicar señales, fills,
dividendos o costes al reanudar una ejecución.

Generar la evidencia de revisión desde esta carpeta:

```powershell
python run_op02.py
```

Procesar una sesión nueva —requiere un snapshot local con esquema
`op02_eod_snapshot_v1`; sin `--fixture` rechaza fechas históricas anteriores al
corte prospectivo congelado:

```powershell
python run_shadow.py process --snapshot ruta/al/snapshot.json
```

Consultar estado y señales pendientes:

```powershell
python run_shadow.py status
python run_shadow.py signals
```

Suspender manualmente y reanudar después de revisión humana:

```powershell
python run_shadow.py halt
python run_shadow.py resume
```

La recuperación consiste en conservar el mismo `results/op_02_daily_shadow/shadow.sqlite`, corregir o aportar el snapshot final faltante y revisar `audit_events` antes de `resume`. Si falta la apertura necesaria para un fill pendiente, el proceso entra en `HALTED`: nunca fabrica un precio o una operación.

El modo actual es `LOCAL_EOD_ADAPTER_ONLY`. Shadow mode prospectivo real sigue
bloqueado hasta disponer de una fuente EOD final autorizada, con calendario,
timestamps de disponibilidad, correcciones versionadas y un protocolo de
reconciliación. El futuro paso a IBKR Paper requerirá además una especificación
de órdenes, controles de riesgo, precios de ejecución y conciliación
independiente de efectivo y posiciones.
