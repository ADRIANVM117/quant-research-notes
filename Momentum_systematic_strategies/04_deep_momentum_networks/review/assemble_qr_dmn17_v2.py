"""Validate and package the corrected QR-DMN-17 path-dependence diagnostic."""
import csv
import hashlib
import json
import os
import platform
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
REVIEW = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "review"
RUN = REVIEW / "qr_dmn17_v2_run"
RESULTS = RUN / "analysis_results"
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "10_path_dependence_diagnostics.ipynb"
EXECUTED = RUN / "10_path_dependence_diagnostics.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-17-path-dependence-review-v2"
ARCHIVE = ROOT / "QR-DMN-17-path-dependence-review-v2.zip"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def markdown_table(frame: pd.DataFrame, floatfmt: str | None = None) -> str:
    """Render a compact Markdown table without optional formatting dependencies."""
    headers = [str(column) for column in frame.columns]
    rows = []
    for values in frame.itertuples(index=False, name=None):
        rendered = []
        for value in values:
            if isinstance(value, float) and floatfmt is not None:
                rendered.append(format(value, floatfmt))
            else:
                rendered.append(str(value))
        rows.append(rendered)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def main() -> None:
    if PACKAGE.exists() or ARCHIVE.exists():
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-17 v2 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    assert status["state"] == "completed" and status["exit_code"] == 0
    assert EXECUTED.exists()

    panel = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
    expected = {
        "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
        "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
        "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
    }
    panel_hashes = {name: sha256(panel / name) for name in expected}
    assert panel_hashes == expected

    analysis = pd.read_csv(RESULTS / "reconstructed_decision_panel.csv", parse_dates=["decision_date", "return_date"])
    bridges = pd.read_csv(RESULTS / "explicit_bridge_calendar.csv", parse_dates=["decision_date", "return_date", "available_through_return"])
    reconciliation = pd.read_csv(RESULTS / "input_reconciliation.csv")
    pairs = pd.read_csv(RESULTS / "selected_observational_pairs.csv")
    consistency = pd.read_csv(RESULTS / "pair_seed_consistency.csv")
    change = pd.read_csv(RESULTS / "pair_selection_change_vs_v1.csv")

    counts = analysis.groupby(["condition", "seed", "strategy"], as_index=False).agg(
        returns=("return_date", "size"),
        new_decisions=("model_decision", "sum"),
        bridges=("is_bridge", "sum"),
    )
    assert len(analysis) == 13_014
    assert (counts[["returns", "new_decisions", "bridges"]] == [723, 720, 3]).all().all()
    assert len(bridges) == 6 and (bridges.groupby("condition_code").size() == 3).all()
    assert analysis.duplicated(["condition", "seed", "strategy", "return_date"]).sum() == 0
    assert (analysis.loc[analysis.is_bridge, ["costs", "turnover"]].abs() <= 1e-15).all().all()
    assert ((analysis.gross - analysis.costs - analysis.net).abs() <= 1e-15).all()
    assert len(pairs) == 8 and pairs.pair.nunique() == 4
    assert {"sign_imbalance_21", "sign_persistence_21", "zero_return_share_21"}.issubset(pairs.columns)
    assert set(change.metric) == {"shared decision dates", "prior-only dates", "v2-only dates"}

    # The versioned executed notebook is the source of truth for the scoped notebook.
    copy(EXECUTED, NOTEBOOK)
    PACKAGE.mkdir()
    copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for source in RESULTS.glob("*.csv"):
        copy(source, PACKAGE / "results" / source.name)
    copy(RUN / "runner_status.json", PACKAGE / "logs" / "runner_status.json")
    for source in [
        REVIEW / "create_qr_dmn17_v2_notebook.py",
        REVIEW / "run_qr_dmn17_v2.py",
        Path(__file__),
    ]:
        copy(source, PACKAGE / "scripts" / source.name)

    summary = """# QR-DMN-17 v2 — resumen de resultados

Esta revisión recalcula exclusivamente los diagnósticos del Laboratorio 10. No entrena redes ni modifica los resultados económicos de QR-DMN-16.

## Cronología explícita

Cada combinación condición × semilla × estrategia contiene 723 retornos: 720 decisiones nuevas y tres sesiones puente. Las sesiones puente se reconstruyen desde el calendario causal walk-forward y no se deducen comparando posiciones. En ellas el turnover y los costes son cero.

"""
    summary += markdown_table(bridges) + "\n\n"
    summary += "## Cambio de los pares observacionales\n\n"
    summary += markdown_table(change) + "\n\n"
    summary += "La selección utiliza ahora desequilibrio direccional y persistencia ordenada de signos como descriptores distintos. La persistencia excluye pares en los que cualquiera de los dos retornos es cero. Seis fechas de decisión coinciden con v1; dos se sustituyen por la regla mecánica actualizada.\n\n"
    summary += "## Consistencia de la diferencia LSTM entre lados del par\n\n"
    summary += markdown_table(consistency, ".4f") + "\n\n"
    summary += "Los pares son observacionales: similitud de indicadores actuales no equivale a igualdad contrafactual, y una diferencia de posiciones no identifica memoria recurrente de forma exclusiva.\n"
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")

    manifest = {
        "review": "QR-DMN-17-path-dependence-review-v2",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Recalculo de diagnósticos temporales; sin reentrenamiento.",
        "source": {
            "lab_10": str(NOTEBOOK.relative_to(ROOT)).replace("\\", "/"),
            "qr_dmn16_daily_results": "QR-DMN-16-training-stability-review/results/daily_all.csv",
            "frozen_panel": "Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1",
        },
        "panel_sha256": panel_hashes,
        "checks": {
            "rows": int(len(analysis)),
            "strategy_condition_seed_groups": int(len(counts)),
            "returns_per_group": 723,
            "new_decisions_per_group": 720,
            "bridge_sessions_per_group": 3,
            "bridge_costs_and_turnover_zero": True,
            "duplicate_strategy_return_dates": 0,
            "gross_minus_costs_equals_net": True,
            "pairs": 4,
            "latest_price_window_sessions": 63,
        },
        "descriptor_definitions": {
            "sign_imbalance_21": "abs(mean(sign(r))) over 21 returns; it is directional imbalance, not ordered persistence.",
            "sign_persistence_21": "share of adjacent non-zero return-sign pairs with equal sign over 21 returns; zero-sign pairs are excluded.",
        },
        "environment": {"python": sys.version, "platform": platform.platform(), "pandas": pd.__version__},
        "runner": status,
        "limitations": [
            "Pairs are observational and not exact counterfactuals.",
            "The 2024–2026 period and XLF were examined previously.",
            "No claim of exclusive recurrent-memory value follows from position differences.",
        ],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    hashes = {str(path.relative_to(PACKAGE)).replace("\\", "/"): sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None
        assert all("\\" not in name for name in archive.namelist())
    print(json.dumps({"package": str(PACKAGE), "archive": str(ARCHIVE), "archive_sha256": sha256(ARCHIVE)}, indent=2))


if __name__ == "__main__":
    main()
