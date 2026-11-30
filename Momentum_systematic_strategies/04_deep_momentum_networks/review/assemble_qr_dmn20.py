"""Validate and package the executed QR-DMN-20 temporal-order ablation."""
import hashlib
import json
import os
import platform
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT=Path(__file__).resolve().parents[3]
REVIEW=ROOT/'Momentum_systematic_strategies/04_deep_momentum_networks/review'
RUN=REVIEW/'qr_dmn20_run'
RESULTS, CHECKPOINTS, FIGURES=RUN/'results',RUN/'checkpoints',RUN/'figures'
NOTEBOOK=ROOT/'Momentum_systematic_strategies/04_deep_momentum_networks/notebooks/13_temporal_order_ablation.ipynb'
EXECUTED=RUN/'13_temporal_order_ablation.executed.ipynb'
PACKAGE=ROOT/'QR-DMN-20-temporal-order-review'; ARCHIVE=ROOT/'QR-DMN-20-temporal-order-review.zip'

def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(1024*1024),b''): digest.update(block)
    return digest.hexdigest()
def copy(source,destination):
    destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,destination)
def markdown_table(frame,precision=3):
    headers=[str(x) for x in frame.columns];rows=[]
    for values in frame.itertuples(index=False,name=None): rows.append([f'{x:.{precision}f}' if isinstance(x,float) else str(x) for x in values])
    lines=['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']
    lines.extend('| '+' | '.join(row)+' |' for row in rows)
    return '\n'.join(lines)

