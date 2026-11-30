"""Local, append-only daily shadow runner. It has no broker or network client."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .artifacts import read_config, repo_root, resolve_sources, sha256, verify_frozen_panel
from .eod_snapshot import ValidatedSnapshot, load_final_snapshot
from .inference import infer_controls, infer_lstm
from .ledger import Account, corporate_actions, mark_to_close, rebalance


POLICIES = ("LSTM_101", "LSTM_42", "Constant", "TSMOM")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS control (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS snapshots (
            snapshot_sha256 TEXT PRIMARY KEY, signal_date TEXT NOT NULL, provider TEXT NOT NULL, provider_version TEXT NOT NULL,
            received_at TEXT NOT NULL, final_available_at TEXT NOT NULL, source_path TEXT NOT NULL, recorded_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS accounts (
            policy TEXT PRIMARY KEY, cash REAL NOT NULL, shares REAL NOT NULL, last_close REAL, last_nav REAL NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signals (
            policy TEXT NOT NULL, signal_date TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
            baseline_weight REAL NOT NULL, proposed_adjustment REAL NOT NULL, target_weight REAL NOT NULL,
            checkpoint_sha256 TEXT NOT NULL, checkpoint_reference TEXT NOT NULL, feature_window_sha256 TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('PENDING','FILLED','BLOCKED')), fill_date TEXT, block_reason TEXT,
            PRIMARY KEY(policy, signal_date), FOREIGN KEY(snapshot_sha256) REFERENCES snapshots(snapshot_sha256)
        );
        CREATE TABLE IF NOT EXISTS ledger (
            policy TEXT NOT NULL, session_date TEXT NOT NULL, signal_date TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL,
            shares_before REAL NOT NULL, cash_before REAL NOT NULL, target_weight REAL NOT NULL, desired_shares REAL NOT NULL,
            executed_delta_shares REAL NOT NULL, open_price REAL NOT NULL, close_price REAL NOT NULL,
            transaction_cost REAL NOT NULL, commission REAL NOT NULL, dividend_cash REAL NOT NULL, split_coefficient REAL NOT NULL,
            cash_end REAL NOT NULL, shares_end REAL NOT NULL, nav_end REAL NOT NULL, end_exposure REAL NOT NULL,
            status TEXT NOT NULL, block_reason TEXT NOT NULL, recorded_at TEXT NOT NULL,
            PRIMARY KEY(policy, session_date), FOREIGN KEY(policy, signal_date) REFERENCES signals(policy, signal_date)
        );
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, severity TEXT NOT NULL, event_type TEXT NOT NULL, detail TEXT NOT NULL
        );
        """
    )
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection):
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def audit(connection: sqlite3.Connection, severity: str, event_type: str, detail: str) -> None:
    connection.execute("INSERT INTO audit_events(created_at,severity,event_type,detail) VALUES(?,?,?,?)", (now(), severity, event_type, detail))


def initialize_accounts(connection: sqlite3.Connection, initial_capital: float) -> None:
    for policy in POLICIES:
        connection.execute(
            "INSERT OR IGNORE INTO accounts(policy,cash,shares,last_close,last_nav,updated_at) VALUES(?,?,?,?,?,?)",
            (policy, initial_capital, 0.0, None, initial_capital, now()),
        )


def runtime_state(connection: sqlite3.Connection) -> str:
    row = connection.execute("SELECT value FROM control WHERE key='runtime_state'").fetchone()
    return "ACTIVE" if row is None else str(row[0])


def set_runtime_state(connection: sqlite3.Connection, value: str) -> None:
    connection.execute("INSERT INTO control(key,value,updated_at) VALUES('runtime_state',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at", (value, now()))


def checkpoint_path(root: Path, config: dict, policy: str) -> tuple[Path, str]:
    seed = config["models"][policy]["checkpoint_seed"]
    cycle = config["models"][policy]["checkpoint_cycle"]
    relative = f"Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run/checkpoints/lstm_cronologica_cycle_{cycle}_seed_{seed}.pt"
    return root / relative, relative


def validate_constant(config: dict, root: Path) -> None:
    path = root / config["source_paths"]["control_parameters"]
    controls = pd.read_csv(path)
    expected = float(config["models"]["Constant"]["constant_adjustment"])
    row = controls.loc[(controls.cycle == 2026) & controls.strategy.eq("Constant")]
    if len(row) != 1 or not np.isclose(float(row.iloc[0].alpha_cash), expected, atol=1e-14):
        raise ValueError("Configured Constant adjustment does not match frozen cycle 2026 artifact")


