"""Strict local EOD snapshot contract; it never downloads market data."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd


REQUIRED_PRICES = ("open", "high", "low", "close", "adjusted_close")


@dataclass(frozen=True)
class ValidatedSnapshot:
    source_path: Path
    snapshot_sha256: str
    provider: str
    provider_version: str
    received_at: str
    final_available_at: str
    sessions: pd.DataFrame

    @property
    def signal_date(self) -> pd.Timestamp:
        return self.sessions.index[-1]


def sha256(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def _timestamp(value: str, name: str) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    return stamp


def load_final_snapshot(path: Path, asset: str = "XLF") -> ValidatedSnapshot:
    """Validate a local, immutable input snapshot received after EOD finalization."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "op02_eod_snapshot_v1" or payload.get("asset") != asset:
        raise ValueError("Unsupported local snapshot schema or asset")
    if payload.get("status") != "FINAL":
        raise ValueError("Snapshot is not final; preliminary data cannot emit a signal")
    received = _timestamp(payload["received_at"], "received_at")
    final_at = _timestamp(payload["final_available_at"], "final_available_at")
    if final_at > received:
        raise ValueError("Snapshot was received before the provider marked it final")
    rows = pd.DataFrame(payload.get("sessions", []))
    if rows.empty or "session_date" not in rows:
        raise ValueError("Snapshot has no session records")
    rows["session_date"] = pd.to_datetime(rows.session_date)
    rows = rows.sort_values("session_date").set_index("session_date")
    if rows.index.has_duplicates or not rows.index.is_monotonic_increasing:
        raise ValueError("Snapshot contains duplicate or unordered sessions")
    if not rows.get("market_session", pd.Series(False, index=rows.index)).astype(bool).all():
        raise ValueError("Snapshot includes a non-trading session")
    for field in REQUIRED_PRICES:
        if field not in rows:
            raise ValueError(f"Snapshot missing {field}")
        rows[field] = pd.to_numeric(rows[field], errors="coerce")
    if rows[list(REQUIRED_PRICES)].isna().any().any() or (rows[list(REQUIRED_PRICES)] <= 0).any().any():
        raise ValueError("Snapshot contains missing or non-positive OHLC/adjusted values")
    if (rows.low > rows[["open", "close", "high"]].min(axis=1)).any() or (rows.high < rows[["open", "close", "low"]].max(axis=1)).any():
        raise ValueError("Snapshot has inconsistent OHLC bounds")
    if "dividend_amount" not in rows:
        rows["dividend_amount"] = 0.0
    if "split_coefficient" not in rows:
        rows["split_coefficient"] = 1.0
    rows["dividend_amount"] = pd.to_numeric(rows["dividend_amount"], errors="coerce").fillna(0.0)
    rows["split_coefficient"] = pd.to_numeric(rows["split_coefficient"], errors="coerce").fillna(1.0)
    if (rows.split_coefficient <= 0).any() or (rows.dividend_amount < 0).any():
        raise ValueError("Snapshot has invalid corporate-action fields")
    economic_close = datetime.combine(rows.index[-1].date(), time(16, 0), tzinfo=ZoneInfo("America/New_York"))
    if final_at.astimezone(ZoneInfo("America/New_York")) < economic_close:
        raise ValueError("Provider final timestamp precedes the regular EOD close")
    return ValidatedSnapshot(path.resolve(), sha256(path), str(payload["provider"]), str(payload["provider_version"]),
                             received.isoformat(), final_at.isoformat(), rows)
