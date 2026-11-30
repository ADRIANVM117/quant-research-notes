from pathlib import Path
import nbformat
from nbclient import NotebookClient

root = Path(__file__).resolve().parents[3]
source = root / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"
out = root / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "review" / "qr_dmn15_v3_run" / "persistence_fixture.executed.ipynb"
nb = nbformat.read(source, as_version=4)
index = next(i for i, cell in enumerate(nb.cells) if cell.get("id") == "temporal-fixtures")
nb.cells = nb.cells[:index + 1]
client = NotebookClient(nb, timeout=300, kernel_name="python3", resources={"metadata": {"path": str(source.parent)}})
client.execute()
code = [cell for cell in nb.cells if cell.cell_type == "code"]
assert all(cell.execution_count is not None for cell in code)
assert any("Fixtures temporales y de unicidad por estrategia: OK" in output.get("text", "") for output in code[-1].outputs)
nbformat.write(nb, out)
print(f"PERSISTENCE_FIXTURE_OK code_cells={len(code)} output={out}")