def signal_set(root: Path, config: dict, snapshot: ValidatedSnapshot) -> list:
    validate_constant(config, root)
    adjusted = snapshot.sessions.adjusted_close
    signals = infer_controls(adjusted, float(config["models"]["Constant"]["constant_adjustment"]))
    for policy in ("LSTM_101", "LSTM_42"):
        path, relative = checkpoint_path(root, config, policy)
        if not path.is_file():
            raise FileNotFoundError(path)
        signals.append(infer_lstm(policy, adjusted, path, relative))
    return sorted(signals, key=lambda item: POLICIES.index(item.policy))


def register_snapshot(connection: sqlite3.Connection, snapshot: ValidatedSnapshot) -> None:
    connection.execute(
        "INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,?,?,?,?)",
        (snapshot.snapshot_sha256, snapshot.signal_date.date().isoformat(), snapshot.provider, snapshot.provider_version,
         snapshot.received_at, snapshot.final_available_at, str(snapshot.source_path), now()),
    )


def fill_pending(connection: sqlite3.Connection, snapshot: ValidatedSnapshot, config: dict) -> int:
    """Fill only pending orders whose next observed trading session is this snapshot date."""
    current = snapshot.signal_date
    rows = connection.execute("SELECT * FROM signals WHERE status='PENDING' ORDER BY signal_date,policy").fetchall()
    filled = 0
    for signal in rows:
        signal_date = pd.Timestamp(signal["signal_date"])
        later = snapshot.sessions.index[snapshot.sessions.index > signal_date]
        if len(later) == 0:
            continue
        expected = later[0]
        if expected < current:
            detail = f"Missing required opening session {expected.date()} for pending signal {signal['policy']} {signal_date.date()}"
            connection.execute("UPDATE signals SET status='BLOCKED',block_reason=? WHERE policy=? AND signal_date=?", (detail, signal["policy"], signal["signal_date"]))
            set_runtime_state(connection, "HALTED")
            audit(connection, "ERROR", "MISSING_FILL_SESSION", detail)
            raise RuntimeError(detail)
        if expected != current:
            continue
        if connection.execute("SELECT 1 FROM ledger WHERE policy=? AND session_date=?", (signal["policy"], current.date().isoformat())).fetchone():
            continue
        market = snapshot.sessions.loc[current]
        account_row = connection.execute("SELECT * FROM accounts WHERE policy=?", (signal["policy"],)).fetchone()
        account = Account(float(account_row["cash"]), float(account_row["shares"]))
        shares_before, cash_before = account.shares, account.cash
        event = corporate_actions(account, float(market.split_coefficient), float(market.dividend_amount))
        order = rebalance(account, float(signal["target_weight"]), float(market.open), float(config["execution"]["transaction_cost_rate"]),
                          float(config["execution"]["commission_usd_per_order"]), bool(config["execution"]["integer_shares"]))
        nav_end, exposure = mark_to_close(account, float(market.close))
        blocked = "INSUFFICIENT_CASH_AFTER_COSTS" if order["blocked_by_cash"] else ""
        status = "FILLED" if abs(order["filled_delta_shares"]) > 1e-10 else "NO_TRADE_TARGET_REACHED"
        connection.execute(
            "INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (signal["policy"], current.date().isoformat(), signal["signal_date"], snapshot.snapshot_sha256, shares_before, cash_before,
             signal["target_weight"], order["desired_shares"], order["filled_delta_shares"], float(market.open), float(market.close),
             order["transaction_cost"], order["commission"], event["dividend_cash"], event["split_coefficient"], account.cash, account.shares,
             nav_end, exposure, status, blocked, now()),
        )
        connection.execute("UPDATE accounts SET cash=?,shares=?,last_close=?,last_nav=?,updated_at=? WHERE policy=?", (account.cash, account.shares, float(market.close), nav_end, now(), signal["policy"]))
        connection.execute("UPDATE signals SET status='FILLED',fill_date=? WHERE policy=? AND signal_date=?", (current.date().isoformat(), signal["policy"], signal["signal_date"]))
        audit(connection, "INFO", "SIMULATED_FILL", f"{signal['policy']} {current.date()} {status}")
        filled += 1
    return filled