def main():
    if PACKAGE.exists() or ARCHIVE.exists(): raise FileExistsError('Refusing to overwrite an existing QR-DMN-20 package')
    status=json.loads((RUN/'runner_status.json').read_text(encoding='utf-8'))
    progress=json.loads((RUN/'runner_progress.json').read_text(encoding='utf-8'))
    assert status['state']=='completed' and status['exit_code']==0 and progress['trainings']==27 and EXECUTED.exists()
    panel=ROOT/'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
    freeze=json.loads((panel/'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
    panel_files=['main_adjusted_close.parquet','main_simple_returns.parquet','main_log_returns.parquet']
    panel_hashes={name:sha256(panel/name) for name in panel_files}
    assert panel_hashes=={name:freeze['sha256'][name] for name in panel_files} and 'BIL' in freeze['excluded']
    daily=pd.read_csv(RESULTS/'daily_all.csv',parse_dates=['decision_date','return_date'])
    metrics=pd.read_csv(RESULTS/'metrics_by_variant_seed.csv')
    paired=pd.read_csv(RESULTS/'paired_daily_differences.csv')
    stability=pd.read_csv(RESULTS/'position_stability.csv')
    learning=pd.read_csv(RESULTS/'learning_curves.csv')
    model_log=pd.read_csv(RESULTS/'model_log.csv')
    quality=pd.read_csv(RESULTS/'quality_checks.csv')
    reconciliation=pd.read_csv(RESULTS/'temporal_reconciliation.csv')
    assert len(daily)==6507 and not daily.duplicated(['variant','seed','return_date']).any()
    assert (reconciliation[['returns','bridges','decisions']]==[723,3,720]).all().all()
    assert (daily.loc[daily.is_bridge,['costs','turnover']].abs()<=1e-15).all().all()
    assert ((daily.gross-daily.costs-daily.net).abs()<=1e-15).all()
    assert len(model_log)==27 and len(learning)==27*80 and quality.result.all()
    assert model_log.groupby(['seed','cycle']).initial_hash.nunique().eq(1).all()
    files=sorted(CHECKPOINTS.glob('*.pt'))
    assert len(files)==27 and all(sha256(CHECKPOINTS/Path(value).name)==expected for value,expected in zip(model_log.checkpoint,model_log.checkpoint_sha256))
    assert all(path.exists() for path in [FIGURES/'economic_and_learning_comparison.png',FIGURES/'xlf_positions_seed42.png'])
    checkpoint_hashes=pd.DataFrame({'checkpoint':[path.name for path in files],'sha256':[sha256(path) for path in files],'bytes':[path.stat().st_size for path in files]})

    copy(EXECUTED,NOTEBOOK);PACKAGE.mkdir();copy(EXECUTED,PACKAGE/'notebooks'/NOTEBOOK.name)
    for source in RESULTS.glob('*.csv'):copy(source,PACKAGE/'results'/source.name)
    for source in FIGURES.glob('*.png'):copy(source,PACKAGE/'figures'/source.name)
    for source in files:copy(source,PACKAGE/'checkpoints'/source.name)
    copy(RUN/'runner_status.json',PACKAGE/'logs'/'runner_status.json');copy(RUN/'runner_progress.json',PACKAGE/'logs'/'runner_progress.json')
    for source in [REVIEW/'create_qr_dmn20_notebook.py',REVIEW/'run_qr_dmn20.py',Path(__file__)]:copy(source,PACKAGE/'scripts'/source.name)
    checkpoint_hashes.to_csv(PACKAGE/'checkpoints'/'checkpoint_hashes.csv',index=False)

    aggregate=metrics.groupby('variant').agg(**{'mean compounded net return (%)':('retorno neto compuesto (%)','mean'),'std compounded net return (%)':('retorno neto compuesto (%)','std'),'mean Sharpe':('Sharpe neto','mean'),'std Sharpe':('Sharpe neto','std'),'mean turnover':('turnover total','mean'),'mean costs (%)':('costes totales (%)','mean')}).reset_index()
    pair_aggregate=paired.groupby(['left','right']).agg(mean_daily_difference_bps=('mean_daily_net_left_minus_right_bps','mean'),min_daily_difference_bps=('mean_daily_net_left_minus_right_bps','min'),max_daily_difference_bps=('mean_daily_net_left_minus_right_bps','max'),mean_position_correlation=('position_correlation','mean')).reset_index()
    stability_aggregate=stability.groupby('variant').agg(mean_position_correlation=('position_correlation','mean'),mean_abs_position_difference=('mean_abs_position_difference','mean')).reset_index()
    summary_text='''# QR-DMN-20 — Temporal Information & Sequence Order Ablation

Diagnóstico exploratorio de la contribución del orden cronológico en una LSTM compartida. No modifica arquitectura, datos, costes ni hiperparámetros; las secuencias alteradas son controles metodológicos, no políticas para producción.

## Integridad y cronología

Se verificaron los hashes del panel congelado `dmn_historical_2010_v1`; BIL está excluido. Se completaron 27 entrenamientos: 3 variantes × 3 semillas × 3 ciclos. Cada combinación variante–semilla conserva 723 retornos: 720 decisiones nuevas y tres sesiones puente sin turnover ni costes. XLF no participa en calendario de entrenamiento, normalización, pérdida ni gradientes.

## Métricas agregadas entre semillas

'''+markdown_table(aggregate)+'\n\n## Diferencias diarias pareadas\n\n'+markdown_table(pair_aggregate,4)+'''\n\nLas diferencias cambian de signo entre semillas para las comparaciones relevantes. Las correlaciones de posición son altas, pero no idénticas; el control de orden alterado suele elevar turnover en esta ejecución. Esto no identifica un valor económico estable del orden cronológico ni permite seleccionar una variante ganadora.\n\n## Estabilidad de posiciones entre semillas\n\n'''+markdown_table(stability_aggregate,4)+'''\n\nLos checkpoints finales, hashes, trayectorias de pérdida y resultados por ciclo están incluidos para revisión independiente. La evaluación 2024–2026 ya fue examinada previamente y sigue siendo exploratoria.\n'''
    (PACKAGE/'RESULTS_SUMMARY.md').write_text(summary_text,encoding='utf-8')
    manifest={'review':'QR-DMN-20-temporal-order-review','created_utc':datetime.now(timezone.utc).isoformat(),'scope':'Laboratorio 13: ablación de orden temporal LSTM; sin selección de estrategia.','frozen_dataset':{'version':freeze['dataset_version'],'path':'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1','sha256':panel_hashes,'bil_excluded':True},'design':{'condition':'B — 2010+ equity styles','train_assets':['SPY','QQQ','IWM','IWD','IWF','XLE'],'held_out_asset':'XLF','lookback':63,'features':['ret_1d','mom_21','mom_63','mom_126','ewma_vol_annual'],'variants':['cronologica','orden_alterado','informacion_actual'],'seeds':[42,101,202],'epochs':80,'learning_rate':0.01,'cost_per_turnover':0.0005,'cycles':['2024','2025','2026']},'checks':{'trainings':27,'checkpoints':27,'daily_rows':6507,'returns_per_variant_seed':723,'new_decisions_per_variant_seed':720,'bridge_sessions_per_variant_seed':3,'bridge_costs_turnover_zero':True,'net_identity':True,'same_initial_hash_by_seed_cycle':True,'synthetic_sequence_tests':True,'recurrent_gradients_nonzero':True},'environment':{'python':sys.version,'pandas':pd.__version__,'platform':platform.platform()},'runner':status,'limitations':['Exploratory evaluation over previously examined 2024–2026 years.','Controls alter sequence structure but are not production policies.','Seed variation and ETF selection limit confirmation of an economic mechanism.']}
    (PACKAGE/'REVIEW_MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    package_hashes={str(path.relative_to(PACKAGE)).replace('\\','/'):sha256(path) for path in sorted(PACKAGE.rglob('*')) if path.is_file()}
    (PACKAGE/'SHA256SUMS.json').write_text(json.dumps(package_hashes,indent=2),encoding='utf-8')
    with zipfile.ZipFile(ARCHIVE,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob('*')):
            if path.is_file():archive.write(path,path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(ARCHIVE) as archive:assert archive.testzip() is None and all('\\' not in name for name in archive.namelist())
    print(json.dumps({'package':str(PACKAGE),'archive':str(ARCHIVE),'archive_sha256':sha256(ARCHIVE)},indent=2))
if __name__=='__main__':main()
