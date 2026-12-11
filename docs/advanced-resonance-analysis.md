# Comparación de procesamiento y extracción de parámetros

## Alcance

`AdvancedResonanceAnalyzer` recibe el CSV estandarizado del traductor y conserva una interfaz común: `analyze_dataframe(dataframe) -> AdvancedResonanceResult`. La salida incluye las tablas de candidatas (`methods`), comparación (`comparisons`), parámetros (`parameters`), tabla numérica enriquecida (`derived_data`), correlaciones Pearson/Spearman y resumen del metadato `selection_label`.

Los CSV actuales no tienen picos modales validados. La frecuencia de referencia del detector baseline **no es verdad terreno**. Las métricas de coincidencia comparan algoritmos, no exactitud física.

## Métodos comparados

- `baseline_g_db`: `ResonanceAnalyzer` busca máximos locales de conductancia con umbral de prominencia 1.5 dB.
- `multichannel_dsp`: combina picos de G=Re(Y), |B|, |Y|, −|Z| en dB y la magnitud de la derivada de fase de Z. Reescala robustamente cada señal y consolida detecciones próximas.
- `smoothed_dsp`: repite la búsqueda multicanal después de Savitzky–Golay.
- `wavelet_g`: CWT sobre G=Re(Y), refinado a máximos locales.
- `ml_kmeans_annotations`: K-means no supervisado agrupa las candidatas DSP por log frecuencia, score, soporte y prominencia. Es anotación exploratoria: no es detector independiente, probabilidad ni etiqueta de modo.

Las escalas CWT/Savitzky–Golay están en muestras; en barridos no uniformes corresponden a anchos distintos en Hz. `sample_frequency_hz` conserva la muestra medida. La frecuencia fusionada entre canales es resumen de detecciones, no interpolación de una nueva medición.

## Columnas y relaciones calculadas

La correlación incluye todas las columnas numéricas del CSV y añade G, B, R, X, |Y|, |Z|, fases reconstruidas, factor de potencia G/|Y|, relación G/|B|, capacitancia aparente B/ω, error relativo |ZY−1|, error de fase de reciprocidad y consistencia entre módulo/fase traducidos y partes complejas. `selection_label` no es físico ni numérico: se informa como conteo de etiquetas.

Correlaciones entre f y las señales responden a la estructura del barrido. Las filas consecutivas tampoco son independientes; una matriz Pearson/Spearman no demuestra causalidad ni una dependencia constitutiva. Las altas correlaciones entre partes, módulo y fase pueden provenir de identidades algebraicas.

## Frecuencias, ancho de banda y Q

Para cada pico de conductancia de referencia al que un método se acerca, el analizador informa las seis características de un resonador con pérdidas que recoge IEEE 176-1987, 6.4.2:

| Símbolo | Observable medido |
|---|---|
| fm | máximo de |Y| |
| fs | máximo de G=Re(Y) |
| fr | cruce por cero de B=Im(Y) |
| fn | máximo de |Z| después de fs |
| fp | máximo de R=Re(Z) después de fs |
| fa | cruce por cero de X=Im(Z) después de fn |

El máximo de R/|Z| se busca entre fs y la siguiente resonancia de conductancia de referencia. Es un emparejamiento local; picos solapados o modo débil pueden invalidarlo.

El ancho `bandwidth_3db_hz` se calcula a media altura de la conductancia con línea de base local. `q_3db_estimate = fs / bandwidth_3db_hz` es estimación de ancho de banda para una resonancia aislada; no se etiqueta como Q normativo universal.

## Ajuste BVD

En una ventana local se ajusta por mínimos cuadrados complejos:

`Y(f) = G0 + jωC0 + 1 / (Rm + jωLm + 1/(jωCm))`.

