"""Execute the QR-DMN-28 notebook and persist outputs atomically."""
import os
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "21_cash_carry_sensitivity.ipynb"
temporary = TARGET.with_suffix(".executing.ipynb")
nb = nbformat.read(TARGET, as_version=4)
client = NotebookClient(nb, timeout=120, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}})
client.execute(cwd=str(ROOT))
nbformat.write(nb, temporary)
os.replace(temporary, TARGET)
print(TARGET)
