from pathlib import Path
import nbformat
root = Path(__file__).resolve().parents[3]
path = root / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"
nb = nbformat.read(path, as_version=4)
first_code = next(c for c in nb.cells if c.cell_type == "code")
if "import json" not in first_code.source:
    first_code.source = "import json\n" + first_code.source
nbformat.write(nb, path)

