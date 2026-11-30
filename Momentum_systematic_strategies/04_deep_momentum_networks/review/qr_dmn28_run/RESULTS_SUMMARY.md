# QR-DMN-28 — Cash Carry & Exposure Incentives

Supuestos ilustrativos de efectivo: 0%, 3% y 5% anual efectivo, convertidos con ACT/365 compuesto entre decision_date y return_date.
No son tasas históricas ni condiciones verificadas de IBKR.

## Métricas por política y escenario

```text
scenario  cash_rate_annual        policy  n_returns first_return_date last_return_date  compound_net_return  sharpe_total  sharpe_excess_cash  annualized_volatility  max_drawdown  mean_exposure  cumulative_costs  cumulative_turnover  mean_calendar_days
      0%              0.00         TSMOM        723        2024-01-02       2026-11-17             0.212144      0.630437            0.630437               0.117289     -0.145544       0.725835          0.014939            29.877404            1.457815
      0%              0.00      Constant        723        2024-01-02       2026-11-17             0.255339      0.677716            0.677716               0.129316     -0.137415       0.807122          0.012402            24.804658            1.457815
      0%              0.00  LSTM seed 42        723        2024-01-02       2026-11-17             0.301989      0.764878            0.764878               0.131612     -0.131086       0.818954          0.012968            25.935170            1.457815
      0%              0.00 LSTM seed 101        723        2024-01-02       2026-11-17             0.310819      0.776047            0.776047               0.132987     -0.131962       0.837012          0.012442            24.883912            1.457815
      0%              0.00 LSTM seed 202        723        2024-01-02       2026-11-17             0.260777      0.676125            0.676125               0.132470     -0.139555       0.824133          0.013937            27.874037            1.457815
      3%              0.03         TSMOM        723        2024-01-02       2026-11-17             0.241206      0.700908            0.447171               0.117281     -0.129604       0.725835          0.014939            29.877404            1.457815
      3%              0.03      Constant        723        2024-01-02       2026-11-17             0.276513      0.722795            0.492682               0.129321     -0.129274       0.807122          0.012402            24.804658            1.457815
      3%              0.03  LSTM seed 42        723        2024-01-02       2026-11-17             0.322600      0.806488            0.580405               0.131612     -0.123858       0.818954          0.012968            25.935170            1.457815
      3%              0.03 LSTM seed 101        723        2024-01-02       2026-11-17             0.329584      0.813291            0.589525               0.132992     -0.124616       0.837012          0.012442            24.883912            1.457815
      3%              0.03 LSTM seed 202        723        2024-01-02       2026-11-17             0.280127      0.716186            0.491542               0.132476     -0.132076       0.824133          0.013937            27.874037            1.457815
      5%              0.05         TSMOM        723        2024-01-02       2026-11-17             0.260488      0.746751            0.327910               0.117278     -0.120537       0.725835          0.014939            29.877404            1.457815
      5%              0.05      Constant        723        2024-01-02       2026-11-17             0.290482      0.752113            0.372288               0.129326     -0.123937       0.807122          0.012402            24.804658            1.457815
      5%              0.05  LSTM seed 42        723        2024-01-02       2026-11-17             0.336185      0.833554            0.460357               0.131614     -0.123244       0.818954          0.012968            25.935170            1.457815
      5%              0.05 LSTM seed 101        723        2024-01-02       2026-11-17             0.341938      0.837514            0.468161               0.132997     -0.119804       0.837012          0.012442            24.883912            1.457815
      5%              0.05 LSTM seed 202        723        2024-01-02       2026-11-17             0.292876      0.742240            0.371450               0.132482     -0.127175       0.824133          0.013937            27.874037            1.457815
```

## Diferenciales LSTM frente a comparadores

```text
scenario  seed comparator  n_returns  mean_daily_net_difference  compound_lstm  compound_comparator  compound_return_difference  mean_exposure_difference  gross_difference_sum  cost_difference_sum
      0%    42      TSMOM        723                   0.000106       0.301989             0.212144                    0.089845                  0.093119              0.074700            -0.001971
      0%    42   Constant        723                   0.000052       0.301989             0.255339                    0.046650                  0.011832              0.037942             0.000565
      0%   101      TSMOM        723                   0.000116       0.310819             0.212144                    0.098675                  0.111177              0.081455            -0.002497
      0%   101   Constant        723                   0.000062       0.310819             0.255339                    0.055480                  0.029889              0.044696             0.000040
      0%   202      TSMOM        723                   0.000062       0.260777             0.212144                    0.048633                  0.098299              0.043821            -0.001002
      0%   202   Constant        723                   0.000008       0.260777             0.255339                    0.005438                  0.017011              0.007062             0.001535
      3%    42      TSMOM        723                   0.000095       0.322600             0.241206                    0.081394                  0.093119              0.066716            -0.001971
      3%    42   Constant        723                   0.000050       0.322600             0.276513                    0.046087                  0.011832              0.036920             0.000565
      3%   101      TSMOM        723                   0.000103       0.329584             0.241206                    0.088378                  0.111177              0.071980            -0.002497
      3%   101   Constant        723                   0.000058       0.329584             0.276513                    0.053071                  0.029889              0.042184             0.000040
      3%   202      TSMOM        723                   0.000050       0.280127             0.241206                    0.038921                  0.098299              0.035362            -0.001002
      3%   202   Constant        723                   0.000006       0.280127             0.276513                    0.003614                  0.017011              0.005566             0.001535
      5%    42      TSMOM        723                   0.000088       0.336185             0.260488                    0.075697                  0.093119              0.061520            -0.001971
      5%    42   Constant        723                   0.000049       0.336185             0.290482                    0.045704                  0.011832              0.036255             0.000565
      5%   101      TSMOM        723                   0.000094       0.341938             0.260488                    0.081450                  0.111177              0.065814            -0.002497
      5%   101   Constant        723                   0.000056       0.341938             0.290482                    0.051456                  0.029889              0.040549             0.000040
      5%   202      TSMOM        723                   0.000043       0.292876             0.260488                    0.032387                  0.098299              0.029858            -0.001002
      5%   202   Constant        723                   0.000004       0.292876             0.290482                    0.002394                  0.017011              0.004593             0.001535
```

## Verificaciones

```text
                                                                                  check  result                                                  detail
                                                      three frozen policy families only    True TSMOM, Constant and chronological LSTM seeds 42/101/202
                                                   723 return intervals per policy path    True                    same 2024-01-02 to 2026-11-17 window
                           LSTM positions/costs equal Lab 13 chronological trajectories    True      max position diff=0.00e+00; max cost diff=3.39e-21
                                          panel hashes match freeze and panel manifests    True                        three principal parquet matrices
                                 gross return equals exposure times XLF adjusted return    True                              max absolute diff=9.99e-17
                                                   0% carry reproduces original net P&L    True                              max absolute diff=1.99e-16
bridge returns retain inherited/effective source positions and zero fictitious turnover    True        cash accrues over their actual calendar interval
```

Para una réplica histórica causal se necesitarían una curva/vehículo de efectivo fechado, su hora de disponibilidad, reglas de devengo, tipo de cuenta, moneda, impuestos, mínimos, settlement y condiciones contractuales aplicables.