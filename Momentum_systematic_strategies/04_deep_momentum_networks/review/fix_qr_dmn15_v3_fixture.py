from pathlib import Path
import nbformat
root = Path(__file__).resolve().parents[3]
path = root / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"
nb = nbformat.read(path, as_version=4)
fixture = next(c for c in nb.cells if c.get("id") == "temporal-fixtures")
fixture.source = fixture.source.replace("np.array([0.8, 0.8]), 0.0", "np.array([0.8, 0.8, 0.8, 0.8]), 0.0")
fixture.source = fixture.source.replace("np.array([0.3, 0.3]), carried", "np.array([0.3, 0.3, 0.3, 0.3]), carried")
nbformat.write(nb, path)