Se informan C0, Rm, Lm, Cm, G0, `f_s_bvd_hz`, `f_p_bvd_hz`, `q_bvd_estimate = 2π fs Lm/Rm` y error NRMSE. G0 se ajusta en vez de fijarse desde los puntos del borde, que aún pueden contener respuesta motional. `bvd_fit_success` requiere convergencia, residuo bajo el umbral, frecuencia ajustada próxima a fs, parámetros interiores a límites numéricos, Q dentro de ±30 % del Q de ancho de banda y antirresonancia BVD a menos de 5 % del máximo medido de R. Así se rechazan ajustes con residuo bajo pero parámetros poco identificables. **Los valores se conservan como estimaciones aunque la bandera sea falsa; no se deben usar como valores validados.** El IEEE avisa que un circuito concentrado requiere un modo suficientemente aislado y una banda estrecha.

`keff_effective_estimate` proviene de la separación fs/fp, `sqrt((fp²−fs²)/fp²)`, y `figure_of_merit_m_estimate` usa esa cantidad y Q. Es acoplamiento efectivo de resonador, no el kp intrínseco del material.

## Ejecución

```python
import pandas as pd
from piezo_app.services.advanced_resonance_analysis import AdvancedResonanceAnalyzer

analyzer = AdvancedResonanceAnalyzer(
    prominence=0.06,
    smooth_window=11,
    cwt_widths=(2, 3, 5, 8, 13),
    merge_relative_tolerance=0.004,
    max_parameter_candidates=12,
)
result = analyzer.analyze_dataframe(pd.read_csv("medida_normalizada.csv"))
print(result.comparisons)
print(result.parameters["baseline_g_db"])
print(result.correlations["spearman"])
```

El notebook [comparacion_analizadores_resonancia.ipynb](../notebooks/comparacion_analizadores_resonancia.ipynb) procesa disco, cilindro y paralelepípedo, compara las métricas, grafica canales y picos y muestra las matrices de correlación.

La capa condicional de parámetros materiales está en [material-parameter-analysis.md](material-parameter-analysis.md) y el módulo `PiezoMaterialAnalyzer`. Sus notebooks comparan extracciones IEEE y BVD, preparan rasgos por ejemplar y evitan clasificar cada punto de frecuencia como una muestra independiente:

- [Extracción IEEE por geometría](../notebooks/extraccion_parametros_ieee.ipynb)
- [Comparación de métodos por parámetro](../notebooks/comparacion_metodos_parametros.ipynb)
- [Correlaciones y clasificación de geometría](../notebooks/clasificacion_geometria_correlaciones.ipynb)

## Referencias

- [ANSI/IEEE Std 176-1987, sección 6.4.1–6.4.3](https://rfc.nop.hu/ieee2/ANSI-IEEE%20Std%20176-1987.pdf): el equivalente, la definición de Q (Eq. 132), las seis características en resonador con pérdidas y medición de C1/Q.
- [Numerical Characterization of Piezoceramics Using Resonance Curves](https://pmc.ncbi.nlm.nih.gov/articles/PMC5456513/): comparación de máximos de conductancia/admitancia, impedancia y cruces de susceptancia/reactancia en curvas complejas.
- [Chaitanya et al., CNLS para circuito equivalente](https://www.repository.rmutt.ac.th/dspace/bitstream/123456789/1313/1/11-A%20Novel%20Method%20for%20Measurement.pdf): inicialización desde espectro/diagrama complejo y refinamiento de componentes con mínimos cuadrados complejos no lineales.
- [Takagi et al., identificación de modelo con pérdidas](https://www.jstage.jst.go.jp/article/kikaic/78/792/78_2808/_article/-char/en): estimación lineal/no lineal en frecuencia a partir de impedancia medida.

## Qué significa “mejor” aquí

No existe ganador por exactitud sin referencia. El notebook compara cuántos picos de baseline repite cada detector, cuántos ajustes BVD pasan controles básicos y su residuo. El baseline puntúa 100 % de coincidencia consigo mismo, por lo que queda fuera del resumen comparativo. Para elegir por precisión hacen falta picos y Q medidos independientemente o simulación validada.
