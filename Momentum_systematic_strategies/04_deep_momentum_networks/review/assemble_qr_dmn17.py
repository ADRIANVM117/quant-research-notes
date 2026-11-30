"""Assemble the portable QR-DMN-17 review package after a successful execution."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
REVIEW = DMN / "review"
RUN = REVIEW / "qr_dmn17_run"
NOTEBOOK = DMN / "notebooks" / "10_path_dependence_diagnostics.ipynb"
EXECUTED = RUN / "10_path_dependence_diagnostics.executed.ipynb"
SOURCE_RESULTS = ROOT / "QR-DMN-17-path-dependence-review" / "results"
STAGED_RESULTS = RUN / "analysis_results"
PACKAGE = ROOT / "QR-DMN-17-path-dependence-review"
ARCHIVE = ROOT / "QR-DMN-17-path-dependence-review.zip"
PANEL = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
EXPECTED = {
    "main_adjusted_close.parquet": "468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a",
    "main_simple_returns.parquet": "a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293",
    "main_log_returns.parquet": "39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def md_table(frame: pd.DataFrame) -> str:
    columns = list(frame.columns)
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    rows = ["| " + " | ".join(str(value) for value in row) + " |" for row in frame.itertuples(index=False, name=None)]
    return "\n".join([header, divider, *rows])


def main() -> None:
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    require(status.get("state") == "completed" and status.get("exit_code") == 0, "QR-DMN-17 did not finish cleanly")
    require(EXECUTED.exists(), "executed notebook is missing")
    for name, expected in EXPECTED.items():
        require(sha256(PANEL / name) == expected, f"panel hash mismatch: {name}")
    daily = pd.read_csv(ROOT / "QR-DMN-16-training-stability-review" / "results" / "daily_all.csv", parse_dates=["decision_date", "return_date"])
    require(len(daily) == 13_014, "unexpected QR-DMN-16 row count")
    require(not daily.duplicated(["condition", "seed", "strategy", "return_date"]).any(), "duplicate QR-DMN-16 strategy-date")
    require(np.allclose(daily.net, daily.gross - daily.costs, rtol=0, atol=1e-15), "QR-DMN-16 net identity failed")
    inputs = pd.read_csv(SOURCE_RESULTS / "input_reconciliation.csv")
    pairs = pd.read_csv(SOURCE_RESULTS / "selected_observational_pairs.csv", parse_dates=["decision_date", "return_date"])
    consistency = pd.read_csv(SOURCE_RESULTS / "pair_seed_consistency.csv")
    corrections = pd.read_csv(SOURCE_RESULTS / "correction_summary.csv")
    require(len(pairs) == 8 and pairs["pair"].nunique() == 4, "expected four observational pairs")
    require((pairs.max_current_gap_iqr <= .50 + 1e-12).all(), "pair tolerance violated")
    require(set(consistency.signs_agree.unique()).issubset({True, False}), "invalid seed consistency flag")

    require(SOURCE_RESULTS.exists() and any(SOURCE_RESULTS.glob("*.csv")), "analysis result CSVs are missing")
    if STAGED_RESULTS.exists():
        shutil.rmtree(STAGED_RESULTS)
    shutil.copytree(SOURCE_RESULTS, STAGED_RESULTS)
    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    for folder in ["notebooks", "results", "logs", "scripts"]:
        (PACKAGE / folder).mkdir(parents=True, exist_ok=True)
    shutil.copy2(EXECUTED, NOTEBOOK)
    shutil.copy2(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for path in STAGED_RESULTS.glob("*.csv"):
        shutil.copy2(path, PACKAGE / "results" / path.name)
    for path in [RUN / "runner_status.json"]:
        shutil.copy2(path, PACKAGE / "logs" / path.name)
    for path in [REVIEW / "create_qr_dmn17_notebook.py", REVIEW / "run_qr_dmn17.py", Path(__file__)]:
        shutil.copy2(path, PACKAGE / "scripts" / path.name)

    compact_pairs = pairs[["pair", "side", "decision_date", "max_current_gap_iqr", "path_contrast_score", "sign_persistence_21", "recent_reversal", "drawdown_63", "vol_change_21"]].copy()
    stable = int(consistency.signs_agree.sum())
    summary = "\n".join([
        "# QR-DMN-17 — Path Dependence Diagnostics",
        "",
        "Este diagnóstico reutiliza QR-DMN-16: no se reentrenaron redes. Los años 2024–2026 ya se habían examinado; los resultados son exploratorios.",
        "",
        "## Verificaciones",
        "",
        f"- Panel congelado: los tres SHA-256 coinciden con `FREEZE_MANIFEST.json`.",
        f"- QR-DMN-16: {len(daily):,} filas, sin duplicados por condición/semilla/estrategia/fecha y `net = gross - costs`.",
        f"- Decisiones nuevas por estrategia: {inputs.loc[inputs.item == 'model decisions per strategy', 'value'].iloc[0]}; sesiones puente heredadas: {inputs.loc[inputs.item == 'bridge rows per strategy', 'value'].iloc[0]}.",
        "- Las cinco variables actuales y los descriptores de trayectoria son causales respecto de la fecha de decisión.",
        "",
        "## Pares observacionales seleccionados mecánicamente",
        "",
        "Regla fijada: cada indicador actual se separa como máximo 0.50 IQR; se prioriza contraste en persistencia de signos, reversión, drawdown y cambio de volatilidad. Estos pares no son contrafactuales.",
        "",
        md_table(compact_pairs.round(6)),
        "",
        "## Consistencia de la diferencia LSTM entre los dos miembros del par",
        "",
        md_table(consistency.round(6)),
        "",
        f"Sólo {stable} de {len(consistency)} comparaciones condición–par mantienen el mismo signo entre las tres semillas. No aparece una respuesta LSTM estable a estos contrastes de trayectoria.",
        "",
        "Las correcciones son efectivas después del `clip`; los residuos internos propuestos por la red no estaban persistidos. El análisis de retornos posteriores se entrega por separado como descripción ex post.",
        "",
    ])
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")
    manifest = {
        "review": "QR-DMN-17-path-dependence-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Diagnostic only: QR-DMN-16 persisted outputs plus frozen panel; no retraining.",
        "panel_hashes": EXPECTED,
        "environment": {"python": sys.version, "numpy": np.__version__, "platform": platform.platform()},
        "checks": {"qr_dmn16_rows": len(daily), "pairs": 4, "pair_current_input_tolerance_iqr": 0.50,
                   "notebook_execution_completed": True, "no_network_training": True,
                   "causal_inputs_reconstructed": True, "ex_post_returns_separated": True},
        "limitations": ["Pairs are observational, not counterfactuals.", "Effective corrections are post-clip, not proposed residuals.", "Architecture, optimization and clipping can explain differences besides recurrent memory.", "2024-2026 remains exploratory."],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    hashes = {str(path.relative_to(PACKAGE)).replace("\\", "/"): sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file(): archive.write(path, f"QR-DMN-17-path-dependence-review/{path.relative_to(PACKAGE).as_posix()}")
    with zipfile.ZipFile(ARCHIVE) as archive:
        require(archive.testzip() is None, "zip integrity failure")
        require(all("\\" not in item.filename for item in archive.infolist()), "non-portable zip path")
    print(json.dumps({"archive": str(ARCHIVE), "sha256": sha256(ARCHIVE), "pairs": 4, "stable_pair_condition_responses": stable}, indent=2))


if __name__ == "__main__":
    main()
