"""Execute and retain QR-DMN-24 notebook outputs."""
import os, traceback
from pathlib import Path
import nbformat
from nbclient import NotebookClient
ROOT=Path(__file__).resolve().parents[3]; DMN=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"; NOTEBOOK=DMN/"notebooks"/"17_volatility_forecast_errors.ipynb"; RUN=DMN/"review"/"qr_dmn24_run"
def main():
    runtime=RUN/"jupyter_runtime";runtime.mkdir(parents=True,exist_ok=True);os.environ["JUPYTER_RUNTIME_DIR"]=str(runtime);nb=nbformat.read(NOTEBOOK,as_version=4)
    try:
        NotebookClient(nb,timeout=None,kernel_name="python3",resources={"metadata":{"path":str(NOTEBOOK.parent)}}).execute();code=[c for c in nb.cells if c.cell_type=="code"];assert all(c.execution_count is not None for c in code);assert not any(o.output_type=="error" for c in code for o in c.get("outputs",[]));tmp,final=RUN/"17_volatility_forecast_errors.executed.tmp.ipynb",RUN/"17_volatility_forecast_errors.executed.ipynb";nbformat.write(nb,tmp);os.replace(tmp,final)
    except Exception:
        (RUN/"notebook_error_traceback.txt").write_text(traceback.format_exc(),encoding="utf-8");raise
if __name__=="__main__":main()
