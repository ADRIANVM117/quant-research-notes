"""Apply the two approved methodological corrections to Lab 10 and clear outputs."""
from pathlib import Path
from textwrap import dedent
import nbformat

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOK = ROOT / "Momentum_systematic_strategies" / "04_deep_momentum_networks" / "notebooks" / "10_path_dependence_diagnostics.ipynb"
notebook = nbformat.read(NOTEBOOK, as_version=4)
cells = {cell["id"]: cell for cell in notebook.cells}

cells["setup"]["source"] = dedent(r'''
    import hashlib, json, platform, sys
    from pathlib import Path
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import polars as pl

    LOOKBACK, LAMBDA, WARMUP, TARGET = 63, .94, 20, .12
    FEATURES = ['ret_1d', 'mom_21', 'mom_63', 'mom_126', 'ewma_vol_annual']
    CONDITION_SPECS = {
        'A': (pd.Timestamp('2018-01-02'), ['SPY','QQQ','IWM','IWD','IWF','XLE']),
        'B': (pd.Timestamp('2010-01-04'), ['SPY','QQQ','IWM','IWD','IWF','XLE']),
    }
    CYCLES = [('2024', pd.Timestamp('2023-12-31')), ('2025', pd.Timestamp('2024-12-31')), ('2026', pd.Timestamp('2025-12-31'))]
    EXPECTED = {
        'main_adjusted_close.parquet': '468a589340512c23aa311816848564f9e1b1ef4a23fca4f374224a0e6d986c9a',
        'main_simple_returns.parquet': 'a424c58e6d30943905e74b693bc4b7848924c74d21ca4eb2b17b3a3739827293',
        'main_log_returns.parquet': '39c46adac15f9b59b28d034949d173d09e6d9ac82442888e4034fe36c252488e',
    }
    def repo_root():
        for path in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
            if (path / 'Momentum_systematic_strategies').is_dir(): return path
        raise FileNotFoundError('No se encontró la raíz del repositorio.')
    def sha256(path):
        digest = hashlib.sha256()
        with path.open('rb') as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b''): digest.update(block)
        return digest.hexdigest()
    ROOT = repo_root()
    PANEL = ROOT / 'Momentum_systematic_strategies/data/gold_versions/dmn_historical_2010_v1'
    QR16 = ROOT / 'QR-DMN-16-training-stability-review'
    RUN_DIR = ROOT / 'Momentum_systematic_strategies/04_deep_momentum_networks/review/qr_dmn17_v2_run'
    RESULTS_DIR = RUN_DIR / 'analysis_results'; RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    freeze = json.loads((PANEL / 'FREEZE_MANIFEST.json').read_text(encoding='utf-8'))
    assert freeze['dataset_version'] == 'dmn_historical_2010_v1' and 'BIL' in freeze['excluded']
    for name, expected in EXPECTED.items(): assert sha256(PANEL / name) == expected, name
    daily = pd.read_csv(QR16 / 'results/daily_all.csv', parse_dates=['decision_date','return_date'])
    daily['cycle'] = daily['cycle'].astype(str)
    assert len(daily) == 13_014 and not daily.duplicated(['condition','seed','strategy','return_date']).any()
    assert np.allclose(daily.net, daily.gross - daily.costs, rtol=0, atol=1e-15)
    prices = pd.DataFrame(pl.read_parquet(PANEL / 'main_adjusted_close.parquet').sort('session_date').to_dict(as_series=False)).rename(columns={'session_date':'date'})
    prices.date = pd.to_datetime(prices.date)
    ENVIRONMENT = {'python':sys.version, 'numpy':np.__version__, 'platform':platform.platform()}
    print('Panel y resultados QR-DMN-16 verificados.'); ENVIRONMENT
''').strip() + "\n"

