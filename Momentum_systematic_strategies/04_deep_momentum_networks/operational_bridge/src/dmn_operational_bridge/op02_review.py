"""Produce auditable OP-02 readiness evidence without starting shadow mode."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd
import polars as pl

from .artifacts import read_config, repo_root, resolve_sources, sha256, verify_frozen_panel
from .inference import infer_controls, infer_lstm
from .shadow import checkpoint_path, validate_constant


def atomic_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, float_format="%.12g")
    os.replace(temporary, path)


def build(config_path: Path) -> Path:
    config_path = config_path.resolve()
    root = repo_root(config_path)
    config = read_config(config_path)
    sources = resolve_sources(root, config)
    result = root / config["result_path"]
    if result.exists():
        allowed = {"test_execution.txt"}
        existing = {item.name for item in result.iterdir()}
        if not existing.issubset(allowed):
            raise FileExistsError(f"Refusing to overwrite OP-02 review evidence: {result}")
    else:
        result.mkdir(parents=True)
    panel = verify_frozen_panel(sources["frozen_panel"])
    validate_constant(config, root)
    prices = pd.DataFrame(pl.read_parquet(sources["frozen_panel"] / "main_adjusted_close.parquet").to_dicts())
    prices["session_date"] = pd.to_datetime(prices.session_date)
    prices = prices.set_index("session_date")
    targets = pd.read_csv(sources["frozen_targets"], parse_dates=["decision_date"])
    rows = []
    for cycle in (2024, 2025, 2026):
        bridge = targets.is_bridge.astype(str).str.lower().eq("true")
        original = targets.loc[(targets.policy == "LSTM_101") & (targets.cycle == cycle) & ~bridge].iloc[80]
        checkpoint, relative = checkpoint_path(root, config, "LSTM_101")
        # The frozen 2026 deployment checkpoint is intentionally used only for
        # the final-cycle prospective policy. Historical parity uses each
        # original annual checkpoint solely as a parity test.
        if cycle != 2026:
            checkpoint = root / f"Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run/checkpoints/lstm_cronologica_cycle_{cycle}_seed_101.pt"
            relative = checkpoint.relative_to(root).as_posix()
        signal = infer_lstm("LSTM_101", prices.loc[:original.decision_date, "XLF"], checkpoint, relative)
        controls = {item.policy: item for item in infer_controls(prices.loc[:original.decision_date, "XLF"], float(config["models"]["Constant"]["constant_adjustment"]))}
        tsmom = targets.loc[(targets.policy == "TSMOM") & (targets.decision_date == original.decision_date)].iloc[0]
        rows.extend([
            {"cycle": cycle, "policy": "LSTM_101", "signal_date": original.decision_date.date().isoformat(), "expected_target": float(original.position), "observed_target": signal.target_weight, "absolute_difference": abs(float(original.position) - signal.target_weight), "passed": abs(float(original.position) - signal.target_weight) <= 1e-6},
            {"cycle": cycle, "policy": "TSMOM", "signal_date": original.decision_date.date().isoformat(), "expected_target": float(tsmom.position), "observed_target": controls["TSMOM"].target_weight, "absolute_difference": abs(float(tsmom.position) - controls["TSMOM"].target_weight), "passed": abs(float(tsmom.position) - controls["TSMOM"].target_weight) <= 1e-6},
        ])
    golden_checkpoint, golden_relative = checkpoint_path(root, config, "LSTM_101")
    golden = infer_lstm("LSTM_101", prices.loc[:"2026-11-27", "XLF"], golden_checkpoint, golden_relative)
    rows.append({"cycle": 2026, "policy": "LSTM_101_golden", "signal_date": "2026-11-27", "expected_target": .777701464378392,
                 "observed_target": golden.target_weight, "absolute_difference": abs(golden.target_weight - .777701464378392),
                 "passed": abs(golden.target_weight - .777701464378392) <= 1e-6})
    parity = pd.DataFrame(rows)
    if not parity.passed.all():
        raise ValueError("Frozen-policy parity failed")
    atomic_csv(parity, result / "parity_checks.csv")
    artifacts = []
    for policy in ("LSTM_101", "LSTM_42"):
        checkpoint, relative = checkpoint_path(root, config, policy)
        artifacts.append({"policy": policy, "relative_path": relative, "sha256": sha256(checkpoint), "cycle": 2026, "frozen_until": "2025-12-31"})
    atomic_csv(pd.DataFrame(artifacts), result / "deployment_artifacts.csv")
    readiness = """# DMN Operational Bridge 02 — Daily Shadow Runner\n\n## Dictamen de readiness\n\n| Área | Estado | Evidencia / bloqueo |\n|---|---|---|\n| Inferencia congelada | PASS | Paridad en tres fechas históricas y artefactos SHA-256 |\n| Datos EOD locales finales | PASS | Contrato estricto de snapshot, timestamps y hash |\n| Fuente prospectiva de datos | BLOCKED | No hay proveedor operativo autorizado/configurado |\n| Ledger append-only e idempotente | PASS | SQLite transaccional, claves únicas y prueba de reinicio |\n| Fill de apertura siguiente | PASS | Señal pendiente; sólo se rellena con apertura observada posterior |\n| Eventos corporativos | PARTIAL | Crédito de dividendo en ex-date; fecha de pago no está disponible |\n| Riesgo long/cash | PASS | Pesos 0–1, efectivo y acciones no negativos, sizing entero |\n| Broker / IBKR Paper | BLOCKED | No existe conexión, contrato de órdenes ni reconciliación de cuenta |\n\nEl modo configurado es `LOCAL_EOD_ADAPTER_ONLY`. No hay shadow mode prospectivo activo: los fixtures históricos sirven sólo para probar cronología y persistencia.\n\n## Primeras revisiones prospectivas\n\n- Tras 20 sesiones válidas: calidad/frescura de snapshots, señales pendientes, fills y conciliación del ledger.\n- Tras 60 sesiones válidas: las mismas comprobaciones operativas; no es evidencia suficiente de alpha.\n\n## Bloqueos mínimos antes de IBKR Paper\n\n1. Fuente EOD final con contrato de disponibilidad, calendario y correcciones versionadas.\n2. Protocolo de control de cambios para sustituir el checkpoint 2026 después de su horizonte autorizado.\n3. Especificación de órdenes, precios de ejecución, costes y reconciliación independiente de posiciones/cash.\n4. Límites operativos, alertas y procedimiento de recuperación revisados manualmente.\n"""
    atomic_text(result / "READINESS.md", readiness)
    manifest = {"operation": config["operation"], "mode": config["mode"], "prospective_start_after": config["prospective_start_after"],
                "python": sys.version, "panel": panel, "artifact_files": {}}
    for file in sorted(result.iterdir()):
        if file.is_file():
            manifest["artifact_files"][file.name] = sha256(file)
    atomic_text(result / "artifact_manifest.json", json.dumps(manifest, indent=2) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/op_02_daily_shadow.json"))
    args = parser.parse_args()
    print(build(args.config))


if __name__ == "__main__":
    main()
