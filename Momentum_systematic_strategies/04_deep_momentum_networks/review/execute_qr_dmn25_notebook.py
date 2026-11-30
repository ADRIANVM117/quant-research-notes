"""Execute the QR-DMN-25 notebook and persist its outputs separately."""
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
DMN = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks"
SOURCE = DMN / "notebooks" / "18_incremental_volatility_information.ipynb"
TARGET = DMN / "review" / "qr_dmn25_run_v2" / "18_incremental_volatility_information.executed.ipynb"

notebook = nbformat.read(SOURCE, as_version=4)
client = NotebookClient(notebook, timeout=180, kernel_name="python3", resources={"metadata":{"path":str(ROOT)}})
client.execute()
TARGET.parent.mkdir(parents=True, exist_ok=True)
nbformat.write(notebook, TARGET)
print(TARGET)
