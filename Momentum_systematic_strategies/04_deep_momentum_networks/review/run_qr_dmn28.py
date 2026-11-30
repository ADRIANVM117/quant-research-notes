"""QR-DMN-28 — sensitivity of frozen XLF long/cash trajectories to cash carry.

This is an inference-only analysis: it reads the persisted Lab 15 trajectories and
never trains a network or rewrites a prior laboratory result.
"""
import hashlib
import json
import math
import os
import platform
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn28_run"
RESULTS = RUN / "results"
FIGURES = RUN / "figures"
DATA = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
SOURCE = DMN / "review" / "qr_dmn22_run" / "results" / "daily_results.csv"
SOURCE_LSTM = DMN / "review" / "qr_dmn20_run" / "results" / "daily_all.csv"
RATES = {"0%": 0.00, "3%": 0.03, "5%": 0.05}
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_csv(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.to_csv(temporary, index=False)
    os.replace(temporary, path)


def atomic_json(value, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    os.replace(temporary, path)


def status(state, **details):
    atomic_json({"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), **details}, RUN / "runner_status.json")


def policy_name(strategy, seed):
    return f"LSTM seed {seed}" if strategy == "LSTM" else strategy


def sharpe(values):
    values = np.asarray(values, dtype=float)
    deviation = values.std(ddof=0)
    return float(values.mean() / deviation * math.sqrt(252)) if deviation > 1e-14 else np.nan


def max_drawdown(values):
    nav = np.r_[1.0, np.cumprod(1.0 + np.asarray(values, dtype=float))]
    return float((nav / np.maximum.accumulate(nav) - 1.0).min())


def main():
    if RUN.exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence: {RUN}")
    try:
        RUN.mkdir(parents=True)
        status("running")
        freeze = json.loads((DATA / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
        panel = json.loads((DATA / "PANEL_MANIFEST.json").read_text(encoding="utf-8"))
        hashes = {name: sha256(DATA / name) for name in EXPECTED}
        assert hashes == EXPECTED
        assert all(panel["matrix_sha256"][name] == digest for name, digest in hashes.items())

        source = pd.read_csv(SOURCE, parse_dates=["decision_date", "return_date"])
        source = source.loc[source.strategy.isin(["TSMOM", "Constant", "LSTM"])].copy()
        source["seed"] = source.seed.astype(str)
        source["policy"] = [policy_name(strategy, seed) for strategy, seed in zip(source.strategy, source.seed)]
        assert source.groupby("policy").size().eq(723).all()
        assert source.groupby(["policy", "return_date"]).size().eq(1).all()
        assert source.return_date.min() == pd.Timestamp("2024-01-02")
        assert source.return_date.max() == pd.Timestamp("2026-11-17")
        assert source.is_bridge.sum() == 15  # Three bridge returns for each frozen policy trajectory.
        assert np.allclose(source.net, source.gross - source.costs, rtol=0, atol=1e-12)

        # Lab 15 carried forward the chronological LSTM paths from Lab 13 unchanged.
        original = pd.read_csv(SOURCE_LSTM, parse_dates=["decision_date", "return_date"])
        original = original.loc[original.variant.eq("cronologica")].copy()
        original["seed"] = original.seed.astype(str)
        source_lstm = source.loc[source.strategy.eq("LSTM")].copy()
        keys = ["cycle", "seed", "decision_date", "return_date"]
        parity = source_lstm.merge(original, on=keys, suffixes=("_lab15", "_lab13"), validate="one_to_one")
        assert len(parity) == len(source_lstm)
        lstm_position_difference = float((parity.position_lab15 - parity.position_lab13).abs().max())
        lstm_cost_difference = float((parity.costs_lab15 - parity.costs_lab13).abs().max())
        assert lstm_position_difference <= 1e-12 and lstm_cost_difference <= 1e-12

        prices = pd.DataFrame(pl.read_parquet(DATA / "main_adjusted_close.parquet").sort("session_date").to_dicts())
        prices = prices.rename(columns={"session_date": "date"})[["date", "XLF"]]
        prices.date = pd.to_datetime(prices.date)
        source = source.merge(prices.rename(columns={"date": "decision_date", "XLF": "decision_price"}), on="decision_date", validate="many_to_one")
        source = source.merge(prices.rename(columns={"date": "return_date", "XLF": "return_price"}), on="return_date", validate="many_to_one")
        source["etf_return"] = source.return_price / source.decision_price - 1.0
        source["calendar_days"] = (source.return_date - source.decision_date).dt.days.astype(int)
        assert source.calendar_days.ge(1).all()
        source["gross_reconstructed"] = source.position * source.etf_return
        gross_difference = float((source.gross - source.gross_reconstructed).abs().max())
        assert gross_difference <= 1e-12

        rows = []
        metric_rows = []
        for label, annual_rate in RATES.items():
            item = source.copy()
            item["scenario"] = label
            item["cash_rate_annual"] = annual_rate
            # ACT/365 compound convention: each realised return interval includes weekends and holidays.
            item["cash_return"] = np.power(1.0 + annual_rate, item.calendar_days / 365.0) - 1.0
            item["gross_with_cash"] = item.position * item.etf_return + (1.0 - item.position) * item.cash_return
            item["net_with_cash"] = item.gross_with_cash - item.costs
            item["excess_to_cash"] = item.net_with_cash - item.cash_return
            rows.append(item)
        daily = pd.concat(rows, ignore_index=True)
        zero = daily.loc[daily.scenario.eq("0%")]
        zero_net_difference = float((zero.net_with_cash - zero.net).abs().max())
        assert zero_net_difference <= 1e-12

        for (scenario, policy), item in daily.groupby(["scenario", "policy"], sort=False):
            item = item.sort_values("return_date")
            returns = item.net_with_cash.to_numpy(float)
            metric_rows.append({
                "scenario": scenario,
                "cash_rate_annual": float(item.cash_rate_annual.iloc[0]),
                "policy": policy,
                "n_returns": len(item),
                "first_return_date": item.return_date.min().date().isoformat(),
                "last_return_date": item.return_date.max().date().isoformat(),
                "compound_net_return": float(np.prod(1.0 + returns) - 1.0),
                "sharpe_total": sharpe(returns),
                "sharpe_excess_cash": sharpe(item.excess_to_cash),
                "annualized_volatility": float(np.std(returns, ddof=0) * math.sqrt(252)),
                "max_drawdown": max_drawdown(returns),
                "mean_exposure": float(item.position.mean()),
                "cumulative_costs": float(item.costs.sum()),
                "cumulative_turnover": float(item.turnover.sum()),
                "mean_calendar_days": float(item.calendar_days.mean()),
            })
        metrics = pd.DataFrame(metric_rows)

        advantage_rows = []
        for scenario, item in daily.groupby("scenario", sort=False):
            for seed in ("42", "101", "202"):
                lstm = item.loc[item.policy.eq(f"LSTM seed {seed}")].sort_values("return_date")
                for comparator in ("TSMOM", "Constant"):
                    base = item.loc[item.policy.eq(comparator)].sort_values("return_date")
                    joined = lstm.merge(base[["return_date", "net_with_cash", "gross_with_cash", "costs", "position"]], on="return_date", suffixes=("_lstm", "_comparator"), validate="one_to_one")
                    difference = joined.net_with_cash_lstm - joined.net_with_cash_comparator
                    advantage_rows.append({
                        "scenario": scenario,
                        "seed": int(seed),
                        "comparator": comparator,
                        "n_returns": len(joined),
                        "mean_daily_net_difference": float(difference.mean()),
                        "compound_lstm": float(np.prod(1.0 + joined.net_with_cash_lstm) - 1.0),
                        "compound_comparator": float(np.prod(1.0 + joined.net_with_cash_comparator) - 1.0),
                        "compound_return_difference": float(np.prod(1.0 + joined.net_with_cash_lstm) - np.prod(1.0 + joined.net_with_cash_comparator)),
                        "mean_exposure_difference": float((joined.position_lstm - joined.position_comparator).mean()),
                        "gross_difference_sum": float((joined.gross_with_cash_lstm - joined.gross_with_cash_comparator).sum()),
                        "cost_difference_sum": float((joined.costs_lstm - joined.costs_comparator).sum()),
                    })
        advantages = pd.DataFrame(advantage_rows)

        # Calendar gaps are a direct audit that carry was assigned over the economically relevant interval.
        intervals = (source.groupby("calendar_days").size().rename("n_return_intervals").reset_index())
        checks = pd.DataFrame([
            {"check": "three frozen policy families only", "result": True, "detail": "TSMOM, Constant and chronological LSTM seeds 42/101/202"},
            {"check": "723 return intervals per policy path", "result": True, "detail": "same 2024-01-02 to 2026-11-17 window"},
            {"check": "LSTM positions/costs equal Lab 13 chronological trajectories", "result": True, "detail": f"max position diff={lstm_position_difference:.2e}; max cost diff={lstm_cost_difference:.2e}"},
            {"check": "panel hashes match freeze and panel manifests", "result": True, "detail": "three principal parquet matrices"},
            {"check": "gross return equals exposure times XLF adjusted return", "result": True, "detail": f"max absolute diff={gross_difference:.2e}"},
            {"check": "0% carry reproduces original net P&L", "result": True, "detail": f"max absolute diff={zero_net_difference:.2e}"},
            {"check": "bridge returns retain inherited/effective source positions and zero fictitious turnover", "result": bool((source.loc[source.is_bridge, "turnover"] == 0).all()), "detail": "cash accrues over their actual calendar interval"},
        ])
        for frame, name in [(daily, "cash_carry_daily.csv"), (metrics, "policy_metrics.csv"), (advantages, "relative_advantages.csv"), (intervals, "calendar_interval_checks.csv"), (checks, "verification_checks.csv")]:
            atomic_csv(frame, RESULTS / name)

        FIGURES.mkdir(parents=True, exist_ok=True)
        display_metrics = metrics.loc[metrics.policy.isin(["TSMOM", "Constant", "LSTM seed 42", "LSTM seed 101", "LSTM seed 202"])].copy()
        order = ["TSMOM", "Constant", "LSTM seed 42", "LSTM seed 101", "LSTM seed 202"]
        fig, axis = plt.subplots(figsize=(10, 4.5), layout="constrained")
        width = 0.22
        x = np.arange(len(order))
        for index, scenario in enumerate(RATES):
            values = display_metrics.loc[display_metrics.scenario.eq(scenario)].set_index("policy").loc[order, "compound_net_return"]
            axis.bar(x + (index - 1) * width, values, width=width, label=f"efectivo {scenario}")
        axis.axhline(0, color="black", lw=.7)
        axis.set(xticks=x, xticklabels=order, ylabel="retorno neto compuesto", title="XLF 2024–2026 — sensibilidad a remuneración ilustrativa del efectivo")
        axis.tick_params(axis="x", rotation=18)
        axis.legend()
        fig.savefig(FIGURES / "compound_return_sensitivity.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        fig, axis = plt.subplots(figsize=(10, 4.5), layout="constrained")
        for scenario in RATES:
            item = daily.loc[daily.scenario.eq(scenario)]
            lstm = item.loc[item.strategy.eq("LSTM")].groupby("return_date").net_with_cash.mean()
            constant = item.loc[item.policy.eq("Constant")].set_index("return_date").net_with_cash
            difference = lstm.reindex(constant.index) - constant
            axis.plot(difference.index, np.cumsum(difference), label=f"LSTM media − Constant, efectivo {scenario}")
        axis.axhline(0, color="black", lw=.7)
        axis.set(title="Diferencial acumulado de retorno neto diario", xlabel="fecha de retorno", ylabel="suma aritmética del diferencial")
        axis.legend(fontsize=8)
        fig.savefig(FIGURES / "lstm_vs_constant_daily_difference.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        summary = [
            "# QR-DMN-28 — Cash Carry & Exposure Incentives",
            "",
            "Supuestos ilustrativos de efectivo: 0%, 3% y 5% anual efectivo, convertidos con ACT/365 compuesto entre decision_date y return_date.",
            "No son tasas históricas ni condiciones verificadas de IBKR.",
            "",
            "## Métricas por política y escenario",
            "",
            "```text\n" + metrics.round(6).to_string(index=False) + "\n```",
            "",
            "## Diferenciales LSTM frente a comparadores",
            "",
            "```text\n" + advantages.round(6).to_string(index=False) + "\n```",
            "",
            "## Verificaciones",
            "",
            "```text\n" + checks.to_string(index=False) + "\n```",
            "",
            "Para una réplica histórica causal se necesitarían una curva/vehículo de efectivo fechado, su hora de disponibilidad, reglas de devengo, tipo de cuenta, moneda, impuestos, mínimos, settlement y condiciones contractuales aplicables.",
        ]
        (RUN / "RESULTS_SUMMARY.md").write_text("\n".join(summary), encoding="utf-8")
        metadata = {
            "analysis": "QR-DMN-28 cash-carry sensitivity; inference only; no retraining",
            "dataset_version": freeze["dataset_version"],
            "panel_hashes": hashes,
            "input_trajectory": {"path": str(SOURCE.relative_to(ROOT)), "sha256": sha256(SOURCE), "source_lab": "QR-DMN-22"},
            "lstm_parity_reference": {"path": str(SOURCE_LSTM.relative_to(ROOT)), "sha256": sha256(SOURCE_LSTM), "max_position_difference": lstm_position_difference, "max_cost_difference": lstm_cost_difference},
            "assets": ["XLF"], "period": {"first_return": "2024-01-02", "last_return": "2026-11-17", "returns_per_path": 723},
            "policies": ["TSMOM", "Constant", "LSTM chronological seeds 42, 101, 202"],
            "cash_assumptions": {"annual_effective_rates": RATES, "convention": "ACT/365 compounded: (1 + annual_rate) ** (calendar_days / 365) - 1", "illustrative_only": True},
            "formula": "net = exposure * ETF_return + (1 - exposure) * cash_return - transaction_cost",
            "runtime": {"python": sys.version, "numpy": np.__version__, "pandas": pd.__version__, "platform": platform.platform()},
            "no_retraining": True,
        }
        atomic_json(metadata, RUN / "analysis_metadata.json")
        status("completed", exit_code=0, rows=int(len(daily)), policies=5, scenarios=3)
    except Exception:
        RUN.mkdir(parents=True, exist_ok=True)
        (RUN / "error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        status("failed", exit_code=1, traceback_file="error_traceback.txt")
        raise


if __name__ == "__main__":
    main()
