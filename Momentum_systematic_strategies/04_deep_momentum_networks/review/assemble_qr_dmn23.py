"""Validate and package QR-DMN-23 risk-comparable attribution."""
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
import nbformat
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
RUN = DMN / "review" / "qr_dmn23_run_v2"
SOURCE20, SOURCE22 = DMN / "review" / "qr_dmn20_run", DMN / "review" / "qr_dmn22_run"
NOTEBOOK, EXECUTED = DMN / "notebooks" / "16_risk_comparable_attribution.ipynb", RUN / "16_risk_comparable_attribution.executed.ipynb"
PACKAGE, ARCHIVE = ROOT / "QR-DMN-23-risk-comparable-review", ROOT / "QR-DMN-23-risk-comparable-review.zip"

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()
def copy(source,target): target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
def table(frame,digits=4):
    lines=["| "+" | ".join(frame.columns)+" |","| "+" | ".join(["---"]*len(frame.columns))+" |"]
    for row in frame.itertuples(index=False,name=None): lines.append("| "+" | ".join(f"{x:.{digits}f}" if isinstance(x,float) else str(x) for x in row)+" |")
    return "\n".join(lines)

def main():
    if PACKAGE.exists() or ARCHIVE.exists(): raise FileExistsError("Refusing to overwrite QR-DMN-23 package")
    status=json.loads((RUN/"runner_status.json").read_text(encoding="utf-8")); meta=json.loads((RUN/"analysis_metadata.json").read_text(encoding="utf-8"))
    assert status["state"]=="completed" and status["exit_code"]==0 and meta["risk_target_annual_pct"]==12.0
    daily=pd.read_csv(RUN/"results"/"risk_comparable_daily.csv"); risk=pd.read_csv(RUN/"results"/"risk_calibration.csv"); metrics=pd.read_csv(RUN/"results"/"metrics_original_and_risk_comparable.csv"); state=pd.read_csv(RUN/"results"/"risk_comparable_attribution_by_state.csv"); pairs=pd.read_csv(RUN/"results"/"lstm_vs_constant_paired_daily.csv"); checks=pd.read_csv(RUN/"results"/"verification_checks.csv")
    assert len(daily)==4338 and checks.result.all() and daily.groupby(["strategy","seed"]).size().eq(723).all() and not daily.duplicated(["strategy","seed","return_date"]).any()
    assert daily.position.between(0,1).all() and (daily.loc[daily.is_bridge,["turnover","costs"]].abs()<=1e-15).all().all()
    assert len(risk)==18 and len(pairs)==3 and (risk.precycle_capped_forecast_vol_pct<=12.000001).all()
    original=metrics.loc[metrics.comparison=="original"].set_index(["strategy","seed"])
    expected={("TSMOM","shared"):21.2144,("Constant","shared"):25.5339,("State","shared"):25.6080,("LSTM","42"):30.1989,("LSTM","101"):31.0819,("LSTM","202"):26.0777}
    for key,value in expected.items(): assert abs(float(original.loc[key,"compound_net_pct"])-value)<1e-3
    nb=nbformat.read(EXECUTED,as_version=4); code=[c for c in nb.cells if c.cell_type=="code"]
    assert len(code)==3 and all(c.execution_count is not None for c in code) and not any(o.output_type=="error" for c in code for o in c.get("outputs",[]))
    PACKAGE.mkdir(); copy(EXECUTED,NOTEBOOK); copy(EXECUTED,PACKAGE/"notebooks"/NOTEBOOK.name)
    for p in (RUN/"results").glob("*.csv"): copy(p,PACKAGE/"results"/p.name)
    for p in (RUN/"figures").glob("*.png"): copy(p,PACKAGE/"figures"/p.name)
    for p in [RUN/"analysis_metadata.json",RUN/"runner_status.json",DMN/"review"/"run_qr_dmn23.py",DMN/"review"/"create_qr_dmn23_notebook.py",DMN/"review"/"execute_qr_dmn23_notebook.py",Path(__file__)]: copy(p,PACKAGE/("logs" if p.parent==RUN else "scripts")/p.name)
    compact=metrics.loc[metrics.comparison=="risk_comparable",["strategy","seed","compound_net_pct","sharpe_net","annual_vol_pct","max_drawdown_pct","mean_exposure_pct","turnover_total","costs_total_pct"]]
    risk_avg=risk.groupby("strategy",as_index=False).mean(numeric_only=True)
    summary="""# QR-DMN-23 - Risk-Comparable Policy Attribution

Secondary exploratory comparison of frozen QR-DMN-20/22 policy paths. No neural network or control was retrained. A cycle-specific scale is calibrated exclusively from pre-cycle XLF policy positions and causal EWMA volatility forecasts, then clipped to [0,1]. The cap means the target risk cannot always be reached.

## Risk-comparable economic metrics

"""+table(compact)+"""

## Mean pre-cycle risk calibration

"""+table(risk_avg)+"""

## Attribution by baseline state

"""+table(state)+"""

The paired LSTM-constant comparison remains seed-sensitive. Scaling makes the exposure level more comparable but cannot identify a causal temporal alpha: residual timing, costs, the cap and prior selection of XLF remain material limitations.
"""
    (PACKAGE/"RESULTS_SUMMARY.md").write_text(summary,encoding="utf-8")
    manifest={"review":"QR-DMN-23-risk-comparable-review","created_utc":datetime.now(timezone.utc).isoformat(),"scope":"Causal pre-cycle risk scaling of frozen TSMOM, Constant and chronological LSTM policy paths.","panel_hashes":meta["panel_hashes"],"target_annual_pct":12.0,"scaling":meta["scaling"],"sources":{"qr_dmn20_daily_sha256":sha(SOURCE20/"results"/"daily_all.csv"),"qr_dmn22_daily_sha256":sha(SOURCE22/"results"/"daily_results.csv"),"lstm_reused":3},"checks":checks.to_dict(orient="records"),"limitations":["Risk proxy is an EWMA forecast, not realised ex ante volatility.","The 1x cap can prevent the target from being attained.","2024-2026 and XLF were previously examined; this remains exploratory.","Risk scaling does not causally identify temporal alpha."]}
    (PACKAGE/"REVIEW_MANIFEST.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    sums={p.relative_to(PACKAGE).as_posix():sha(p) for p in sorted(PACKAGE.rglob("*")) if p.is_file()}; (PACKAGE/"SHA256SUMS.json").write_text(json.dumps(sums,indent=2),encoding="utf-8")
    with zipfile.ZipFile(ARCHIVE,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(PACKAGE.rglob("*")):
            if p.is_file(): z.write(p,p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as z: assert z.testzip() is None and all("\\" not in name for name in z.namelist())
    print(json.dumps({"archive":str(ARCHIVE),"sha256":sha(ARCHIVE),"files":len(sums)},indent=2))
if __name__=="__main__": main()
