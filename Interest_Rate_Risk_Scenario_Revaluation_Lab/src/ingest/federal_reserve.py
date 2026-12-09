"""Lectura offline del snapshot Gürkaynak-Sack-Wright ya preservado."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import date
from pathlib import Path
from typing import Any, Iterable


_FAMILY_METADATA = {
    "SVENY": ("zero_coupon_yield", "continuously_compounded"),
    "SVENPY": ("par_yield", "coupon_equivalent"),
    "SVENF": ("instantaneous_forward", "continuously_compounded"),
    "SVEN1F": ("one_year_forward", "coupon_equivalent"),
}
_GSW_PARAMETER_COLUMNS = ("BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2")


def verify_gsw_snapshot(raw_path: Path, manifest_path: Path) -> dict[str, Any]:
    """Comprueba tamaño y SHA-256 del RAW contra su manifiesto local."""

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest().upper()
    if actual_hash != manifest["sha256"]:
        raise ValueError("El SHA-256 del RAW GSW no coincide con el manifiesto.")
    if raw_path.stat().st_size != manifest["bytes"]:
        raise ValueError("El tamaño del RAW GSW no coincide con el manifiesto.")
    return manifest


def _read_gsw_csv(raw_path: Path) -> list[dict[str, str]]:
    lines = raw_path.read_text(encoding="utf-8-sig").splitlines()
    header_index = next(
        index for index, line in enumerate(lines) if line.startswith("Date,")
    )
    return list(csv.DictReader(lines[header_index:]))


def load_gsw_rates(
    raw_path: Path,
    manifest_path: Path,
    *,
    family: str,
    tenors: Iterable[int],
    dates: Iterable[date] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, float | None]]]:
    """Devuelve tasas GSW normalizadas y parámetros disponibles, offline.

    No interpola, extrapola ni transforma entre convenciones financieras.
    Las filas con valores faltantes se omiten del resultado y quedan visibles
    al comparar cobertura solicitada contra cobertura devuelta.
    """

    if family not in _FAMILY_METADATA:
        raise ValueError(f"Familia no soportada: {family}")
    requested_tenors = tuple(tenors)
    if not requested_tenors or any(tenor < 1 or tenor > 30 for tenor in requested_tenors):
        raise ValueError("Los vencimientos GSW deben estar entre 1 y 30 años.")

    manifest = verify_gsw_snapshot(raw_path, manifest_path)
    requested_dates = set(dates) if dates is not None else None
    seen_dates: set[date] = set()
    normalized: list[dict[str, Any]] = []
    parameters: dict[str, dict[str, float | None]] = {}
    rate_type, compounding = _FAMILY_METADATA[family]

    for row in _read_gsw_csv(raw_path):
        observation_date = date.fromisoformat(row["Date"])
        if observation_date in seen_dates:
            raise ValueError(f"Fecha duplicada en GSW: {observation_date.isoformat()}")
        seen_dates.add(observation_date)
        if requested_dates is not None and observation_date not in requested_dates:
            continue

        parameters[observation_date.isoformat()] = {
            name: None if row.get(name) in {"", "NA", None} else float(row[name])
            for name in _GSW_PARAMETER_COLUMNS
        }
        for tenor in requested_tenors:
            symbol = f"{family}{tenor:02d}"
            raw_value = row.get(symbol)
            if raw_value in {"", "NA", None}:
                continue
            rate_percent = float(raw_value)
            if not math.isfinite(rate_percent):
                raise ValueError(f"Valor no finito en {symbol}.")
            normalized.append(
                {
                    "observation_date": observation_date.isoformat(),
                    "original_symbol": symbol,
                    "maturity_years": float(tenor),
                    "rate_decimal": rate_percent / 100.0,
                    "rate_type": rate_type,
                    "compounding_convention": compounding,
                    "source": "Federal Reserve GSW",
                    "snapshot_id": manifest["sha256"],
                }
            )

    return normalized, parameters
