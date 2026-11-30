"""Execute QR-DMN-26 and persist the audited notebook output."""
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
SOURCE = DMN / "notebooks" / "19_factor_conditioned_momentum_risk.ipynb"
TARGET = DMN / "review" / "qr_dmn26_run_v4" / "19_factor_conditioned_momentum_risk.executed.ipynb"

notebook = nbformat.read(SOURCE, as_version=4)
client = NotebookClient(notebook, timeout=180, kernel_name="python3", resources={"metadata":{"path":str(ROOT)}})
client.execute()
TARGET.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, TARGET)
print(TARGET)
