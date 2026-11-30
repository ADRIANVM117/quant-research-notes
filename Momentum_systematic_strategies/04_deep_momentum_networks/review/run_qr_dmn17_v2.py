"""Execute the corrected Lab 10 diagnostic and retain durable evidence."""
import json
import os
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "10_path_dependence_diagnostics.ipynb"
RUN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "review" / "qr_dmn17_v2_run"
RUN.mkdir(parents=True, exist_ok=True)
RUNTIME = RUN / "jupyter_runtime"
RUNTIME.mkdir(exist_ok=True)
os.environ["JUPYTER_RUNTIME_DIR"] = str(RUNTIME)


def atomic(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def status(state: str, **extra: object) -> None:
    payload = {"state": state, "timestamp_utc": datetime.now(timezone.utc).isoformat(), "pid": os.getpid(), **extra}
    atomic(RUN / "runner_status.json", json.dumps(payload, indent=2, default=str))


def main() -> int:
    begun = time.monotonic()
    status("running", notebook=str(NOTEBOOK.relative_to(ROOT)))
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    try:
        NotebookClient(
            notebook,
            timeout=None,
            kernel_name="python3",
            resources={"metadata": {"path": str(NOTEBOOK.parent)}},
            allow_errors=False,
        ).execute()
        code_cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
        if not all(cell.execution_count is not None for cell in code_cells):
            raise RuntimeError("Missing execution count in corrected Lab 10")
        if any(output.output_type == "error" for cell in code_cells for output in cell.get("outputs", [])):
            raise RuntimeError("Notebook error output")
        temporary = RUN / "10_path_dependence_diagnostics.executed.tmp.ipynb"
        final = RUN / "10_path_dependence_diagnostics.executed.ipynb"
        nbformat.write(notebook, temporary)
        os.replace(temporary, final)
        status("completed", exit_code=0, elapsed_seconds=round(time.monotonic() - begun, 3), executed_notebook=str(final.relative_to(ROOT)))
        return 0
    except Exception:
        atomic(RUN / "error_traceback.txt", traceback.format_exc())
        temporary = RUN / "10_path_dependence_diagnostics.partial.tmp.ipynb"
        final = RUN / "10_path_dependence_diagnostics.partial.ipynb"
        nbformat.write(notebook, temporary)
        os.replace(temporary, final)
        status("failed", exit_code=1, elapsed_seconds=round(time.monotonic() - begun, 3), traceback_file="error_traceback.txt")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
