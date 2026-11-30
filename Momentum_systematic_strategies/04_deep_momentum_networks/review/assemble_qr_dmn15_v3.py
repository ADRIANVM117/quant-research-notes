"""Construye el paquete de revisión QR-DMN-15 v3 a partir de la única ejecución registrada."""
from __future__ import annotations
import hashlib, json, math, os, platform, shutil, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path
import nbformat
import numpy as np
import pandas as pd
import torch
ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = BASE / "review" / "qr_dmn15_v3_run"
NOTEBOOK = BASE / "notebooks" / "08_history_diversity_factorial.ipynb"
EXECUTED = RUN / "08_history_diversity_factorial.executed.ipynb"
PACKAGE = ROOT / "QR-DMN-15-history-diversity-review-v3"
ARCHIVE = ROOT / "QR-DMN-15-history-diversity-review-v3.zip"
DATA = ROOT / "Momentum_systematic_strategies" / "data" / "gold_versions" / "dmn_historical_2010_v1"
DATA_FILES = ["main_adjusted_close.parquet", "main_simple_returns.parquet", "main_log_returns.parquet"]
EXPECTED = {"main_adjusted_close.parquet":"468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a","main_simple_returns.parquet":"a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293","main_log_returns.parquet":"39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e"}

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def write_atomic(path, text):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)

def metrics(frame):
    returns = frame.net.to_numpy()
    nav = np.r_[1.0, np.cumprod(1 + returns)]
    deviation = returns.std(ddof=0)
    return pd.Series({"net_compound_return_pct":(nav[-1]-1)*100,"net_sharpe":returns.mean()/max(deviation,1e-8)*math.sqrt(252),"annualized_volatility_pct":deviation*math.sqrt(252)*100,"max_drawdown_pct":(nav/np.maximum.accumulate(nav)-1).min()*100,"mean_exposure_pct":frame.position.mean()*100,"total_turnover":frame.turnover.sum(),"total_costs_pct":frame.costs.sum()*100})

def markdown_table(frame):
    columns = list(frame.columns)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return "\n".join(lines)

