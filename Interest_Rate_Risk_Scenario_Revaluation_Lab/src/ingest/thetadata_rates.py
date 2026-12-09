"""Adquisición explícita y lectura offline de snapshots de tasas ThetaData.

El SDK de ThetaData autentica por HTTPS y consulta datos por gRPC; no requiere
Theta Terminal. Un snapshot ``raw`` aquí es el DataFrame *decodificado* que el
SDK devuelve y que se conserva sin transformaciones en Parquet. El SDK no
expone el payload binario gRPC original, por lo que este laboratorio no afirma
custodiar dicho payload de transporte.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from thetadata import ThetaClient


# Once Treasury series plus SOFR: twelve provider symbols in total.
THETADATA_RATE_SYMBOLS = (
    "TREASURY_M1", "TREASURY_M3", "TREASURY_M6", "TREASURY_Y1",
    "TREASURY_Y2", "TREASURY_Y3", "TREASURY_Y5", "TREASURY_Y7",
    "TREASURY_Y10", "TREASURY_Y20", "TREASURY_Y30", "SOFR",
)


def _coerce_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(value, "%Y-%m-%d").date()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def acquire_thetadata_eod_snapshot(
    symbol: str,
    start_date: str | date,
    end_date: str | date,
    raw_directory: Path,
    manifest_directory: Path,
    *,
    dotenv_path: Path | None = None,
    client: ThetaClient | None = None,
) -> dict[str, Any]:
    """Consulta una serie EOD y custodia su DataFrame SDK sin sobrescribir.

    ``dotenv_path`` apunta opcionalmente al archivo local de autenticación. No
    se leen, imprimen ni guardan credenciales en el snapshot o manifiesto.
    Pasar ``client`` permite reutilizar una única sesión autenticada al adquirir
    varias series.
    """

    if symbol not in THETADATA_RATE_SYMBOLS:
        raise ValueError(f"Símbolo no permitido: {symbol}")
    start = _coerce_date(start_date)
    end = _coerce_date(end_date)
    if start > end:
        raise ValueError("start_date debe ser anterior o igual a end_date.")

    active_client = client or ThetaClient(dataframe_type="pandas", dotenv_path=dotenv_path)
    frame = active_client.interest_rate_history_eod(symbol=symbol, start_date=start, end_date=end)
    if not isinstance(frame, pd.DataFrame):
        frame = pd.DataFrame(frame)
    required_columns = {"created", "rate"}
    if not required_columns.issubset(frame.columns):
        raise ValueError(f"Esquema ThetaData inesperado: {list(frame.columns)}")

    retrieved_at = datetime.now(timezone.utc)
    snapshot_id = f"thetadata_sdk_eod_{symbol}_{start}_{end}_{retrieved_at.strftime('%Y%m%dT%H%M%SZ')}"
    raw_directory.mkdir(parents=True, exist_ok=True)
    manifest_directory.mkdir(parents=True, exist_ok=True)
    raw_path = raw_directory / f"{snapshot_id}.parquet"
    manifest_path = manifest_directory / f"{snapshot_id}.json"
    if raw_path.exists() or manifest_path.exists():
        raise FileExistsError(f"Snapshot existente: {snapshot_id}")

    # Decoded response as received from the SDK; no economic transformation.
    frame.to_parquet(raw_path, index=False)
    manifest = {
        "snapshot_id": snapshot_id,
        "source": "ThetaData Python SDK interest_rate_history_eod",
        "transport": "SDK authentication over HTTPS; data request over gRPC",
        "raw_definition": "DataFrame decoded by the SDK, preserved as Parquet; not the original binary gRPC payload.",
        "parameters": {"symbol": symbol, "start_date": start.isoformat(), "end_date": end.isoformat()},
        "retrieved_at_utc": retrieved_at.isoformat(),
        "raw_file": str(raw_path),
        "bytes": raw_path.stat().st_size,
        "sha256": _sha256(raw_path),
        "rows": len(frame),
        "columns": list(frame.columns),
        "rate_unit_from_provider": "percent (1.25 means 1.25%)",
    }
    with manifest_path.open("x", encoding="utf-8") as manifest_file:
        json.dump(manifest, manifest_file, ensure_ascii=False, indent=2, sort_keys=True)
    return {"raw_path": raw_path, "manifest_path": manifest_path, **manifest}


def read_thetadata_sdk_snapshot(path: Path) -> pd.DataFrame:
    """Lee localmente un snapshot Parquet custodiado, sin red ni credenciales."""

    frame = pd.read_parquet(path)
    if not {"created", "rate"}.issubset(frame.columns):
        raise ValueError(f"Esquema local ThetaData inesperado: {list(frame.columns)}")
    return frame


def normalize_thetadata_rows(
    rows: Iterable[dict[str, Any]],
    *,
    original_symbol: str,
    snapshot_id: str,
    rate_type: str,
    compounding_convention: str,
    maturity_years: float | None,
) -> list[dict[str, Any]]:
    """Normaliza el esquema oficial ``created``/``rate`` de ThetaData.

    ThetaData publica ``rate`` en porcentaje; este contrato lo convierte a
    decimal y mantiene la unidad original documentada en el manifiesto.
    """

    normalized: list[dict[str, Any]] = []
    for row in rows:
        if "created" not in row or "rate" not in row:
            raise ValueError("El snapshot no contiene las columnas created y rate.")
        observation_date = _coerce_date(str(row["created"]).split("T", 1)[0]).isoformat()
        rate_percent = float(row["rate"])
        if not math.isfinite(rate_percent):
            raise ValueError("La tasa contiene un valor no finito.")
        normalized.append({
            "observation_date": observation_date,
            "original_symbol": original_symbol,
            "maturity_years": maturity_years,
            "rate_decimal": rate_percent / 100.0,
            "rate_type": rate_type,
            "compounding_convention": compounding_convention,
            "source": "ThetaData",
            "snapshot_id": snapshot_id,
        })
    keys = {(row["observation_date"], row["original_symbol"]) for row in normalized}
    if len(keys) != len(normalized):
        raise ValueError("El snapshot contiene fechas duplicadas para el símbolo.")
    return normalized
