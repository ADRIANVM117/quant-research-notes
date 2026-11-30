"""Validate and package the executed QR-DMN-18 economic-feature review."""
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
RUN = REVIEW / "qr_dmn18_run"
RESULTS, FIGURES = RUN / "results", RUN / "figures"
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "11_economic_feature_hypotheses.ipynb"
EXECUTED = RUN / "11_economic_feature_hypotheses.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-18-economic-features-review"
ARCHIVE = ROOT / "QR-DMN-18-economic-features-review.zip"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def markdown_table(frame: pd.DataFrame, precision: int = 3) -> str:
    headers = [str(name) for name in frame.columns]
    rows = []
    for values in frame.itertuples(index=False, name=None):
        row = []
        for value in values:
            row.append(f"{value:.{precision}f}" if isinstance(value, float) else str(value))
        rows.append(row)
    return "\n".join(["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |", *["| " + " | ".join(row) + " |" for row in rows]])


def main() -> None:
    if PACKAGE.exists() or ARCHIVE.exists():
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-18 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    assert status["state"] == "completed" and status["exit_code"] == 0 and EXECUTED.exists()
    panel = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
    freeze = json.loads((panel / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    required = ["main_adjusted_close.parquet", "main_simple_returns.parquet", "main_log_returns.parquet"]
    panel_hashes = {name: sha256(panel / name) for name in required}
    assert panel_hashes == {name: freeze["sha256"][name] for name in required}
    assert "BIL" in freeze["excluded"]

    coverage = pd.read_csv(RESULTS / "coverage.csv")
    quality = pd.read_csv(RESULTS / "quality_checks.csv")
    summary = pd.read_csv(RESULTS / "conditional_association_summary.csv")
    by_asset = pd.read_csv(RESULTS / "conditional_associations_by_asset.csv")
    by_period = pd.read_csv(RESULTS / "conditional_associations_by_period_summary.csv")
    assert len(coverage) == 10 and coverage.observations.eq(4105).all()
    assert quality.result.all()
    assert len(by_asset) == 150 and by_asset.asset.nunique() == 10
    assert set(summary.assets) == {10} and set(summary.feature) == {"efficiency_21", "efficiency_63", "sign_persistence_21", "sign_persistence_63", "downside_variation_share_21"}
    assert {"2010–2017", "2018–2023", "2024–2026 (exploratorio)"}.issubset(by_period.period)
    assert all(path.exists() for path in [FIGURES / "conditional_association_heatmap.png", FIGURES / "xle_causal_features_and_ex_post_outcome.png"])

    copy(EXECUTED, NOTEBOOK)
    PACKAGE.mkdir()
    copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for source in RESULTS.glob("*.csv"):
        copy(source, PACKAGE / "results" / source.name)
    for source in FIGURES.glob("*.png"):
        copy(source, PACKAGE / "figures" / source.name)
    copy(RUN / "runner_status.json", PACKAGE / "logs" / "runner_status.json")
    for source in [REVIEW / "create_qr_dmn18_notebook.py", REVIEW / "run_qr_dmn18.py", Path(__file__)]:
        copy(source, PACKAGE / "scripts" / source.name)

    continuation = summary.loc[summary.outcome == "aligned_forward_log_return_21", ["feature", "median_beta", "assets_ci90_excluding_zero"]]
    whipsaw = summary.loc[summary.outcome == "future_whipsaw_21", ["feature", "median_beta", "assets_ci90_excluding_zero"]]
    downside = summary.loc[summary.outcome == "future_downside_variation_share_21", ["feature", "median_beta", "assets_ci90_excluding_zero"]]
    text = """# QR-DMN-18 — Economic Mechanisms & Feature Information

Diagnóstico exploratorio sin entrenamiento de redes ni estrategia. Todas las entradas se construyen con información disponible al cierre de la fecha de decisión; los tres resultados posteriores usan un horizonte fijo de 21 sesiones exclusivamente para evaluación.

## Integridad y cobertura

El panel congelado `dmn_historical_2010_v1` superó verificación SHA-256 para sus tres matrices. BIL queda excluido. Los diez activos presentan 4,105 observaciones utilizables entre 2010-07-06 y 2026-10-28, con retorno posterior disponible hasta 2026-11-27.

## Medianas descriptivas por activo

Los coeficientes son asociaciones lineales estandarizadas condicionadas por momentum 126d y volatilidad EWMA. Los intervalos al 90% provienen de bootstrap circular de bloques de 21 sesiones, calculado dentro de cada activo. La última columna cuenta activos cuyo intervalo excluye cero; no es un conteo de pruebas independientes.

### Continuación alineada con el signo de momentum

""" + markdown_table(continuation) + "\n\n### Whipsaw posterior\n\n" + markdown_table(whipsaw) + "\n\n### Variación negativa posterior\n\n" + markdown_table(downside) + "\n\n## Lectura limitada\n\n- La eficiencia de 63 sesiones presenta una mediana negativa frente a continuación alineada, pero su signo varía entre activos; describe heterogeneidad, no una regla de inversión.\n- Persistencia de signos y asimetría negativa muestran asociaciones de mediana pequeñas o mixtas una vez condicionadas por momentum y volatilidad.\n- Las ventanas de 21 sesiones se solapan y los ETFs están correlacionados; la evidencia no es confirmatoria ni identifica causalidad.\n- La partición 2024–2026 se conserva explícitamente como exploratoria.\n"
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(text, encoding="utf-8")

    manifest = {
        "review": "QR-DMN-18-economic-features-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Laboratorio 11: asociaciones económicas causales; sin redes ni estrategia.",
        "frozen_dataset": {"version": freeze["dataset_version"], "path": "Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1", "sha256": panel_hashes, "bil_excluded": True},
        "universe": coverage.asset.tolist(),
        "method": {"horizon_sessions": 21, "features": ["efficiency_21", "efficiency_63", "sign_persistence_21", "sign_persistence_63", "downside_variation_share_21"], "controls": ["momentum_126", "ewma_vol_annual"], "bootstrap": {"type": "circular temporal block", "block_sessions": 21, "replications": 200, "seed": 42}},
        "checks": {"assets": 10, "observations_each": 4105, "quality_checks_all_true": True, "future_outcomes_after_decision": True, "causal_perturbation": "Changing post-cut prices left inputs through the cut unchanged."},
        "environment": {"python": sys.version, "pandas": pd.__version__, "platform": platform.platform()},
        "runner": status,
        "limitations": ["Exploratory research; 2024–2026 was examined earlier.", "ETF dependence and overlapping windows prevent independent-observation interpretation.", "Conditional association does not establish causality or justify a new trading rule."],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    hashes = {str(path.relative_to(PACKAGE)).replace("\\", "/"): sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file(): archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None
        assert all("\\" not in name for name in archive.namelist())
    print(json.dumps({"package": str(PACKAGE), "archive": str(ARCHIVE), "archive_sha256": sha256(ARCHIVE)}, indent=2))


if __name__ == "__main__":
    main()
