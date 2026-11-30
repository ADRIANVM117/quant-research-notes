"""Ensambla QR-DMN-15-LSTM-parity-review sin alterar notebooks ni datos."""
import hashlib, json, os, shutil, subprocess, zipfile
from datetime import datetime, timezone
from pathlib import Path
import nbformat

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/"Momentum_systematic_strategies"/"04_deep_momentum_networks"
DIAG=BASE/"review"/"qr_dmn15_lstm_parity"
PACKAGE=ROOT/"QR-DMN-15-LSTM-parity-review"
ARCHIVE=ROOT/"QR-DMN-15-LSTM-parity-review.zip"
NB05=BASE/"notebooks"/"05_cross_asset_lstm_transfer.ipynb"
NB08=BASE/"notebooks"/"08_history_diversity_factorial.ipynb"
PANEL=ROOT/"Momentum_systematic_strategies"/"data"/"gold_versions"/"dmn_historical_2010_v1"

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def atomic(path,text):
    tmp=path.with_name(path.name+".tmp");tmp.write_text(text,encoding="utf-8");os.replace(tmp,path)

def main():
    report=json.loads((DIAG/"parity_report.json").read_text(encoding="utf-8"))
    aligned=report["inputs"]["aligned_training"]
    if not all(item["exact"] for item in aligned.values()):raise RuntimeError("Training inputs not exact")
    if not report["initialization"]["equal"] or not report["controlled_replay_2024"]["old_repeat_exact"]:raise RuntimeError("Initialization/repeat mismatch")
    old=report["controlled_replay_2024"]["old_gold"]; frozen=report["controlled_replay_2024"]["frozen_panel"]
    if old["net_hash"]!=frozen["net_hash"]:raise RuntimeError("Controlled replay net mismatch")
    nb=nbformat.read(NB05,as_version=4)
    results=next(c for c in nb.cells if c.get("id")=="results")
    saved_output="\n".join(o.get("data",{}).get("text/plain","") for o in results.outputs)
    if "16.923" not in saved_output:raise RuntimeError("Expected saved LSTM metric not found")
    if PACKAGE.exists():shutil.rmtree(PACKAGE)
    (PACKAGE/"diagnostic").mkdir(parents=True)
    (PACKAGE/"evidence").mkdir()
    shutil.copy2(BASE/"review"/"compare_qr_dmn15_lstm_parity.py",PACKAGE/"diagnostic"/"compare_qr_dmn15_lstm_parity.py")
    for path in DIAG.iterdir():
        if path.is_file():shutil.copy2(path,PACKAGE/"diagnostic"/path.name)
    atomic(PACKAGE/"evidence"/"notebook_05_saved_results.txt",saved_output+"\n")
    conclusion=[
        "# QR-DMN-15 — LSTM parity conclusion","",
        "## Alcance","",
        "Diagnóstico offline limitado a la condición A y al ciclo 2024. No se modificaron notebooks, datasets ni resultados históricos; no se reejecutó el factorial.","",
        "## Resultado técnico","",
        "- La arquitectura efectiva es la misma: LSTM de una capa, 5 entradas, 8 unidades, batch_first, capa residual Linear(8,1) inicializada en cero y límite tanh de ±0.20.",
        "- Las convenciones congeladas también coinciden: semilla 42, 80 épocas, Adam a 0.01, secuencias de 63, coste 5 bps y pérdida Sharpe neto.",
        "- Los calendarios completos difieren en siete sesiones posteriores, pero todas las fechas, tensores, baseline y retornos de entrenamiento disponibles hasta 2023 son exactamente iguales.",
        "- Los niveles, retornos simples y conversiones float32 del Gold previo y el panel congelado son exactamente iguales en las fechas comunes.",
        "- El hash del estado inicial de la LSTM coincide y los seis gradientes del primer paso coinciden exactamente.",
        f"- Replay controlado 2024 con Gold anterior: {old['compound_return_pct']:.6f}% compuesto; con panel congelado: {frozen['compound_return_pct']:.6f}%. El hash del PnL neto coincide.",
        f"- El replay repetido en el runtime actual también coincide exactamente. La salida guardada de la notebook 05, en cambio, reporta 18.240% para LSTM en 2024 y 16.923% en 2024–2026.",
        "",
        "## Dictamen","",
        "La discrepancia no procede del vintage de adjusted_close, los inputs causales, la normalización, la inicialización ni el primer gradiente bajo el runtime actual. Con el código y datos actualmente preservados, el ciclo 2024 se reproduce de forma determinista y coincide con la condición A de la notebook 08.",
        "",
        "No existe en la notebook 05 un registro de versión de PyTorch ni de configuración determinista del backend para la ejecución que produjo el output histórico. Por ello, la causa histórica exacta permanece sin identificación; una diferencia de runtime/implementación de LSTM o de estado de ejecución no capturado es la explicación residual más plausible, no una conclusión demostrada.",
        "",
        "No se deben reemplazar los resultados históricos de la notebook 05. Para futuras comparaciones LSTM, registrar versión de PyTorch, configuración determinista y hashes de inputs/estado inicial permitirá cerrar esta clase de ambigüedad."
    ]
    atomic(PACKAGE/"CONCLUSION.md","\n".join(conclusion)+"\n")
    git_head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    manifest={"review":"QR-DMN-15-LSTM-parity-review","created_utc":datetime.now(timezone.utc).isoformat(),"branch":subprocess.check_output(["git","branch","--show-current"],cwd=ROOT,text=True).strip(),"head":git_head,"scope":"A / 2018+ equity styles, controlled 2024 LSTM replay only","notebooks":{"05":sha(NB05),"08":sha(NB08)},"panel_hashes":{"main_adjusted_close.parquet":sha(PANEL/"main_adjusted_close.parquet")},"diagnostic_hashes":{str(p.relative_to(PACKAGE)).replace("\\","/"):sha(p) for p in PACKAGE.rglob("*") if p.is_file()},"findings":{"aligned_training_exact":all(x["exact"] for x in aligned.values()),"initial_state_exact":report["initialization"]["equal"],"first_step_gradients_exact":all(x["exact"] for x in report["one_step"]["gradient_differences"].values()),"controlled_replay_net_exact":old["net_hash"]==frozen["net_hash"],"replay_repeat_exact":report["controlled_replay_2024"]["old_repeat_exact"]},"limitations":["No se recuperó el runtime histórico que generó las salidas guardadas de notebook 05.","No se interpretan resultados económicos ni se cambian resultados previos.","No se incluyen Parquet, credenciales ni datos completos."]}
    atomic(PACKAGE/"REVIEW_MANIFEST.json",json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
    if ARCHIVE.exists():ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(PACKAGE.rglob("*")):
            if p.is_file():z.write(p,(PACKAGE.name/p.relative_to(PACKAGE)).as_posix())
    with zipfile.ZipFile(ARCHIVE) as z:
        assert z.testzip() is None
        assert all("\\" not in n for n in z.namelist())
        assert not any(n.endswith(".parquet") or ".env" in n.lower() for n in z.namelist())
    print(json.dumps({"archive":str(ARCHIVE),"sha256":sha(ARCHIVE),"files":len([p for p in PACKAGE.rglob("*") if p.is_file()])},indent=2))
if __name__=="__main__":main()