cells["reconstruct"]["source"] = dedent(r'''
    def sign_order_persistence(values):
        signs = np.sign(values)
        valid = (signs[:-1] != 0) & (signs[1:] != 0)
        return np.mean(signs[:-1][valid] == signs[1:][valid]) if valid.any() else np.nan

    def make_frame(symbol, start):
        frame = prices.loc[prices.date >= start, ['date', symbol]].rename(columns={symbol:'price'}).copy()
        frame['ret_1d'] = frame.price.pct_change()
        for horizon in (21,63,126): frame[f'mom_{horizon}'] = np.log(frame.price / frame.price.shift(horizon))
        ret, variance = frame.ret_1d.to_numpy(float), np.full(len(frame), np.nan)
        first = np.flatnonzero(np.isfinite(ret))[0]; initial = first + WARMUP - 1
        variance[initial] = np.mean(ret[first:initial + 1] ** 2)
        for index in range(initial + 1, len(frame)): variance[index] = LAMBDA * variance[index-1] + (1-LAMBDA) * ret[index] ** 2
        frame['ewma_vol_annual'] = np.sqrt(variance * 252)
        frame['baseline'] = np.where(frame.mom_126 > 0, np.minimum(1., TARGET / frame.ewma_vol_annual), 0.)
        frame['return_date'], frame['next_return'] = frame.date.shift(-1), frame.ret_1d.shift(-1)
        frame['eligible'] = frame[FEATURES].notna().all(axis=1).rolling(LOOKBACK).sum().eq(LOOKBACK) & frame.next_return.notna()
        # Desequilibrio direccional no mide orden; se conserva con nombre correcto.
        frame['sign_imbalance_21'] = frame.ret_1d.rolling(21).apply(lambda x: abs(np.mean(np.sign(x))), raw=True)
        # Persistencia: fracción de pares consecutivos no-cero que conservan signo.
        frame['sign_persistence_21'] = frame.ret_1d.rolling(21).apply(sign_order_persistence, raw=True)
        frame['zero_return_share_21'] = frame.ret_1d.rolling(21).apply(lambda x: np.mean(np.asarray(x) == 0), raw=True)
        frame['recent_5d'] = np.log(frame.price / frame.price.shift(5))
        frame['prior_21d'] = np.log(frame.price.shift(5) / frame.price.shift(26))
        frame['recent_reversal'] = (np.sign(frame.recent_5d) * np.sign(frame.prior_21d) < 0).astype(float)
        frame['drawdown_63'] = frame.price / frame.price.rolling(63).max() - 1
        frame['vol_change_21'] = frame.ewma_vol_annual / frame.ewma_vol_annual.shift(21) - 1
        return frame

    frames, bridge_calendar = {}, []
    for code, (start, assets) in CONDITION_SPECS.items():
        all_frames = {symbol: make_frame(symbol, start) for symbol in assets + ['XLF']}
        frames[code] = all_frames['XLF']
        train_dates = set.intersection(*(set(all_frames[symbol].loc[all_frames[symbol].eligible, 'date']) for symbol in assets))
        sample = all_frames[assets[0]].loc[all_frames[assets[0]].eligible & all_frames[assets[0]].date.isin(train_dates)].reset_index(drop=True)
        xlf_sample = all_frames['XLF'].loc[all_frames['XLF'].eligible].reset_index(drop=True)
        for cycle, train_end in CYCLES:
            available = sample.loc[sample.return_date <= train_end, 'return_date'].max()
            target = xlf_sample.loc[(xlf_sample.return_date >= pd.Timestamp(f'{cycle}-01-01')) & (xlf_sample.return_date <= pd.Timestamp(f'{cycle}-12-31'))]
            bridge = target.loc[target.date <= available, ['date','return_date']]
            assert len(bridge) == 1, (code, cycle, len(bridge), available)
            bridge_calendar.append({'condition_code':code, 'cycle':cycle, 'decision_date':bridge.date.iloc[0], 'return_date':bridge.return_date.iloc[0], 'available_through_return':available})
    bridge_calendar = pd.DataFrame(bridge_calendar)
    bridge_calendar['cycle'] = bridge_calendar['cycle'].astype(str)

    columns = ['date','return_date','baseline','next_return',*FEATURES,'sign_imbalance_21','sign_persistence_21','zero_return_share_21','recent_5d','prior_21d','recent_reversal','drawdown_63','vol_change_21']
    inputs = pd.concat([frame.loc[frame.eligible, columns].assign(condition_code=code) for code, frame in frames.items()], ignore_index=True).rename(columns={'date':'decision_date'})
    analysis = daily.assign(condition_code=daily.condition.astype(str).str[0]).merge(inputs, on=['condition_code','decision_date','return_date'], how='left', validate='many_to_one')
    analysis = analysis.merge(bridge_calendar[['condition_code','cycle','decision_date','return_date']].assign(is_bridge=True), on=['condition_code','cycle','decision_date','return_date'], how='left', validate='many_to_one')
    analysis['is_bridge'] = analysis.is_bridge.fillna(False).astype(bool)
    analysis['model_decision'] = ~analysis.is_bridge
    analysis['effective_correction'] = analysis.position - analysis.baseline
    analysis['baseline_state'] = np.where(analysis.baseline > 0, 'long', 'cash')
    assert analysis[FEATURES].notna().all().all()
    counts = analysis.groupby(['condition','seed','strategy']).agg(total=('return_date','size'), decisions=('model_decision','sum'), bridges=('is_bridge','sum'))
    assert (counts.total == 723).all() and (counts.decisions == 720).all() and (counts.bridges == 3).all()
    assert np.allclose(analysis.loc[analysis.is_bridge, 'costs'], 0) and np.allclose(analysis.loc[analysis.is_bridge, 'turnover'], 0)
    active = analysis.loc[analysis.model_decision].copy()
    reconciliation = pd.DataFrame({'item':['QR-DMN-16 rows','returns per strategy','model decisions per strategy','bridge sessions per strategy','five inputs complete'], 'value':[len(daily),723,720,3,bool(analysis[FEATURES].notna().all().all())]})
    display(reconciliation); display(bridge_calendar)
''').strip() + "\n"