def main():
    status = json.loads((RUN / "runner_status.json").read_text(encoding="utf-8"))
    if status["state"] != "completed" or status["exit_code"] != 0:
        raise RuntimeError(f"Run not complete: {status}")
    csvs = sorted(RUN.glob("condition_*_cycle_*.csv"))
    if len(csvs) != 12:
        raise RuntimeError("Expected 12 intermediate CSVs")
    notebook = nbformat.read(EXECUTED, as_version=4)
    code = [cell for cell in notebook.cells if cell.cell_type == "code"]
    if not all(cell.execution_count is not None for cell in code):
        raise RuntimeError("Missing execution count")
    if any(output.output_type == "error" for cell in code for output in cell.get("outputs", [])):
        raise RuntimeError("Notebook has error output")
    frozen_hashes = {name:sha256(DATA / name) for name in DATA_FILES}
    if frozen_hashes != EXPECTED:
        raise RuntimeError("Frozen panel hash mismatch")
    data_manifest = json.loads((DATA / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    daily = pd.concat((pd.read_csv(path, parse_dates=["decision_date","return_date"]) for path in csvs), ignore_index=True).sort_values(["condition","strategy","return_date"]).reset_index(drop=True)
    if daily.duplicated(["condition","strategy","return_date"]).any():
        raise RuntimeError("Duplicate strategy return date")
    if not np.allclose(daily.net, daily.gross-daily.costs):
        raise RuntimeError("net != gross - costs")
    sessions = {"2024":252,"2025":250,"2026":221}
    counts = daily.groupby(["condition","cycle","strategy"]).size()
    if any(counts.loc[key] != sessions[str(key[1])] for key in counts.index):
        raise RuntimeError("Unexpected session count")
    overall = daily.groupby(["condition","strategy"], sort=False).apply(metrics, include_groups=False).reset_index()
    annual = daily.groupby(["condition","cycle","strategy"], sort=False).apply(metrics, include_groups=False).reset_index()
    base = daily.loc[daily.strategy=="TSMOM",["condition","return_date","gross","costs","net","position"]].rename(columns=lambda x: "base_"+x if x not in ["condition","return_date"] else x)
    comparison = daily.loc[daily.strategy!="TSMOM"].merge(base,on=["condition","return_date"],validate="many_to_one")
    comparison["mean_daily_net_difference_bps"] = (comparison.net-comparison.base_net)*10000
    comparison["gross_difference_sum_component_pct"] = (comparison.gross-comparison.base_gross)*100
    comparison["cost_difference_sum_component_pct"] = (comparison.costs-comparison.base_costs)*100
    comparison["exposure_difference"] = comparison.position-comparison.base_position
    attribution = comparison.groupby(["condition","strategy"]).agg(mean_daily_net_difference_bps=("mean_daily_net_difference_bps","mean"),gross_difference_sum_pct=("gross_difference_sum_component_pct","sum"),cost_difference_sum_pct=("cost_difference_sum_component_pct","sum"),mean_exposure_difference=("exposure_difference","mean")).reset_index()
    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    (PACKAGE/"notebooks").mkdir(parents=True)
    (PACKAGE/"results").mkdir()
    (PACKAGE/"logs").mkdir()
    (PACKAGE/"scripts").mkdir()
    shutil.copy2(EXECUTED, NOTEBOOK)
    shutil.copy2(EXECUTED, PACKAGE/"notebooks"/NOTEBOOK.name)
    for path in csvs:
        shutil.copy2(path, PACKAGE/"results"/path.name)
    overall.to_csv(PACKAGE/"results"/"metrics_by_condition_strategy.csv",index=False)
    annual.to_csv(PACKAGE/"results"/"metrics_by_condition_cycle_strategy.csv",index=False)
    attribution.to_csv(PACKAGE/"results"/"economic_attribution_vs_tsmom.csv",index=False)
    for path in [RUN/"runner_status.json",RUN/"progress.json",RUN/"persistence_fixture.executed.ipynb"]:
        shutil.copy2(path,PACKAGE/"logs"/path.name)
    for path in [BASE/"review"/"run_qr_dmn15_v3.py",BASE/"review"/"test_qr_dmn15_v3_persistence.py",BASE/"review"/"patch_qr_dmn15_v3.py",BASE/"review"/"move_qr_dmn15_v3_helpers.py",BASE/"review"/"fix_qr_dmn15_v3_fixture.py",Path(__file__)]:
        shutil.copy2(path,PACKAGE/"scripts"/path.name)
    summary = ["# QR-DMN-15 v3 — Results summary","","Una única ejecución de la especificación congelada. Los resultados son exploratorios; XLF y 2024–2026 ya habían sido examinados.","","## Métricas agregadas (723 sesiones por condición y estrategia)","",markdown_table(overall.round(4)),"","## Métricas por ciclo","",markdown_table(annual.round(4)),"","## Atribución frente a TSMOM","",markdown_table(attribution.round(4)),"","La identidad diaria net = gross - costs fue conciliada. El primer retorno de 2024 permanece en efectivo; 2025 y 2026 heredan posición sin turnover ficticio."]
    write_atomic(PACKAGE/"RESULTS_SUMMARY.md","\n".join(summary)+"\n")
    head = os.popen("git rev-parse HEAD").read().strip()
    branch = os.popen("git branch --show-current").read().strip()
    hashes = {str(path.relative_to(PACKAGE)).replace("\\","/"):sha256(path) for path in sorted(PACKAGE.rglob("*")) if path.is_file()}
    review = {"review":"QR-DMN-15-history-diversity-review-v3","created_utc":datetime.now(timezone.utc).isoformat(),"branch":branch,"head":head,"execution":status,"specification":{"seed":42,"epochs":80,"learning_rate":0.01,"turnover_cost":0.0005,"lookback":63,"residual_limit":0.20,"evaluation_return_dates":["2024-01-02","2026-11-17"],"trainings":24},"integrity":{"panel_version":data_manifest.get("dataset_version","dmn_historical_2010_v1"),"frozen_panel_sha256":frozen_hashes,"expected_sha256":EXPECTED,"intermediate_csv":12,"return_sessions_per_strategy_condition":723,"uniqueness_key":["condition","strategy","return_date"],"notebook_code_cells_with_execution_count":len(code)},"environment":{"python":sys.version,"torch":torch.__version__,"platform":platform.platform()},"limitations":["No es validación confirmatoria: XLF, activos y 2024–2026 ya fueron examinados.","El paquete no incluye Parquet ni credenciales.","Los ETFs correlacionados no se tratan como observaciones independientes."],"file_sha256_before_manifest":hashes}
    write_atomic(PACKAGE/"REVIEW_MANIFEST.json",json.dumps(review,indent=2,ensure_ascii=False)+"\n")
    human = ["# QR-DMN-15 v3 — Review manifest","",f"- Rama: {branch}",f"- HEAD: {head}",f"- Ejecutor: {status['state']}; exit code {status['exit_code']}; duración {status['elapsed_seconds']} segundos.",f"- Entorno: Python {sys.version.split()[0]}; PyTorch {torch.__version__}.","- Pruebas: fixture de persistencia ejecutado; fixture de posiciones puente y unicidad por (strategy, return_date) incluido y ejecutado dentro de la notebook.","- Causalidad: retorno inicial 2024 en efectivo; puentes 2025/2026 con posición heredada sin coste.","- Integridad: tres matrices del panel congelado verificadas por SHA-256.","- Contenido: notebook ejecutada, CSV por condición/ciclo, logs, scripts y tablas; sin Parquet ni credenciales.","","## Hashes del panel congelado",""] + [f"- {key}: {value}" for key,value in frozen_hashes.items()]
    write_atomic(PACKAGE/"REVIEW_MANIFEST.md","\n".join(human)+"\n")
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                archive.write(path,arcname=(PACKAGE.name/path.relative_to(PACKAGE)).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None
        assert all("\\" not in name for name in archive.namelist())
    print(json.dumps({"archive":str(ARCHIVE),"archive_sha256":sha256(ARCHIVE),"files":len([p for p in PACKAGE.rglob("*") if p.is_file()]),"rows":len(daily)},indent=2))
if __name__ == "__main__":
    main()

