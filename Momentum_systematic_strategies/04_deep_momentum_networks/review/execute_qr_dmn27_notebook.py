"""Execute QR-DMN-27 and persist the notebook outputs."""
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
SOURCE = DMN / "notebooks" / "20_sharpe_loss_diagnostics.ipynb"
TARGET = DMN / "review" / "qr_dmn27_run" / "20_sharpe_loss_diagnostics.executed.ipynb"

notebook = nbformat.read(SOURCE, as_version=4)
client = NotebookClient(notebook, timeout=180, kernel_name="python3", resources={"metadata":{"path":str(ROOT)}})
client.execute()
TARGET.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, TARGET)
print(TARGET)
