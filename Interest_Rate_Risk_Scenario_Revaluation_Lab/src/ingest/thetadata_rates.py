"""Adquisición explícita y lectura offline de snapshots de tasas ThetaData."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import requests


THETADATA_EOD_URL = "http://127.0.0.1:25503/v3/interest_rate/history/eod"
THETADATA_RATE_SYMBOLS = (
    "TREASURY_M1",
    "TREASURY_M3",
    "TREASURY_M6",
    "TREASURY_Y1",
    "TREASURY_Y2",
    "TREASURY_Y3",
    "TREASURY_Y5",
    "TREASURY_Y7",
    "TREASURY_Y10",
    "TREASURY_Y20",
    "TREASURY_Y30",
    "SOFR",
)


def _validate_iso_date(value: str) -> None:
    datetime.strptime(value, "%Y-%m-%d")


def acquire_thetadata_eod_snapshot(
    symbol: str,
    start_date: str,
    end_date: str,
    raw_directory: Path,
    manifest_directory: Path,
    *,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """Descarga una respuesta CSV solo cuando se invoca explícitamente.

    No se ejecuta en imports ni durante la lectura offline. Guarda RAW y
    manifiesto sin sobrescribir snapshots existentes.
    """

    if symbol not in THETADATA_RATE_SYMBOLS:
        raise ValueError(f"Símbolo no permitido: {symbol}")
    _validate_iso_date(start_date)
    _validate_iso_date(end_date)
    if start_date > end_date:
        raise ValueError("start_date debe ser anterior o igual a end_date.")

    params = {
        "symbol": symbol,
        "start_date": start_date,
        "end_date": end_date,
        "format": "csv",
    }
    response = requests.get(THETADATA_EOD_URL, params=params, timeout=timeout_seconds)
    response.raise_for_status()

    retrieved_at = datetime.now(timezone.utc)
    snapshot_id = (
        f"thetadata_eod_{symbol}_{start_date}_{end_date}_"
        f"{retrieved_at.strftime('%Y%m%dT%H%M%SZ')}"
    )
    raw_directory.mkdir(parents=True, exist_ok=True)
    manifest_directory.mkdir(parents=True, exist_ok=True)
    raw_path = raw_directory / f"{snapshot_id}.csv"
    manifest_path = manifest_directory / f"{snapshot_id}.json"

    with raw_path.open("xb") as raw_file:
        raw_file.write(response.content)

    sha256 = hashlib.sha256(response.content).hexdigest()
    manifest = {
        "snapshot_id": snapshot_id,
        "source": "ThetaData interest_rate/history/eod",
        "url": THETADATA_EOD_URL,
        "parameters": params,
        "retrieved_at_utc": retrieved_at.isoformat(),
        "raw_file": str(raw_path),
        "bytes": len(response.content),
        "sha256": sha256,
        "content_type": response.headers.get("Content-Type"),
    }
    with manifest_path.open("x", encoding="utf-8") as manifest_file:
        json.dump(manifest, manifest_file, indent=2, sort_keys=True)

    return {"raw_path": raw_path, "manifest_path": manifest_path, **manifest}


def read_thetadata_csv_snapshot(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Lee un snapshot local sin realizar consultas de red."""

    with path.open("r", encoding="utf-8-sig", newline="") as snapshot_file:
        reader = csv.DictReader(snapshot_file)
        if not reader.fieldnames:
            raise ValueError("El snapshot no contiene encabezados CSV.")
        return list(reader.fieldnames), list(reader)


def normalize_thetadata_rows(
    rows: Iterable[dict[str, str]],
    *,
    date_column: str,
    rate_column: str,
    original_symbol: str,
    snapshot_id: str,
    rate_type: str,
    compounding_convention: str,
    maturity_years: float | None,
    rates_are_percent: bool,
) -> list[dict[str, Any]]:
    """Normaliza filas con un mapeo de esquema explícito y verificable.

    El mapeo se deja a cargo del autor hasta observar el esquema real del
    endpoint. No supone nombres de columnas ni rellena faltantes.
    """

    normalized: list[dict[str, Any]] = []
    for row in rows:
        if date_column not in row or rate_column not in row:
            raise ValueError("Las columnas declaradas no existen en el snapshot.")
        observation_date = row[date_column].strip()
        datetime.strptime(observation_date, "%Y-%m-%d")
        raw_rate = row[rate_column].strip()
        if raw_rate == "":
            continue
        rate_value = float(raw_rate)
        if not math.isfinite(rate_value):
            raise ValueError("La tasa contiene un valor no finito.")
        rate_decimal = rate_value / 100.0 if rates_are_percent else rate_value
        normalized.append(
            {
                "observation_date": observation_date,
                "original_symbol": original_symbol,
                "maturity_years": maturity_years,
                "rate_decimal": rate_decimal,
                "rate_type": rate_type,
                "compounding_convention": compounding_convention,
                "source": "ThetaData",
                "snapshot_id": snapshot_id,
            }
        )

    duplicates = {(row["observation_date"], row["original_symbol"]) for row in normalized}
    if len(duplicates) != len(normalized):
        raise ValueError("El snapshot contiene fechas duplicadas para el símbolo.")
    return normalized
