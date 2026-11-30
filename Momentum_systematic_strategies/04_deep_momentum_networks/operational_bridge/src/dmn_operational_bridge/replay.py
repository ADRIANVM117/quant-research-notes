"""Causal next-open replay for the frozen DMN policies.

This module deliberately consumes target weights produced by the research
laboratories.  It does not retrain a model or select a new policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl
import torch
from torch import nn

from .artifacts import read_config, repo_root, resolve_sources, sha256, verify_frozen_panel
from .ledger import Account, corporate_actions, mark_to_close, rebalance


EPS = 1e-10
EVAL_START = pd.Timestamp("2024-01-02")
EVAL_END = pd.Timestamp("2026-11-17")


class SharedLSTM(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.lstm = nn.LSTM(input_size=5, hidden_size=8, batch_first=True)
        self.residual = nn.Linear(8, 1)

    def forward(self, sequence: torch.Tensor) -> torch.Tensor:
        output, _ = self.lstm(sequence)
        return 0.20 * torch.tanh(self.residual(output[:, -1, :])).squeeze(-1)


def atomic_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, float_format="%.12g")
    os.replace(temporary, path)


def policy_rows(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["decision_date", "return_date"])
    frame["seed_text"] = frame["seed"].astype(str)
    selected = pd.concat(
        [
            frame.loc[frame.strategy.eq("TSMOM") & frame.seed_text.eq("shared")].assign(policy="TSMOM"),
            frame.loc[frame.strategy.eq("Constant") & frame.seed_text.eq("shared")].assign(policy="Constant"),
            frame.loc[frame.strategy.eq("LSTM") & frame.seed_text.isin(["42", "101", "42.0", "101.0"])].assign(
                policy=lambda x: "LSTM_" + x.seed_text.str.replace(".0", "", regex=False)
            ),
        ],
        ignore_index=True,
    )
    selected = selected.loc[(selected.return_date >= EVAL_START) & (selected.return_date <= EVAL_END)].copy()
    selected = selected.sort_values(["policy", "return_date"]).reset_index(drop=True)
    required = {"TSMOM", "Constant", "LSTM_42", "LSTM_101"}
    if set(selected.policy) != required:
        raise ValueError(f"Unexpected policy set: {sorted(set(selected.policy))}")
    counts = selected.groupby("policy").size().to_dict()
    if counts != {policy: 723 for policy in required}:
        raise ValueError(f"Expected 723 research returns per policy, found {counts}")
    if selected.duplicated(["policy", "return_date"]).any():
        raise ValueError("Duplicate policy/return-date target weights")
    if (selected.position.lt(-EPS) | selected.position.gt(1 + EPS)).any():
        raise ValueError("Frozen target weight outside long/cash range")
    return selected


def verify_lstm_trajectory(selected: pd.DataFrame, lab20_path: Path) -> dict:
    source = pd.read_csv(lab20_path, parse_dates=["decision_date", "return_date"])
    source["seed_text"] = source.seed.astype(str).str.replace(".0", "", regex=False)
    source = source.loc[
        source.variant.eq("cronologica")
        & source.seed_text.isin(["42", "101"])
        & source.return_date.between(EVAL_START, EVAL_END)
    ].copy()
    expected = selected.loc[selected.policy.isin(["LSTM_42", "LSTM_101"])].copy()
    expected["seed_text"] = expected.policy.str.replace("LSTM_", "", regex=False)
    joined = expected.merge(
        source[["seed_text", "decision_date", "return_date", "position", "costs"]],
        on=["seed_text", "decision_date", "return_date"],
        suffixes=("_dmn22", "_dmn20"),
        how="inner",
        validate="one_to_one",
    )
    if len(joined) != 1446:
        raise ValueError(f"Only {len(joined)} of 1446 LSTM targets match the canonical Lab 20 record")
    maximum = {
        "position": float(np.max(np.abs(joined.position_dmn22 - joined.position_dmn20))),
        "costs": float(np.max(np.abs(joined.costs_dmn22 - joined.costs_dmn20))),
    }
    if maximum["position"] > 1e-12 or maximum["costs"] > 1e-12:
        raise ValueError(f"LSTM policy trajectory differs from Lab 20: {maximum}")
    return {"matched_rows": len(joined), "max_abs_difference": maximum}


def load_prices(path: Path, dates: pd.Series) -> pd.DataFrame:
    raw = pd.DataFrame(pl.read_parquet(path).to_dicts())
    raw["date"] = pd.to_datetime(raw["session_date"])
    numeric = ["open", "close", "adjusted_close", "dividend_amount", "split_coefficient"]
    for column in numeric:
        raw[column] = pd.to_numeric(raw[column], errors="coerce")
    raw["dividend_amount"] = raw.dividend_amount.fillna(0.0)
    raw["split_coefficient"] = raw.split_coefficient.fillna(1.0)
    if raw.date.duplicated().any() or raw.date.isna().any():
        raise ValueError("XLF Gold has duplicate or null session dates")
    if (raw[["open", "close", "adjusted_close"]] <= 0).any().any():
        raise ValueError("XLF Gold has a non-positive executable or adjusted price")
    required = pd.DatetimeIndex(pd.to_datetime(dates).unique())
    available = raw.set_index("date")
    missing = required.difference(available.index)
    if len(missing):
        raise ValueError(f"Missing Gold XLF sessions, first: {missing[:5].tolist()}")
    return raw.set_index("date").sort_index()


def panel_gold_alignment(panel_root: Path, prices: pd.DataFrame) -> dict:
    panel = pd.DataFrame(pl.read_parquet(panel_root / "main_adjusted_close.parquet").to_dicts())
    panel["date"] = pd.to_datetime(panel["session_date"])
    overlap = panel[["date", "XLF"]].merge(
        prices.reset_index()[["date", "adjusted_close"]], on="date", how="inner", validate="one_to_one"
    )
    ratio = overlap.adjusted_close / overlap.XLF
    return {
        "overlap_sessions": int(len(overlap)),
        "ratio_min": float(ratio.min()),
        "ratio_median": float(ratio.median()),
        "ratio_max": float(ratio.max()),
        "ratio_std": float(ratio.std(ddof=0)),
    }


def checkpoint_manifest(checkpoint_root: Path, model_log: Path) -> pd.DataFrame:
    log = pd.read_csv(model_log)
    records: list[dict] = []
    for seed in (42, 101):
        for cycle in (2024, 2025, 2026):
            file = checkpoint_root / "checkpoints" / f"lstm_cronologica_cycle_{cycle}_seed_{seed}.pt"
            if not file.is_file():
                raise FileNotFoundError(file)
            payload = torch.load(file, map_location="cpu", weights_only=False)
            config = payload.get("config", {})
            state = payload.get("state_dict", {})
            expected_shapes = {
                "lstm.weight_ih_l0": [32, 5], "lstm.weight_hh_l0": [32, 8],
                "lstm.bias_ih_l0": [32], "lstm.bias_hh_l0": [32],
                "residual.weight": [1, 8], "residual.bias": [1],
            }
            observed_shapes = {name: list(tensor.shape) for name, tensor in state.items()}
            if observed_shapes != expected_shapes:
                raise ValueError(f"Unexpected checkpoint architecture: {file}")
            if config.get("lookback") != 63 or config.get("features") != ["ret_1d", "mom_21", "mom_63", "mom_126", "ewma_vol_annual"]:
                raise ValueError(f"Unexpected frozen feature configuration: {file}")
            row = log.loc[(log.cycle == cycle) & (log.seed == seed) & log.variant.eq("Cronológica")]
            records.append({
                "policy": f"LSTM_{seed}", "cycle": cycle, "relative_checkpoint": file.relative_to(repo_root(file)).as_posix(),
                "checkpoint_sha256": sha256(file), "lookback": config["lookback"], "features": ",".join(config["features"]),
                "epochs": config.get("epochs"), "learning_rate": config.get("learning_rate"), "cost_rate": config.get("cost"),
                "normalization_mean_sha256": hashlib.sha256(np.asarray(payload["normalization_mean"], dtype=np.float64).tobytes()).hexdigest(),
                "normalization_std_sha256": hashlib.sha256(np.asarray(payload["normalization_std"], dtype=np.float64).tobytes()).hexdigest(),
                "model_final_sha256": "" if row.empty else row.iloc[0].get("final_model_sha256", ""),
            })
    return pd.DataFrame(records).sort_values(["policy", "cycle"]).reset_index(drop=True)


def golden_signal(panel_root: Path, checkpoint_root: Path) -> dict:
    prices = pd.DataFrame(pl.read_parquet(panel_root / "main_adjusted_close.parquet").to_dicts())
    prices["date"] = pd.to_datetime(prices["session_date"])
    xlf = prices.set_index("date").XLF.astype(float)
    simple_returns = xlf.pct_change()
    features = pd.DataFrame(index=xlf.index)
    features["ret_1d"] = simple_returns
    for horizon in (21, 63, 126):
        features[f"mom_{horizon}"] = np.log(xlf / xlf.shift(horizon))
    # Exact frozen convention from Lab 13: 20-session initialization followed
    # by a causal EWMA of squared simple returns (lambda=.94).
    values = simple_returns.to_numpy(dtype=float)
    variance = np.full(len(values), np.nan)
    first = int(np.flatnonzero(np.isfinite(values))[0])
    initial = first + 20 - 1
    variance[initial] = np.mean(values[first:initial + 1] ** 2)
    for index in range(initial + 1, len(values)):
        variance[index] = 0.94 * variance[index - 1] + 0.06 * values[index] ** 2
    features["ewma_vol_annual"] = np.sqrt(variance * 252)
    date = pd.Timestamp("2026-11-27")
    sequence = features.loc[:date].dropna().tail(63)
    if len(sequence) != 63 or sequence.index[-1] != date:
        raise ValueError("Golden signal does not have its causal 63-session window")
    file = checkpoint_root / "checkpoints" / "lstm_cronologica_cycle_2026_seed_101.pt"
    payload = torch.load(file, map_location="cpu", weights_only=False)
    model = SharedLSTM()
    model.load_state_dict(payload["state_dict"])
    model.eval()
    mean = np.asarray(payload["normalization_mean"], dtype=np.float32)
    std = np.asarray(payload["normalization_std"], dtype=np.float32)
    values = ((sequence.to_numpy(dtype=np.float32) - mean) / std).reshape(1, 63, 5)
    with torch.no_grad():
        adjustment = float(model(torch.tensor(values)).item())
    baseline = float(min(1.0, 0.12 / features.loc[date, "ewma_vol_annual"])) if features.loc[date, "mom_126"] > 0 else 0.0
    target = float(np.clip(baseline + adjustment, 0.0, 1.0))
    expected = {"baseline_weight": 0.579302182876622, "proposed_adjustment": 0.19839928150177003, "target_weight": 0.777701464378392}
    observed = {"signal_date": date.date().isoformat(), "window_sessions": 63, "baseline_weight": baseline, "proposed_adjustment": adjustment, "target_weight": target}
    for key, value in expected.items():
        if not math.isclose(observed[key], value, abs_tol=1e-6):
            raise ValueError(f"Golden signal mismatch for {key}: {observed[key]} != {value}")
    observed["tolerance"] = 1e-6
    return observed


def run_one_policy(weights: pd.DataFrame, prices: pd.DataFrame, config: dict, *, integer_shares: bool, apply_events: bool) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    account = Account(float(config["initial_capital_usd"]))
    cost_rate = float(config["execution"]["transaction_cost_rate"])
    commission = float(config["execution"]["commission_usd_per_order"])
    previous_nav = float(config["initial_capital_usd"])
    policy = weights.policy.iloc[0]
    daily: list[dict] = []
    trades: list[dict] = []
    events: list[dict] = []
    for row in weights.sort_values("return_date").itertuples(index=False):
        market = prices.loc[row.return_date]
        shares_before = account.shares
        cash_before = account.cash
        previous_close = float(prices.loc[row.decision_date, "close"])
        event = corporate_actions(
            account,
            float(market.split_coefficient) if apply_events else 1.0,
            float(market.dividend_amount) if apply_events else 0.0,
        )
        nav_before_trade = account.cash + account.shares * float(market.open)
        order = rebalance(account, float(row.position), float(market.open), cost_rate, commission, integer_shares)
        nav_after_trade = account.cash + account.shares * float(market.open)
        nav_end, exposure_end = mark_to_close(account, float(market.close))
        daily_row = {
            "policy": policy, "execution_reference": "integer_events" if integer_shares and apply_events else ("fractional_events" if apply_events else "fractional_no_events"),
            "cycle": int(row.cycle), "signal_date": pd.Timestamp(row.decision_date).date().isoformat(),
            "return_date": pd.Timestamp(row.return_date).date().isoformat(), "is_bridge": bool(row.is_bridge),
            "target_weight": float(row.position), "previous_nav": previous_nav, "cash_before_open": cash_before,
            "shares_before_open": shares_before, "previous_close": previous_close, "open_price": float(market.open), "close_price": float(market.close),
            "nav_before_open_trade": nav_before_trade, "nav_after_open_trade": nav_after_trade, "cash_end": account.cash,
            "shares_end": account.shares, "nav_end": nav_end, "daily_net_return": nav_end / previous_nav - 1.0,
            "end_exposure": exposure_end, "raw_desired_shares": order["raw_desired_shares"], "desired_shares": order["desired_shares"],
            "executed_delta_shares": order["filled_delta_shares"], "trade_notional": order["trade_notional"],
            "transaction_cost": order["transaction_cost"], "commission": order["commission"],
            "split_coefficient": event["split_coefficient"], "dividend_per_share": event["dividend_amount"], "dividend_cash": event["dividend_cash"],
            "blocked_by_cash": order["blocked_by_cash"], "operation_status": "FILLED" if abs(order["filled_delta_shares"]) > EPS else "NO_TRADE_TARGET_REACHED",
            "block_reason": "INSUFFICIENT_CASH_AFTER_COSTS" if order["blocked_by_cash"] else "",
        }
        daily.append(daily_row)
        if abs(order["filled_delta_shares"]) > EPS:
            trades.append(daily_row.copy())
        if event["dividend_cash"] or not math.isclose(event["split_coefficient"], 1.0):
            events.append({key: daily_row[key] for key in ["policy", "execution_reference", "cycle", "return_date", "split_coefficient", "dividend_per_share", "dividend_cash", "shares_before_open"]})
        previous_nav = nav_end
    output = pd.DataFrame(daily)
    if len(output) != 723 or output.duplicated(["policy", "execution_reference", "return_date"]).any():
        raise ValueError("Replay did not produce one row per target return date")
    if (output.cash_end < -EPS).any() or (output.shares_end < -EPS).any():
        raise AssertionError("Invalid account balance")
    return output, pd.DataFrame(trades), pd.DataFrame(events)


def max_drawdown(nav: pd.Series, initial_capital: float) -> float:
    nav_points = pd.concat([pd.Series([initial_capital]), nav.reset_index(drop=True)]) if len(nav) else pd.Series([initial_capital])
    return float((nav_points / nav_points.cummax() - 1.0).min())


def metrics_from_returns(returns: pd.Series, nav: pd.Series, exposure: pd.Series, turnover: float, costs: float, initial_capital: float, first: pd.Timestamp, last: pd.Timestamp) -> dict:
    compounded = float(np.prod(1.0 + returns) - 1.0)
    years = max((last - first).days / 365.25, 1 / 365.25)
    annual_return = float((1.0 + compounded) ** (1.0 / years) - 1.0)
    annual_vol = float(returns.std(ddof=1) * math.sqrt(252))
    sharpe = float(returns.mean() / returns.std(ddof=1) * math.sqrt(252)) if returns.std(ddof=1) > EPS else float("nan")
    return {"compound_return": compounded, "cagr": annual_return, "annualized_volatility": annual_vol, "sharpe_zero_rf": sharpe,
            "max_drawdown": max_drawdown(nav, initial_capital), "mean_exposure": float(exposure.mean()), "turnover_notional_over_initial": turnover / initial_capital,
            "total_transaction_cost": costs, "final_nav": float(nav.iloc[-1]), "n_return_sessions": int(len(returns))}


def research_metrics(weights: pd.DataFrame, initial: float) -> pd.DataFrame:
    rows = []
    for policy, frame in weights.groupby("policy", sort=True):
        frame = frame.sort_values("return_date")
        nav = initial * (1 + frame.net.astype(float)).cumprod()
        metrics = metrics_from_returns(frame.net.astype(float), nav, frame.position.astype(float), float(frame.turnover.sum()) * initial, float(frame.costs.sum()) * initial, initial, frame.return_date.iloc[0], frame.return_date.iloc[-1])
        metrics.update({"policy": policy, "execution_reference": "research_close_to_close_fractional", "operations": int((frame.turnover > EPS).sum()), "total_dividend_cash": 0.0})
        rows.append(metrics)
    return pd.DataFrame(rows)


def operational_metrics(daily: pd.DataFrame, initial: float) -> pd.DataFrame:
    rows = []
    for (policy, reference), frame in daily.groupby(["policy", "execution_reference"], sort=True):
        frame = frame.sort_values("return_date").copy()
        date = pd.to_datetime(frame.return_date)
        metrics = metrics_from_returns(frame.daily_net_return, frame.nav_end, frame.end_exposure, float(frame.trade_notional.sum()), float(frame.transaction_cost.sum() + frame.commission.sum()), initial, date.iloc[0], date.iloc[-1])
        metrics.update({"policy": policy, "execution_reference": reference, "operations": int((frame.executed_delta_shares.abs() > EPS).sum()), "total_dividend_cash": float(frame.dividend_cash.sum())})
        rows.append(metrics)
    return pd.DataFrame(rows)


def reconciliation(metrics: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for policy, frame in metrics.groupby("policy", sort=True):
        by_reference = frame.set_index("execution_reference")
        original = by_reference.loc["research_close_to_close_fractional", "compound_return"]
        fractional = by_reference.loc["fractional_events", "compound_return"]
        integer = by_reference.loc["integer_events", "compound_return"]
        no_events = by_reference.loc["fractional_no_events", "compound_return"]
        # The laboratory uses adjusted-close total returns while the ledger uses
        # unadjusted OHLC. This leg is therefore not labelled timing-only.
        execution_price_basis = no_events - original
        rounding = integer - fractional
        events = fractional - no_events
        rows.append({"policy": policy, "research_close_to_close_compound": original, "next_open_fractional_events_compound": fractional,
                     "next_open_integer_events_compound": integer, "execution_and_price_basis_delta": execution_price_basis, "integer_rounding_delta": rounding,
                     "corporate_events_delta_vs_no_events": events, "combined_delta_integer_vs_research": integer - original,
                     "reconciliation_residual": (integer - original) - execution_price_basis - rounding - events})
    return pd.DataFrame(rows)


def write_report(path: Path, config: dict, panel: dict, alignment: dict, golden: dict, trajectory: dict, metrics: pd.DataFrame, recon: pd.DataFrame, checks: pd.DataFrame) -> None:
    def markdown_table(frame: pd.DataFrame) -> str:
        values = frame.copy()
        for column in values.columns:
            if pd.api.types.is_float_dtype(values[column]):
                values[column] = values[column].map(lambda value: f"{value:.6f}")
        header = "| " + " | ".join(values.columns) + " |"
        divider = "| " + " | ".join(["---"] * len(values.columns)) + " |"
        body = ["| " + " | ".join(str(value) for value in row) + " |" for row in values.itertuples(index=False, name=None)]
        return "\n".join([header, divider, *body])

    table = markdown_table(metrics.sort_values(["policy", "execution_reference"]))
    reconciliation_table = (
        "La referencia científica usa retornos de cierre ajustados, mientras que el ledger usa OHLC no ajustado. "
        "Por ello `execution_and_price_basis_delta` no se interpreta como timing puro.\n\n"
        + markdown_table(recon)
    )
    failures = checks.loc[~checks.passed]
    status = "PASS" if failures.empty else "PARTIAL"
    text = f"""# DMN Operational Bridge 01 — Executable Replay\n\n## Alcance\n\nReplay causal de pesos congelados de TSMOM, Constant, LSTM 42 y LSTM 101. La señal se toma tras el cierre de `signal_date` y la orden se rellena al `open` observado de la siguiente sesión (`return_date`). Es un escenario de precios oficiales de apertura: no representa fills garantizados ni una cuenta IBKR.\n\n## Integridad\n\n- Panel: `{panel['dataset_version']}`; hashes verificados de sus tres matrices.\n- Trayectorias LSTM conciliadas con Laboratorio 20: {trajectory['matched_rows']} filas; diferencia máxima de posición `{trajectory['max_abs_difference']['position']:.3g}`.\n- Prueba dorada 2026-11-27: baseline `{golden['baseline_weight']:.6f}`, ajuste `{golden['proposed_adjustment']:.6f}`, target `{golden['target_weight']:.6f}`.\n- Gold XLF vs panel congelado: {alignment['overlap_sessions']} sesiones comunes; ratio de adjusted close mediano `{alignment['ratio_median']:.12g}`.\n\n## Métricas\n\n{table}\n\n## Conciliación de retorno compuesto\n\n{reconciliation_table}\n\n## Convenciones y límites\n\n- `research_close_to_close_fractional` reproduce la contabilidad idealizada de retornos de los laboratorios.\n- `fractional_events` cambia sólo la convención de ejecución a apertura siguiente y acredita dividendos en fecha ex-dividendo a las acciones mantenidas antes de la apertura. Gold no contiene fecha de pago, por lo que es una aproximación explícita.\n- `integer_events` es el escenario operativo principal: USD {config['initial_capital_usd']:,.0f}, acciones enteras, efectivo no negativo y sin margen.\n- La fricción de {config['execution']['transaction_cost_rate'] * 10_000:.1f} bps es el supuesto de investigación heredado; la comisión es USD {config['execution']['commission_usd_per_order']:.2f}. No son costes verificados de IBKR.\n\n## Readiness\n\n| Área | Estado | Evidencia / bloqueo restante |\n|---|---|---|\n| Artefactos, configuración y señal congelada | PASS | hashes, pesos y prueba dorada verificados |\n| Cronología señal → fill | PASS | orden al siguiente open; el tramo close→open queda en la posición previa |\n| Ledger cash/shares y redondeo | PASS | pruebas unitarias y conciliación por sesión |\n| Eventos corporativos | PARTIAL | dividendos acreditados en ex-date; falta fecha de pago/settlement de broker |\n| Fills y costes de mercado | PARTIAL | sólo OHLC; faltan spread, liquidez, órdenes y slippage medido |\n| Riesgo, broker, reconciliación de cuenta | BLOCKED | aún no hay shadow ledger diario, datos broker ni integración de órdenes |\n\nPara shadow mode faltan como mínimo un corte EOD versionado de datos, una inferencia diaria que use el checkpoint vigente, un ledger persistente idempotente, límites de riesgo y reconciliación con posiciones/cash de paper. No se declara alpha ni viabilidad operativa a partir de este replay histórico.\n\nEstado de comprobaciones: **{status}**.\n"""
    atomic_text(path, text)