def persist_signals(connection: sqlite3.Connection, snapshot: ValidatedSnapshot, signals: list) -> int:
    inserted = 0
    for signal in signals:
        existing = connection.execute("SELECT snapshot_sha256,target_weight FROM signals WHERE policy=? AND signal_date=?", (signal.policy, signal.signal_date.date().isoformat())).fetchone()
        if existing:
            if existing["snapshot_sha256"] != snapshot.snapshot_sha256 or not np.isclose(existing["target_weight"], signal.target_weight, atol=1e-12):
                raise RuntimeError(f"Conflicting reprocessing of {signal.policy} {signal.signal_date.date()}")
            continue
        connection.execute(
            "INSERT INTO signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (signal.policy, signal.signal_date.date().isoformat(), snapshot.snapshot_sha256, now(), signal.baseline_weight,
             signal.proposed_adjustment, signal.target_weight, signal.checkpoint_sha256, signal.checkpoint_relative,
             signal.feature_window_sha256, "PENDING", None, None),
        )
        audit(connection, "INFO", "PENDING_SIGNAL", f"{signal.policy} {signal.signal_date.date()} target={signal.target_weight:.12f}")
        inserted += 1
    return inserted


def process_snapshot(config_path: Path, snapshot_path: Path, database: Path, *, fixture: bool = False) -> dict:
    config_path = config_path.resolve()
    root = repo_root(config_path)
    config = read_config(config_path)
    snapshot = load_final_snapshot(snapshot_path, config["asset"])
    start = pd.Timestamp(config["prospective_start_after"])
    if not fixture and snapshot.signal_date <= start:
        raise ValueError("Historical snapshot rejected: prospective shadow mode begins only after the frozen cutoff")
    verify_frozen_panel(root / config["source_paths"]["frozen_panel"])
    connection = connect(database)
    try:
        with transaction(connection):
            initialize_accounts(connection, float(config["initial_capital_usd"]))
            if runtime_state(connection) == "HALTED":
                raise RuntimeError("Runner is HALTED; inspect audit_events and explicitly resume after review")
            register_snapshot(connection, snapshot)
            fills = fill_pending(connection, snapshot, config)
            new_signals = persist_signals(connection, snapshot, signal_set(root, config, snapshot))
            audit(connection, "INFO", "PROCESS_COMPLETE", f"session={snapshot.signal_date.date()} fills={fills} new_signals={new_signals}")
        return {"signal_date": snapshot.signal_date.date().isoformat(), "snapshot_sha256": snapshot.snapshot_sha256, "simulated_fills": fills, "new_signals": new_signals, "fixture": fixture}
    except Exception as error:
        with transaction(connection):
            set_runtime_state(connection, "HALTED")
            audit(connection, "ERROR", "PROCESS_FAILED", str(error))
        raise
    finally:
        connection.close()


def query_state(database: Path) -> dict:
    connection = connect(database)
    try:
        return {"runtime_state": runtime_state(connection), "accounts": [dict(row) for row in connection.execute("SELECT * FROM accounts ORDER BY policy")],
                "pending_signals": [dict(row) for row in connection.execute("SELECT * FROM signals WHERE status='PENDING' ORDER BY signal_date,policy")],
                "latest_signals": [dict(row) for row in connection.execute("SELECT * FROM signals WHERE signal_date=(SELECT MAX(signal_date) FROM signals) ORDER BY policy")],
                "ledger_rows": int(connection.execute("SELECT COUNT(*) FROM ledger").fetchone()[0])}
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("process", "status", "signals", "halt", "resume"))
    parser.add_argument("--config", type=Path, default=Path("config/op_02_daily_shadow.json"))
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--database", type=Path, default=Path("results/op_02_daily_shadow/shadow.sqlite"))
    parser.add_argument("--fixture", action="store_true", help="Allow a historical fixture; never use for prospective records.")
    args = parser.parse_args()
    if args.action == "process":
        if args.snapshot is None:
            parser.error("process requires --snapshot")
        print(json.dumps(process_snapshot(args.config, args.snapshot, args.database, fixture=args.fixture), indent=2))
        return
    if args.action in {"halt", "resume"}:
        connection = connect(args.database)
        with transaction(connection):
            set_runtime_state(connection, "HALTED" if args.action == "halt" else "ACTIVE")
            audit(connection, "WARNING", "MANUAL_" + args.action.upper(), "manual operational control")
        connection.close()
    state = query_state(args.database)
    if args.action == "signals":
        state = {"latest_signals": state["latest_signals"], "pending_signals": state["pending_signals"]}
    print(json.dumps(state, indent=2, default=str))


if __name__ == "__main__":
    main()
