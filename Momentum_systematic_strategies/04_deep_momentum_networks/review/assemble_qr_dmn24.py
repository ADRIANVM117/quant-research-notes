"""Validate and package QR-DMN-24 volatility-information review."""
import hashlib,json,os,shutil,zipfile
from datetime import datetime,timezone
from pathlib import Path
import nbformat
import pandas as pd
ROOT=Path(__file__).resolve().parents[3];DMN=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks";RUN=DMN/"review"/"qr_dmn24_run";NOTEBOOK=DMN/"notebooks"/"17_volatility_forecast_errors.ipynb";EXECUTED=RUN/"17_volatility_forecast_errors.executed.ipynb";PACKAGE=ROOT/"QR-DMN-24-volatility-information-review";ARCHIVE=ROOT/"QR-DMN-24-volatility-information-review.zip"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def copy(a,b):b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(a,b)
def table(x,d=4):
 lines=["| "+" | ".join(x.columns)+" |","| "+" | ".join(["---"]*len(x.columns))+" |"]
 for r in x.itertuples(index=False,name=None):lines.append("| "+" | ".join(f"{v:.{d}f}" if isinstance(v,float) else str(v) for v in r)+" |")
 return "\n".join(lines)
def main():
 if PACKAGE.exists() or ARCHIVE.exists():raise FileExistsError("Refusing to overwrite QR-DMN-24 package")
 status=json.loads((RUN/"runner_status.json").read_text(encoding="utf-8"));meta=json.loads((RUN/"analysis_metadata.json").read_text(encoding="utf-8"));assert status["state"]=="completed" and status["exit_code"]==0 and meta["lambda"]==.94 and meta["future_horizon_sessions"]==21
 panel=pd.read_csv(RUN/"results"/"causal_variance_surprise_panel.csv");full=pd.read_csv(RUN/"results"/"full_sample_associations.csv");period=pd.read_csv(RUN/"results"/"associations_by_asset_period.csv");persist=pd.read_csv(RUN/"results"/"surprise_persistence.csv");high=pd.read_csv(RUN/"results"/"high_future_volatility_descriptives.csv");checks=pd.read_csv(RUN/"results"/"verification_checks.csv")
 assert len(panel)==41050 and panel.groupby("asset").size().eq(4105).all() and len(full)==20 and len(period)==60 and len(persist)==10 and checks.result.all()
 assert panel[["prior_variance","posterior_variance","variance_surprise","future_vol_21","future_drawdown_loss_21"]].notna().all().all() and (panel.prior_variance>0).all()
 nb=nbformat.read(EXECUTED,as_version=4);code=[c for c in nb.cells if c.cell_type=="code"];assert len(code)==3 and all(c.execution_count is not None for c in code) and not any(o.output_type=="error" for c in code for o in c.get("outputs",[]))
 PACKAGE.mkdir();copy(EXECUTED,NOTEBOOK);copy(EXECUTED,PACKAGE/"notebooks"/NOTEBOOK.name)
 for p in (RUN/"results").glob("*.csv"):copy(p,PACKAGE/"results"/p.name)
 for p in (RUN/"figures").glob("*.png"):copy(p,PACKAGE/"figures"/p.name)
 for p in [RUN/"analysis_metadata.json",RUN/"runner_status.json",DMN/"review"/"run_qr_dmn24.py",DMN/"review"/"create_qr_dmn24_notebook.py",DMN/"review"/"execute_qr_dmn24_notebook.py",Path(__file__)]:copy(p,PACKAGE/("logs" if p.parent==RUN else "scripts")/p.name)
 summary="# QR-DMN-24 - Volatility Forecast Errors and Conditional Risk\n\nExploratory risk-information diagnostic. The causal variance surprise is `r_t^2 / prior_variance_t - 1`; outcomes begin at t+1 and span 21 sessions. No neural model, return signal or strategy was fitted.\n\n## Full-sample conditional associations\n\n"+table(full)+"\n\n## Surprise magnitude and persistence\n\n"+table(persist)+"\n\nPositive surprise betas for future volatility indicate conditional risk association after controlling for momentum 126d and EWMA forecast volatility. They do not imply directional return prediction or alpha. HAC estimates are descriptive because outcomes overlap and ETFs are correlated.\n"
 (PACKAGE/"RESULTS_SUMMARY.md").write_text(summary,encoding="utf-8")
 manifest={"review":"QR-DMN-24-volatility-information-review","created_utc":datetime.now(timezone.utc).isoformat(),"scope":"Causal EWMA variance-surprise diagnostic across ten frozen-panel ETFs; no strategy or model training.","panel_hashes":meta["panel_hashes"],"assets":meta["assets"],"definition":meta["surprise"],"lambda":.94,"horizon_sessions":21,"controls":meta["conditional_controls"],"uncertainty":meta["uncertainty"],"checks":checks.to_dict(orient="records"),"limitations":["Variance surprise uses realised same-day return after its forecast and is not known before that return.","Future 21-session outcomes overlap; HAC is descriptive rather than confirmatory.","Cross-ETF correlations preclude treating ten asset estimates as independent tests.","2024-2026 remains exploratory."]}
 (PACKAGE/"REVIEW_MANIFEST.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
 sums={p.relative_to(PACKAGE).as_posix():sha(p) for p in sorted(PACKAGE.rglob("*")) if p.is_file()};(PACKAGE/"SHA256SUMS.json").write_text(json.dumps(sums,indent=2),encoding="utf-8")
 with zipfile.ZipFile(ARCHIVE,"x",compression=zipfile.ZIP_DEFLATED) as z:
  for p in sorted(PACKAGE.rglob("*")):
   if p.is_file():z.write(p,p.relative_to(ROOT).as_posix())
 with zipfile.ZipFile(ARCHIVE) as z:assert z.testzip() is None and all("\\" not in n for n in z.namelist())
 print(json.dumps({"archive":str(ARCHIVE),"sha256":sha(ARCHIVE),"files":len(sums)},indent=2))
if __name__=="__main__":main()
