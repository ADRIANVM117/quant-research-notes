"""Aplica la corrección mínima y añade persistencia auditable a Laboratorio 08."""
from pathlib import Path
import nbformat

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "08_history_diversity_factorial.ipynb"

def cell(nb, identifier):
    return next(item for item in nb.cells if item.get("id") == identifier)

def main():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    fixture = cell(notebook, "temporal-fixtures")
    fixture.source = '''# Las pruebas usan la misma función que construye los retornos de cada ciclo; no entrenan redes.
synthetic_rows = pd.DataFrame({
    "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2025-01-01", "2025-01-02"]),
    "return_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2025-01-02", "2025-01-03"]),
    "next_return": [0.01, -0.02, 0.03, 0.01],
})
first, carried = economic_rows(synthetic_rows, np.array([0, 1]), np.array([0.8, 0.8, 0.8, 0.8]), 0.0, np.array([0]), np.array([1]))
second, carried = economic_rows(synthetic_rows, np.array([2, 3]), np.array([0.3, 0.3, 0.3, 0.3]), carried, np.array([2]), np.array([3]))
assert first.loc[0, "position"] == 0 and first.loc[0, "costs"] == 0
assert second.loc[0, "position"] == 0.8 and second.loc[0, "costs"] == 0
assert second.loc[1, "turnover"] == abs(0.3 - 0.8)
assert np.isclose(second.loc[1, "net"], second.loc[1, "gross"] - second.loc[1, "costs"])
same_date = pd.DataFrame({"strategy": ["TSMOM", "Feedforward", "LSTM"], "return_date": [pd.Timestamp("2024-01-02")] * 3})
assert not same_date.duplicated(["strategy", "return_date"]).any()
bad_same_strategy = pd.concat([same_date, same_date.iloc[[0]]], ignore_index=True)
assert bad_same_strategy.duplicated(["strategy", "return_date"]).any()
print("Fixtures temporales y de unicidad por estrategia: OK")'''
    walk = cell(notebook, "walk-forward")
    source = walk.source
    source = source.replace("def run_condition(label,start,assets):", '''RUN_DIR=ROOT/'Momentum_systematic_strategies'/'04_deep_momentum_networks'/'review'/'qr_dmn15_v3_run'
RUN_DIR.mkdir(parents=True,exist_ok=True)

def atomic_csv(frame,path):
    temporary=path.with_name(path.name+'.tmp')
    frame.to_csv(temporary,index=False)
    temporary.replace(path)

def atomic_json(record,path):
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(record,indent=2,default=str),encoding='utf-8')
    temporary.replace(path)

def economic_rows(sample, indices, positions, previous, bridge, active):
    """PnL causal: puente heredado sin coste; después, primera posición nueva."""
    pieces=[]
    for subset, held, costed in ((bridge, np.full(len(bridge),previous), False), (active, positions[active], True)):
        if not len(subset):
            continue
        turnover=np.r_[abs(held[0]-previous),abs(np.diff(held))] if costed else np.zeros(len(subset))
        pieces.append(pd.DataFrame({'decision_date':sample.loc[subset,'date'].to_numpy(),'return_date':sample.loc[subset,'return_date'].to_numpy(),'position':held,'gross':held*sample.loc[subset,'next_return'].to_numpy(),'costs':COST*turnover,'turnover':turnover}))
        if costed:
            previous=held[-1]
    rows=pd.concat(pieces,ignore_index=True) if pieces else pd.DataFrame(columns=['decision_date','return_date','position','gross','costs','turnover'])
    rows['net']=rows.gross-rows.costs
    return rows,previous

def run_condition(label,start,assets):''')
    old = """        for strategy,pos in positions.items():
            for idx,held,costed in [(bridge,np.full(len(bridge),previous[strategy]),False),(active,pos[active],True)]:
                if not len(idx): continue
                turn=np.r_[abs(held[0]-previous[strategy]),abs(np.diff(held))] if costed else np.zeros(len(idx))
                parts.append(pd.DataFrame({'condition':label,'cycle':year,'strategy':strategy,'decision_date':xlf_sample.loc[idx,'date'].to_numpy(),'return_date':xlf_sample.loc[idx,'return_date'].to_numpy(),'position':held,'gross':held*xret[idx],'costs':COST*turn,'turnover':turn}))
                if costed: previous[strategy]=held[-1]
        schedule.append({'condition':label,'cycle':year,'training dates':len(train_dates),'excluded by removing XLF':len(train_dates-prior_with_xlf),'bridge returns':len(bridge),'first active decision':xlf_sample.loc[active,'date'].min().date()})"""
    new = """        cycle_parts=[]
        for strategy,pos in positions.items():
            sample=xlf_sample.copy()
            sample['next_return']=xret
            rows,previous[strategy]=economic_rows(sample,target,pos,previous[strategy],bridge,active)
            rows.insert(0,'strategy',strategy);rows.insert(0,'cycle',year);rows.insert(0,'condition',label)
            cycle_parts.append(rows)
        cycle_frame=pd.concat(cycle_parts,ignore_index=True)
        assert not cycle_frame.duplicated(['strategy','return_date']).any()
        atomic_csv(cycle_frame,RUN_DIR/f'condition_{label[0]}_cycle_{year}.csv')
        atomic_json({'condition':label,'cycle':year,'status':'completed','rows':len(cycle_frame),'strategies':sorted(cycle_frame.strategy.unique())},RUN_DIR/'progress.json')
        parts.append(cycle_frame)
        schedule.append({'condition':label,'cycle':year,'training dates':len(train_dates),'excluded by removing XLF':len(train_dates-prior_with_xlf),'bridge returns':len(bridge),'first active decision':xlf_sample.loc[active,'date'].min().date()})"""
    if old not in source:
        raise RuntimeError("No se encontró el bloque económico esperado")
    source = source.replace(old, new)
    source = source.replace("assert not out.return_date.duplicated().any() and np.allclose(out.net,out.gross-out.costs) and out.position.between(0,1).all()", "assert not out.duplicated(['strategy','return_date']).any() and np.allclose(out.net,out.gross-out.costs) and out.position.between(0,1).all()")
    walk.source = source
    nbformat.write(notebook, NOTEBOOK)

if __name__ == "__main__":
    main()

