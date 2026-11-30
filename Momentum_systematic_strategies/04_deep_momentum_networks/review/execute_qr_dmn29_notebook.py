"""Execute QR-DMN-29 and atomically persist its outputs."""
import os
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "22_cross_asset_risk_information.ipynb"
temporary = TARGET.with_suffix(".executing.ipynb")
nb = nbformat.read(TARGET, as_version=4)
NotebookClient(nb, timeout=120, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}}).execute(cwd=str(ROOT))
nbformat.write(nb, temporary)
os.replace(temporary, TARGET)
print(TARGET)
