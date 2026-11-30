import json, os, time, traceback
from datetime import datetime, timezone
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT=Path(__file__).resolve().parents[3]
NB=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"09_training_stability.ipynb"
RUN=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"review"/"qr_dmn16_run"
RUN.mkdir(parents=True,exist_ok=True)
def atomic(path,text):
    temp=path.with_name(path.name+".tmp");temp.write_text(text,encoding="utf-8");os.replace(temp,path)
def status(state,**extra):
    atomic(RUN/"runner_status.json",json.dumps({"state":state,"timestamp_utc":datetime.now(timezone.utc).isoformat(),"pid":os.getpid(),**extra},indent=2,default=str))
def main():
    begun=time.monotonic();status("running",notebook=str(NB.relative_to(ROOT)))
    notebook=nbformat.read(NB,as_version=4)
    try:
        client=NotebookClient(notebook,timeout=None,kernel_name="python3",resources={"metadata":{"path":str(NB.parent)}},allow_errors=False)
        client.execute()
        code=[c for c in notebook.cells if c.cell_type=="code"]
        if not all(c.execution_count is not None for c in code):raise RuntimeError("Missing execution count")
        if any(o.output_type=="error" for c in code for o in c.get("outputs",[])):raise RuntimeError("Notebook error output")
        temp=RUN/"09_training_stability.executed.tmp.ipynb";final=RUN/"09_training_stability.executed.ipynb"
        nbformat.write(notebook,temp);os.replace(temp,final)
        status("completed",exit_code=0,elapsed_seconds=round(time.monotonic()-begun,3),executed_notebook=str(final.relative_to(ROOT)))
        return 0
    except Exception:
        atomic(RUN/"error_traceback.txt",traceback.format_exc())
        temp=RUN/"09_training_stability.partial.tmp.ipynb";final=RUN/"09_training_stability.partial.ipynb"
        nbformat.write(notebook,temp);os.replace(temp,final)
        status("failed",exit_code=1,elapsed_seconds=round(time.monotonic()-begun,3),traceback_file="error_traceback.txt")
        return 1
if __name__=="__main__":raise SystemExit(main())