cells["block-03"]["source"] = """## <b>Block 03 — Pares con indicadores actuales similares</b>\n\n> Los pares reales de A se seleccionan mecánicamente: cada una de las cinco variables actuales debe diferir como máximo 0.50 rangos intercuartílicos. Entre ellos se prioriza contraste en desequilibrio direccional, persistencia de orden de signos, reversión, drawdown y cambio de volatilidad. Los ceros se excluyen explícitamente del denominador de persistencia. Son comparaciones observacionales, no contrafactuales exactos."""

cells["pairs"]["source"] = dedent(r'''
    base = active.loc[(active.condition_code == 'A') & (active.strategy == 'TSMOM') & (active.seed == 42)].sort_values('decision_date').reset_index(drop=True)
    scale = (base[FEATURES].quantile(.75) - base[FEATURES].quantile(.25)).replace(0, np.nan)
    standardized = (base[FEATURES] - base[FEATURES].median()) / scale
    candidates = []
    for left in range(len(base)):
        for right in range(left + 21, len(base)):
            gap = (standardized.iloc[left] - standardized.iloc[right]).abs()
            if gap.max() > .50: continue
            contrast = (abs(base.loc[left,'sign_imbalance_21'] - base.loc[right,'sign_imbalance_21'])/.25
                        + abs(base.loc[left,'sign_persistence_21'] - base.loc[right,'sign_persistence_21'])/.25
                        + abs(base.loc[left,'drawdown_63'] - base.loc[right,'drawdown_63'])/.04
                        + abs(base.loc[left,'vol_change_21'] - base.loc[right,'vol_change_21'])/.10
                        + float(base.loc[left,'recent_reversal'] != base.loc[right,'recent_reversal']))
            candidates.append((left,right,gap.max(),contrast))
    candidates = sorted(candidates, key=lambda x:(-x[3],x[2]))
    selected, used = [], set()
    for left,right,gap,contrast in candidates:
        if left in used or right in used: continue
        selected.append((left,right,gap,contrast)); used.update([left,right])
        if len(selected) == 4: break
    assert len(selected) == 4
    pair_rows=[]
    for number,(left,right,gap,contrast) in enumerate(selected,1):
        for side,index in [('left',left),('right',right)]:
            source=base.iloc[index]
            pair_rows.append({'pair':number,'side':side,'decision_date':source.decision_date,'return_date':source.return_date,'max_current_gap_iqr':gap,'path_contrast_score':contrast,**{name:source[name] for name in FEATURES},'sign_imbalance_21':source.sign_imbalance_21,'sign_persistence_21':source.sign_persistence_21,'zero_return_share_21':source.zero_return_share_21,'recent_reversal':source.recent_reversal,'drawdown_63':source.drawdown_63,'vol_change_21':source.vol_change_21})
    pairs=pd.DataFrame(pair_rows)
    pair_corrections=[]
    for pair, dates in pairs.groupby('pair'):
        left_date=dates.loc[dates.side=='left','return_date'].iloc[0]; right_date=dates.loc[dates.side=='right','return_date'].iloc[0]
        for condition in sorted(active.condition.unique()):
            for seed in sorted(active.seed.unique()):
                for strategy in ['Feedforward','LSTM']:
                    sample=active.loc[(active.condition==condition)&(active.seed==seed)&(active.strategy==strategy)].set_index('return_date')
                    pair_corrections.append({'pair':pair,'condition':condition,'seed':seed,'strategy':strategy,'left_correction':sample.loc[left_date,'effective_correction'],'right_correction':sample.loc[right_date,'effective_correction']})
    pair_corrections=pd.DataFrame(pair_corrections); pair_corrections['right_minus_left']=pair_corrections.right_correction-pair_corrections.left_correction
    consistency=pair_corrections.loc[pair_corrections.strategy=='LSTM'].groupby(['pair','condition']).agg(mean_difference=('right_minus_left','mean'),std_difference=('right_minus_left','std'),signs_agree=('right_minus_left',lambda x:np.sign(x).nunique()==1)).reset_index()
    prior_path = ROOT / 'QR-DMN-17-path-dependence-review/results/selected_observational_pairs.csv'
    if prior_path.exists():
        prior = pd.read_csv(prior_path, parse_dates=['decision_date'])
        prior_dates = set(prior.decision_date.dt.strftime('%Y-%m-%d'))
        new_dates = set(pairs.decision_date.dt.strftime('%Y-%m-%d'))
        selection_change = pd.DataFrame({'metric':['shared decision dates','prior-only dates','v2-only dates'], 'value':[len(prior_dates & new_dates),len(prior_dates-new_dates),len(new_dates-prior_dates)]})
    else:
        selection_change = pd.DataFrame({'metric':['prior package available'], 'value':[False]})
    display(pairs.round(4)); display(pair_corrections.round(4)); display(consistency.round(4)); display(selection_change)
''').strip() + "\n"

