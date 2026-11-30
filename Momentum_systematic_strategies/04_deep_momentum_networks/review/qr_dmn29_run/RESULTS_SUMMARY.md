# QR-DMN-29 — Cross-Asset Bond-to-Equity Risk Information

Variable predefinida: log(TLT_t/TLT_{t-21}) − log(SHY_t/SHY_{t-21}). No representa una pendiente observada de la curva.
Objetivo: downside RMS anualizada de XLF durante t+1...t+21; es semivolatilidad negativa, no CVaR ni drawdown.

## Métricas OOS

```text
               model    period  observations      mae     rmse      bias
   A_XLF_SPY_context 2018–2020           756 0.077240 0.137778 -0.020048
B_plus_bond_relative 2018–2020           756 0.077744 0.137883 -0.020697
   A_XLF_SPY_context 2021–2023           753 0.041231 0.053272  0.001570
B_plus_bond_relative 2021–2023           753 0.042568 0.055317 -0.002167
   A_XLF_SPY_context 2024–2026           709 0.038672 0.052776  0.008262
B_plus_bond_relative 2024–2026           709 0.037745 0.051964  0.007806
```

## Comparación B − A con bootstrap circular de bloques de 21 sesiones

```text
   period  observations  delta_mae_B_minus_A  delta_rmse_B_minus_A  block_ci90_delta_mae_low  block_ci90_delta_mae_high  mae_improvement_pct  extreme_observations  delta_mae_extreme_B_minus_A  delta_mae_nonextreme_B_minus_A
2018–2020           756             0.000504              0.000106                  0.000082                   0.001001            -0.651893                    82                    -0.000272                        0.000598
2021–2023           753             0.001337              0.002045                 -0.001100                   0.003628            -3.242839                    15                     0.007474                        0.001212
2024–2026           709            -0.000927             -0.000812                 -0.001514                  -0.000347             2.395915                    21                     0.000211                       -0.000961
2018–2026          2218             0.000329              0.000318                 -0.000584                   0.001135            -0.625147                   118                     0.000799                        0.000303
```

## Verificaciones

```text
                                              check  result
        frozen panel SHA-256 matches both manifests    True
                                    BIL is excluded    True
                 features known at decision close t    True
       downside label uses returns t+1 through t+21    True
every training label completed by its annual cutoff    True
        both models use identical annual test dates    True
     normalization is fit on each training set only    True
        same fixed ridge penalty for models A and B    True
  OOS predictions unique by model and decision date    True
              all forecasts finite and non-negative    True
```

La evaluación es exploratoria: una asociación predictiva o una reducción de error no demuestra utilidad de trading ni retorno adicional de una DMN.