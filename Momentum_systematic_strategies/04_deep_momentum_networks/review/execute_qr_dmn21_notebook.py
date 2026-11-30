"""Execute the QR-DMN-21 report notebook and retain outputs atomically."""
import os
import traceback
from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
NOTEBOOK = DMN / "notebooks" / "14_residual_saturation_diagnostics.ipynb"
RUN = DMN / "review" / "qr_dmn21_run"
RUNTIME = RUN / "jupyter_runtime"


def main():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    os.environ["JUPYTER_RUNTIME_DIR"] = str(RUNTIME)
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    try:
        NotebookClient(notebook, timeout=None, kernel_name="python3", resources={"metadata": {"path": str(NOTEBOOK.parent)}}).execute()
        code = [cell for cell in notebook.cells if cell.cell_type == "code"]
        assert all(cell.execution_count is not None for cell in code)
        assert not any(output.output_type == "error" for cell in code for output in cell.get("outputs", []))
        temporary = RUN / "14_residual_saturation_diagnostics.executed.tmp.ipynb"
        final = RUN / "14_residual_saturation_diagnostics.executed.ipynb"
        nbformat.write(notebook, temporary)
        os.replace(temporary, final)
    except Exception:
        (RUN / "notebook_error_traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
