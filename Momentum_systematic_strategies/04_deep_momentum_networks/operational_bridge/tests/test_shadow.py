import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dmn_operational_bridge.artifacts import repo_root
from dmn_operational_bridge.eod_snapshot import load_final_snapshot
from dmn_operational_bridge.inference import infer_controls, infer_lstm
from dmn_operational_bridge.shadow import connect, process_snapshot, query_state


BRIDGE = Path(__file__).resolve().parents[1]
ROOT = repo_root(BRIDGE)
CONFIG = BRIDGE / "config" / "op_02_daily_shadow.json"


def write_snapshot(path: Path, dates: pd.DatetimeIndex, *, dividend_on_last: float = 0.0, preliminary: bool = False) -> None:
    base = 30 + np.linspace(0, 5, len(dates)) + .2 * np.sin(np.arange(len(dates)) / 5)
    rows = []
    for index, (date, close) in enumerate(zip(dates, base)):
        rows.append({"session_date": date.date().isoformat(), "market_session": True, "open": float(close - .05), "high": float(close + .10),
                     "low": float(close - .12), "close": float(close), "adjusted_close": float(close),
                     "dividend_amount": dividend_on_last if index == len(dates) - 1 else 0.0, "split_coefficient": 1.0})
    final = pd.Timestamp(dates[-1]).tz_localize("America/New_York").replace(hour=17).isoformat()
    payload = {"schema_version": "op02_eod_snapshot_v1", "asset": "XLF", "status": "PRELIMINARY" if preliminary else "FINAL",
               "provider": "fixture", "provider_version": "v1", "received_at": final, "final_available_at": final, "sessions": rows}
    path.write_text(json.dumps(payload), encoding="utf-8")


class ShadowContractTests(unittest.TestCase):
    def test_preliminary_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preliminary.json"
            write_snapshot(path, pd.bdate_range("2026-02-02", periods=160), preliminary=True)
            with self.assertRaisesRegex(ValueError, "not final"):
                load_final_snapshot(path)

    def test_historical_fixture_is_idempotent_and_recovers_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            dates = pd.bdate_range("2026-01-02", periods=230)
            first, second, third = folder / "first.json", folder / "second.json", folder / "third.json"
            write_snapshot(first, dates[:-2])
            write_snapshot(second, dates[:-1])
            write_snapshot(third, dates, dividend_on_last=.10)
            database = folder / "shadow.sqlite"
            one = process_snapshot(CONFIG, first, database, fixture=True)
            again = process_snapshot(CONFIG, first, database, fixture=True)
            two = process_snapshot(CONFIG, second, database, fixture=True)
            three = process_snapshot(CONFIG, third, database, fixture=True)
            repeated = process_snapshot(CONFIG, third, database, fixture=True)
            state = query_state(database)
            self.assertEqual(one["new_signals"], 4)
            self.assertEqual(again["new_signals"], 0)
            self.assertEqual(two["simulated_fills"], 4)
            self.assertEqual(three["simulated_fills"], 4)
            self.assertEqual(repeated["simulated_fills"], 0)
            self.assertEqual(state["ledger_rows"], 8)
            self.assertEqual(len(state["pending_signals"]), 4)
            self.assertTrue(all(account["cash"] >= 0 and account["shares"] >= 0 for account in state["accounts"]))
            connection = connect(database)
            dividend_rows = connection.execute("SELECT COUNT(*) FROM ledger WHERE dividend_cash > 0").fetchone()[0]
            connection.close()
            self.assertEqual(dividend_rows, 4)

    def test_missing_fill_session_halts_instead_of_fabricating_a_fill(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            dates = pd.bdate_range("2026-01-02", periods=230)
            first, delayed = folder / "first.json", folder / "delayed.json"
            write_snapshot(first, dates[:-2])
            write_snapshot(delayed, dates)
            database = folder / "shadow.sqlite"
            process_snapshot(CONFIG, first, database, fixture=True)
            with self.assertRaisesRegex(RuntimeError, "Missing required opening session"):
                process_snapshot(CONFIG, delayed, database, fixture=True)
            self.assertEqual(query_state(database)["runtime_state"], "HALTED")

    def test_shadow_modules_do_not_embed_network_or_broker_clients(self):
        source = "\n".join((BRIDGE / "src" / "dmn_operational_bridge" / name).read_text(encoding="utf-8") for name in ["shadow.py", "eod_snapshot.py"])
        for forbidden in ("ib_insync", "ibapi", "requests", "http.client", "import socket"):
            self.assertNotIn(forbidden, source)


class FrozenParityTests(unittest.TestCase):
    def test_lstm_101_and_controls_match_three_frozen_dates(self):
        panel = pd.DataFrame(pl.read_parquet(ROOT / "Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1/main_adjusted_close.parquet").to_dicts())
        panel["session_date"] = pd.to_datetime(panel.session_date)
        panel = panel.set_index("session_date")
        targets = pd.read_csv(ROOT / "Momentum_systematic_strategies/04_deep_momentum_networks/operational_bridge/results/op_01_executable_replay/frozen_target_weights.csv", parse_dates=["decision_date"])
        for cycle in (2024, 2025, 2026):
            bridge = targets.is_bridge.astype(str).str.lower().eq("true")
            row = targets.loc[(targets.policy == "LSTM_101") & (targets.cycle == cycle) & ~bridge].iloc[80]
            checkpoint = ROOT / f"Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run/checkpoints/lstm_cronologica_cycle_{cycle}_seed_101.pt"
            signal = infer_lstm("LSTM_101", panel.loc[:row.decision_date, "XLF"], checkpoint, checkpoint.relative_to(ROOT).as_posix())
            self.assertAlmostEqual(signal.target_weight, float(row.position), places=6)
            controls = {item.policy: item for item in infer_controls(panel.loc[:row.decision_date, "XLF"], .1170022264122963)}
            for policy in ("TSMOM",):
                expected = targets.loc[(targets.policy == policy) & (targets.decision_date == row.decision_date)].iloc[0]
                self.assertAlmostEqual(controls[policy].target_weight, float(expected.position), places=6)
            if cycle == 2026:
                expected = targets.loc[(targets.policy == "Constant") & (targets.decision_date == row.decision_date)].iloc[0]
                self.assertAlmostEqual(controls["Constant"].target_weight, float(expected.position), places=6)
        checkpoint = ROOT / "Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn20_run/checkpoints/lstm_cronologica_cycle_2026_seed_101.pt"
        golden = infer_lstm("LSTM_101", panel.loc[:"2026-11-27", "XLF"], checkpoint, checkpoint.relative_to(ROOT).as_posix())
        self.assertAlmostEqual(golden.baseline_weight, .579302182876622, places=6)
        self.assertAlmostEqual(golden.proposed_adjustment, .19839928150177003, places=6)
        self.assertAlmostEqual(golden.target_weight, .777701464378392, places=6)


if __name__ == "__main__":
    unittest.main()