def run(config_path: Path) -> Path:
    config_path = config_path.resolve()
    root = repo_root(config_path)
    config = read_config(config_path)
    sources = resolve_sources(root, config)
    result_dir = root / config["result_path"]
    if result_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing replay evidence: {result_dir}")
    result_dir.mkdir(parents=True)
    panel = verify_frozen_panel(sources["frozen_panel"])
    targets = policy_rows(sources["daily_policies"])
    trajectory = verify_lstm_trajectory(targets, sources["lstm_daily"])
    checkpoints = checkpoint_manifest(sources["checkpoint_root"], sources["model_log"])
    golden = golden_signal(sources["frozen_panel"], sources["checkpoint_root"])
    prices = load_prices(sources["gold_xlf"], targets.return_date)
    alignment = panel_gold_alignment(sources["frozen_panel"], prices)
    atomic_csv(checkpoints, result_dir / "checkpoint_manifest.csv")
    atomic_csv(targets, result_dir / "frozen_target_weights.csv")
    atomic_text(result_dir / "golden_signal.json", json.dumps(golden, indent=2) + "\n")
    daily_frames, trade_frames, event_frames = [], [], []
    for integer, events in ((False, True), (True, True), (False, False)):
        for _, frame in targets.groupby("policy", sort=True):
            daily, trades, corporate = run_one_policy(frame.copy(), prices, config, integer_shares=integer, apply_events=events)
            daily_frames.append(daily)
            if not trades.empty:
                trade_frames.append(trades)
            if not corporate.empty:
                event_frames.append(corporate)
    daily = pd.concat(daily_frames, ignore_index=True)
    trades = pd.concat(trade_frames, ignore_index=True) if trade_frames else pd.DataFrame()
    events = pd.concat(event_frames, ignore_index=True) if event_frames else pd.DataFrame()
    checkpoint_columns = ["policy", "cycle", "relative_checkpoint", "checkpoint_sha256"]
    # Baseline policies have no neural checkpoint; their source is the frozen
    # target-weight record.  LSTM rows retain their annual checkpoint hash.
    daily = daily.merge(checkpoints[checkpoint_columns], on=["policy", "cycle"], how="left", validate="many_to_one")
    daily["relative_checkpoint"] = daily.relative_checkpoint.fillna("frozen_target_weights.csv")
    daily["checkpoint_sha256"] = daily.checkpoint_sha256.fillna(sha256(sources["daily_policies"]))
    if not trades.empty:
        trades = trades.merge(checkpoints[checkpoint_columns], on=["policy", "cycle"], how="left", validate="many_to_one")
        trades["relative_checkpoint"] = trades.relative_checkpoint.fillna("frozen_target_weights.csv")
        trades["checkpoint_sha256"] = trades.checkpoint_sha256.fillna(sha256(sources["daily_policies"]))
    if not events.empty:
        events = events.merge(checkpoints[checkpoint_columns], on=["policy", "cycle"], how="left", validate="many_to_one")
        events["relative_checkpoint"] = events.relative_checkpoint.fillna("frozen_target_weights.csv")
        events["checkpoint_sha256"] = events.checkpoint_sha256.fillna(sha256(sources["daily_policies"]))
    metrics = pd.concat([research_metrics(targets, config["initial_capital_usd"]), operational_metrics(daily, config["initial_capital_usd"])], ignore_index=True)
    recon = reconciliation(metrics)
    checks = pd.DataFrame([
        {"check": "four policies with 723 frozen target rows", "passed": len(targets) == 4 * 723, "detail": str(targets.groupby("policy").size().to_dict())},
        {"check": "unique target by policy and return date", "passed": not targets.duplicated(["policy", "return_date"]).any(), "detail": ""},
        {"check": "every signal precedes its next-session fill", "passed": bool((targets.return_date > targets.decision_date).all()), "detail": "signal_date < return_date for every frozen target"},
        {"check": "three bridge sessions per policy", "passed": bool((targets.groupby("policy").is_bridge.sum() == 3).all()), "detail": str(targets.groupby("policy").is_bridge.sum().to_dict())},
        {"check": "next-open replay has 723 rows per policy/method", "passed": all(size == 723 for size in daily.groupby(["policy", "execution_reference"]).size()), "detail": str(daily.groupby(["policy", "execution_reference"]).size().to_dict())},
        {"check": "no negative cash or shares", "passed": bool((daily.cash_end >= -EPS).all() and (daily.shares_end >= -EPS).all()), "detail": ""},
        {"check": "no duplicated replay operations", "passed": not daily.duplicated(["policy", "execution_reference", "return_date"]).any(), "detail": ""},
        {"check": "golden LSTM 101 signal", "passed": True, "detail": json.dumps(golden)},
        {"check": "LSTM frozen trajectory reconciles with Lab 20", "passed": trajectory["matched_rows"] == 1446, "detail": json.dumps(trajectory)},
    ])
    atomic_csv(daily, result_dir / "daily_replay_all_methods.csv")
    atomic_csv(trades, result_dir / "transactions.csv")
    atomic_csv(events, result_dir / "corporate_actions.csv")
    atomic_csv(metrics, result_dir / "policy_metrics.csv")
    atomic_csv(recon, result_dir / "reconciliation.csv")
    atomic_csv(checks, result_dir / "verification_checks.csv")
    write_report(result_dir / "REPORT.md", config, panel, alignment, golden, trajectory, metrics, recon, checks)
    manifest = {"operation": config["operation"], "python": sys.version, "numpy": np.__version__, "pandas": pd.__version__, "polars": pl.__version__, "torch": torch.__version__, "panel": panel, "xlf_gold_sha256": sha256(sources["gold_xlf"]), "data_alignment": alignment, "trajectory": trajectory, "result_files": {}}
    for file in sorted(result_dir.iterdir()):
        if file.is_file():
            manifest["result_files"][file.name] = sha256(file)
    atomic_text(result_dir / "input_manifest.json", json.dumps(manifest, indent=2) + "\n")
    return result_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/op_01_executable_replay.json"))
    args = parser.parse_args()
    result = run(args.config)
    print(f"Replay completed: {result}")


if __name__ == "__main__":
    main()
