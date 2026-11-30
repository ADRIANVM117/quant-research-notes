"""Validate and package the executed QR-DMN-19 trend-alignment diagnostic."""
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
RUN = REVIEW / "qr_dmn19_run"
RESULTS, FIGURES = RUN / "results", RUN / "figures"
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "12_trend_direction_alignment.ipynb"
EXECUTED = RUN / "12_trend_direction_alignment.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-19-trend-alignment-review"
ARCHIVE = ROOT / "QR-DMN-19-trend-alignment-review.zip"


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
    headers = [str(x) for x in frame.columns]
    rows = []
    for values in frame.itertuples(index=False, name=None):
        rows.append([f"{x:.{precision}f}" if isinstance(x, float) else str(x) for x in values])
    return "\n".join(["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |", *["| " + " | ".join(row) + " |" for row in rows]])


def main() -> None:
    if PACKAGE.exists() or ARCHIVE.exists():
        raise FileExistsError("Refusing to overwrite an existing QR-DMN-19 package")
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    assert status["state"] == "completed" and status["exit_code"] == 0 and EXECUTED.exists()
    panel = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
    freeze = json.loads((panel / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    main_files = ["main_adjusted_close.parquet", "main_simple_returns.parquet", "main_log_returns.parquet"]
    hashes = {name: sha256(panel / name) for name in main_files}
    assert hashes == {name: freeze["sha256"][name] for name in main_files} and "BIL" in freeze["excluded"]

    states = pd.read_csv(RESULTS / "state_coverage.csv")
    state_summary = pd.read_csv(RESULTS / "efficiency63_state_summary.csv")
    interactions = pd.read_csv(RESULTS / "efficiency63_concordance_interactions.csv")
    sensitivity = pd.read_csv(RESULTS / "efficiency63_direction_sensitivity_wide.csv")
    quality = pd.read_csv(RESULTS / "quality_checks.csv")
    assert quality.result.all() and set(states.trend_state) == {"concordante", "discordante", "cero"}
    assert states.groupby("asset").observations.sum().eq(4105).all()
    assert len(interactions) == 20 and interactions.asset.nunique() == 10
    assert len(sensitivity) == 60 and {"Lab11 feature set", "Lab11 set + momentum 63d", "change_after_momentum63"}.issubset(sensitivity.columns)
    assert all(path.exists() for path in [FIGURES / "efficiency63_by_alignment_state.png", FIGURES / "efficiency63_alignment_by_period.png"])

    copy(EXECUTED, NOTEBOOK)
    PACKAGE.mkdir()
    copy(EXECUTED, PACKAGE / "notebooks" / NOTEBOOK.name)
    for source in RESULTS.glob("*.csv"): copy(source, PACKAGE / "results" / source.name)
    for source in FIGURES.glob("*.png"): copy(source, PACKAGE / "figures" / source.name)
    copy(RUN / "runner_status.json", PACKAGE / "logs" / "runner_status.json")
    for source in [REVIEW / "create_qr_dmn19_notebook.py", REVIEW / "run_qr_dmn19.py", Path(__file__)]: copy(source, PACKAGE / "scripts" / source.name)

    aligned = state_summary.loc[state_summary.outcome == "continuation_126_21", ["state", "median_beta", "min_beta", "max_beta", "assets_ci90_excluding_zero", "assets"]]
    interaction_126 = interactions.loc[interactions.outcome == "continuation_126_21", ["asset", "beta_standardized", "ci90_lower", "ci90_upper", "ci90_excludes_zero"]]
    sensitivity_summary = sensitivity.groupby("outcome").change_after_momentum63.agg(["median", "min", "max"]).reset_index()
    zero_count = int(states.loc[states.trend_state == "cero", "observations"].sum())
    text = """# QR-DMN-19 — Trend Direction Alignment

Diagnóstico exploratorio posterior al Laboratorio 11. No se entrenan redes ni se seleccionan características para una estrategia.

## Integridad y estados

El panel congelado `dmn_historical_2010_v1` superó los tres hashes SHA-256. BIL está excluido. Sobre 41,050 observaciones utilizables, hay 32,184 concordantes, 8,864 discordantes y """ + str(zero_count) + """ casos con algún signo de momentum cero. Estos últimos se conservan documentados y no entran en la comparación binaria.

## Eficiencia 63d y continuación alineada con momentum 126d

Los coeficientes son asociaciones estandarizadas por activo, condicionadas por momentum 126d y volatilidad EWMA. Los intervalos usan bootstrap circular de bloques de 21 sesiones. El recuento de intervalos que excluyen cero no implica activos independientes.

""" + markdown_table(aligned) + """

La mediana es negativa en ambos estados y la dispersión entre activos persiste. Por tanto, esta partición no aporta una inversión simple y transversal del hallazgo del Laboratorio 11.

## Interacción eficiencia × concordancia para continuación 126d

""" + markdown_table(interaction_126) + """

Ningún intervalo de interacción de continuación 126d excluye cero. La continuación alineada con 63d se reporta aparte en los CSV, pero no es evidencia independiente por estado: cuando los signos son concordantes coincide algebraicamente con la continuación 126d; cuando son discordantes cambia de signo.

## Sensibilidad al añadir momentum 63d

""" + markdown_table(sensitivity_summary) + """

El cambio del coeficiente de eficiencia al añadir dirección reciente es heterogéneo entre activos y periodos. Es una sensibilidad descriptiva posterior al hallazgo, no una prueba confirmatoria.
"""
    (PACKAGE / "RESULTS_SUMMARY.md").write_text(text, encoding="utf-8")

    manifest = {
        "review": "QR-DMN-19-trend-alignment-review",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Laboratorio 12: alineación de tendencia; sin entrenamiento ni estrategia.",
        "frozen_dataset": {"version": freeze["dataset_version"], "path": "Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1", "sha256": hashes, "bil_excluded": True},
        "universe": states.asset.drop_duplicates().tolist(),
        "method": {"horizon_sessions":21, "concordant":"sign(m63) and sign(m126) non-zero and equal", "discordant":"sign(m63) and sign(m126) non-zero and opposite", "zero":"either sign equals zero", "controls":["momentum_126","ewma_vol_annual"], "bootstrap":{"type":"circular temporal block","block_sessions":21,"replications":200,"seed":42}},
        "checks": {"assets":10, "usable_observations":41050, "zero_state_observations":zero_count, "quality_checks_all_true":True, "future_outcomes_after_decision":True, "causal_perturbation":"Changing only post-cut prices left inputs and states through the cut unchanged."},
        "environment": {"python":sys.version, "pandas":pd.__version__, "platform":platform.platform()},
        "runner":status,
        "limitations":["This hypothesis was proposed after Lab 11 and is exploratory.", "Overlap and cross-ETF dependence preclude independent-observation interpretation.", "The 63d and 126d-aligned outcomes are algebraically related within sign states.", "Association does not establish causality or justify an input feature."],
    }
    (PACKAGE / "REVIEW_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    package_hashes = {str(path.relative_to(PACKAGE)).replace("\\", "/"):sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    (PACKAGE / "SHA256SUMS.json").write_text(json.dumps(package_hashes, indent=2), encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file(): archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None and all("\\" not in name for name in archive.namelist())
    print(json.dumps({"package":str(PACKAGE), "archive":str(ARCHIVE), "archive_sha256":sha256(ARCHIVE)}, indent=2))


if __name__ == "__main__":
    main()
