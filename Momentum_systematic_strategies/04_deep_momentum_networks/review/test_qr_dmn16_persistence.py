from pathlib import Path
import nbformat
from nbclient import NotebookClient
ROOT=Path(__file__).resolve().parents[3]
source=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"notebooks"/"09_training_stability.ipynb"
out=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"/"review"/"qr_dmn16_run"/"persistence_fixture.executed.ipynb"
nb=nbformat.read(source,as_version=4)
end=next(i for i,c in enumerate(nb.cells) if c.get("id")=="persistence")
nb.cells=nb.cells[:end+1]
NotebookClient(nb,timeout=300,kernel_name="python3",resources={"metadata":{"path":str(source.parent)}}).execute()
code=[c for c in nb.cells if c.cell_type=="code"]
assert all(c.execution_count is not None for c in code)
assert any("Persistencia y continuidad económica: OK" in o.get("text","") for o in code[-1].outputs)
nbformat.write(nb,out)
print("PERSISTENCE_FIXTURE_OK",out)

