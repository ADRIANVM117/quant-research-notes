from pathlib import Path
import nbformat

root = Path(__file__).resolve().parents[3]
path = root / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"
nb = nbformat.read(path, as_version=4)
models = next(c for c in nb.cells if c.get("id") == "models")
walk = next(c for c in nb.cells if c.get("id") == "walk-forward")
start = walk.source.index("RUN_DIR=")
end = walk.source.index("def run_condition")
helpers = walk.source[start:end]
walk.source = walk.source[:start] + walk.source[end:]
if "def economic_rows(" not in models.source:
    models.source += "\n\n" + helpers
nbformat.write(nb, path)

