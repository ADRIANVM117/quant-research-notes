# ¿Cómo afectan los movimientos de las curvas de tasas al valor de instrumentos financieros y al riesgo de una cartera?

### Diagrama de posible Flujo de investigacion 

1. Curva histórica real de tasas: Datos de la Reserva Federal
2. Factores de descuento y valoración: Bonos con flujos definidos
3. Sensibilidades y escenarios: Duration · DV01 · Convexidad
4. Diagnósticos de riesgo: Componente potencial para el  Portfolio Engine

--- 

> Utilizaríamos la curva nominal estimada de la Reserva Federal, que publica tasas cero cupón, par y forward derivadas de bonos del Tesoro estadounidense. Es una fuente pública real, aunque sus curvas son estimaciones de investigación y no cotizaciones ejecutables.


### El laboratorio tendría tres partes.

A. Pricing: valorar un bono utilizando sus flujos contractuales y factores de descuento consistentes con las convenciones de la curva.
$  P=\sum_{i=1}^{n}CF_iD(0,T_i) $ 

B. Risk: medir cómo cambia su precio ante movimientos en tasas.
$  \Delta P\approx -P D_{\mathrm{mod}}\Delta_y $ 