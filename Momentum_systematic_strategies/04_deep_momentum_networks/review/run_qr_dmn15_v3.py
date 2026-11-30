"""Ejecutor persistente y auditable para QR-DMN-15 v3."""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"
RUN_DIR = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "review" / "qr_dmn15_v3_run"
RUN_DIR.mkdir(parents=True, exist_ok=True)

def atomic_text(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)

def status(state: str, **extra: object) -> None:
    record = {
        "state": state,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "pid": os.getpid(),
        **extra,
    }
    atomic_text(RUN_DIR / "runner_status.json", json.dumps(record, indent=2, default=str))

def main() -> int:
    started = time.monotonic()
    status("running", notebook=str(NOTEBOOK.relative_to(ROOT)))
    try:
        notebook = nbformat.read(NOTEBOOK, as_version=4)
        client = NotebookClient(
            notebook,
            timeout=None,
            kernel_name="python3",
            resources={"metadata": {"path": str(NOTEBOOK.parent)}},
            allow_errors=False,
        )
        client.execute()
        executed_cells = [cell for cell in notebook.cells if cell.cell_type == "code"]
        if not all(cell.execution_count is not None for cell in executed_cells):
            raise RuntimeError("Una o más celdas Python no conservaron execution_count.")
        if any(output.output_type == "error" for cell in executed_cells for output in cell.get("outputs", [])):
            raise RuntimeError("La notebook contiene una salida de error.")
        temporary = RUN_DIR / "08_history_diversity_factorial.executed.tmp.ipynb"
        final = RUN_DIR / "08_history_diversity_factorial.executed.ipynb"
        nbformat.write(notebook, temporary)
        os.replace(temporary, final)
        status("completed", exit_code=0, elapsed_seconds=round(time.monotonic() - started, 3),
               executed_notebook=str(final.relative_to(ROOT)))
        return 0
    except Exception:
        failure = traceback.format_exc()
        atomic_text(RUN_DIR / "error_traceback.txt", failure)
        try:
            temporary = RUN_DIR / "08_history_diversity_factorial.partial.tmp.ipynb"
            final = RUN_DIR / "08_history_diversity_factorial.partial.ipynb"
            nbformat.write(notebook, temporary)
            os.replace(temporary, final)
        except Exception:
            pass
        status("failed", exit_code=1, elapsed_seconds=round(time.monotonic() - started, 3),
               traceback_file="error_traceback.txt")
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