cells["pair-figure"]["source"] = dedent(r'''
    fig, axes = plt.subplots(2,2,figsize=(11,6),layout='constrained')
    frame = frames['A'].set_index('date')
    for axis,pair in zip(axes.ravel(),sorted(pairs.pair.unique())):
        for date,label in zip(pairs.loc[pairs.pair==pair,'decision_date'],['izquierda','derecha']):
            window = frame.loc[:date, 'price'].tail(63)
            assert len(window) == 63
            axis.plot(np.arange(-62,1), window/window.iloc[0], label=label)
        axis.axvline(0,color='black',lw=.7); axis.set_title(f'Par {pair}: últimas 63 sesiones reales'); axis.set_xlabel('sesiones antes de decidir'); axis.set_ylabel('$P_t/P_{t-63}$'); axis.legend()
    plt.show()
''').strip() + "\n"

cells["ex-post"]["source"] = dedent(r'''
    correction_summary = active.groupby(['condition','seed','strategy','baseline_state']).agg(sessions=('return_date','size'),mean_effective_correction=('effective_correction','mean'),mean_abs_effective_correction=('effective_correction',lambda x:np.mean(np.abs(x))),mean_position=('position','mean'),turnover=('turnover','sum')).reset_index()
    descriptor_summary = active.loc[active.strategy=='LSTM'].groupby(['condition','seed','baseline_state']).agg(sign_imbalance_21=('sign_imbalance_21','mean'),sign_persistence_21=('sign_persistence_21','mean'),zero_return_share_21=('zero_return_share_21','mean'),recent_reversal_rate=('recent_reversal','mean'),drawdown_63=('drawdown_63','mean'),vol_change_21=('vol_change_21','mean'),mean_effective_correction=('effective_correction','mean')).reset_index()
    ex_post=active.loc[active.strategy.isin(['Feedforward','LSTM'])].copy(); ex_post['next_return_sign']=np.where(ex_post.next_return>=0,'positivo','negativo')
    ex_post_summary=ex_post.groupby(['condition','seed','strategy','next_return_sign']).agg(sessions=('return_date','size'),mean_effective_correction=('effective_correction','mean'),mean_net_return=('net','mean')).reset_index()
    exports=[(analysis,'reconstructed_decision_panel.csv'),(bridge_calendar,'explicit_bridge_calendar.csv'),(reconciliation,'input_reconciliation.csv'),(correction_summary,'correction_summary.csv'),(descriptor_summary,'trajectory_descriptor_summary.csv'),(pairs,'selected_observational_pairs.csv'),(pair_corrections,'pair_correction_differences.csv'),(consistency,'pair_seed_consistency.csv'),(selection_change,'pair_selection_change_vs_v1.csv'),(ex_post_summary,'ex_post_return_partition.csv')]
    for frame,name in exports: frame.to_csv(RESULTS_DIR/name,index=False)
    display(correction_summary.round(4)); display(descriptor_summary.round(4)); display(ex_post_summary.round(5))
    print('Los retornos posteriores están separados: no fueron información disponible en ninguna decisión.')
    print('Los pares son observacionales; diferencias de red no demuestran memoria exclusiva frente a capacidad, optimización o clip.')
''').strip() + "\n"

cells["conclusion"]["source"] = """## <b>Conclusión</b>\n\n- Las tres sesiones puente se identifican desde la cronología walk-forward, no mediante igualdad de posiciones.\n- El desequilibrio direccional y la persistencia de orden de signos quedan diferenciados; retornos cero se excluyen explícitamente del denominador de persistencia.\n- Los pares mantienen una tolerancia fija de indicadores actuales y son observacionales, no contrafactuales exactos.\n- Las diferencias entre semillas describen estabilidad limitada bajo este entorno; no prueban valor económico ni memoria recurrente exclusiva.\n- Los retornos posteriores sólo aparecen en la partición ex post."""

for cell in notebook.cells:
    if cell.cell_type == "code":
        cell["execution_count"] = None
        cell["outputs"] = []
nbformat.write(notebook, NOTEBOOK)
print(NOTEBOOK)
