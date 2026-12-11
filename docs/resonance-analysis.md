# Resonancias principales y sobretonos

## Alcance

`ResonanceAnalyzer` lee el CSV normalizado por el traductor o recibe su DataFrame. Detecta picos eléctricos, agrupa dos resonancias principales por defecto y presenta los picos restantes como sobretonos o como candidatas sin clasificar. No modifica los datos fuente.

Los nombres `M1`, `M2` identifican las resonancias principales por orden creciente de frecuencia. No determinan por sí solos que sean radial, de espesor o longitudinal; eso requiere conocer la geometría/polarización o una identificación modal independiente.

## Qué señales utiliza

- **Resonancia candidata:** máximo local de conductancia `G = Re(Y)`.
- **Antirresonancia candidata:** máximo local de `|Z|`.
- **Comprobación cruzada:** en una ventana de ±0,5 % de la frecuencia del pico (o tres intervalos de muestreo si son mayores), busca un máximo de `|Y|` y un mínimo de `|Z|` para resonancias; un mínimo de `|Y|` para antirresonancias. También informa el recorrido local de la fase de Z. El número de coincidencias se expone como `channel_support_count` y el recorrido de fase como `z_phase_span_rad`.

La respuesta real puede tener pérdidas; por eso los extremos de conductancia, admitancia y módulo de impedancia pueden no coincidir exactamente. El módulo informa candidatas y comprobaciones, no una única frecuencia exacta impuesta por el estándar. IEEE 176-1987 y los estudios de resonadores con pérdidas distinguen varias frecuencias características. [IEEE 176-1987](https://rfc.nop.hu/ieee2/ANSI-IEEE%20Std%20176-1987.pdf), [análisis de resonancias con pérdidas](https://pmc.ncbi.nlm.nih.gov/articles/PMC5456465/).

## Modos principales y sobretonos

Por defecto se eligen como principales los dos picos con mayor valor de conductancia; se ordenan por frecuencia como M1 y M2. Se puede cambiar `principal_mode_count` o fijar objetivos con `principal_mode_frequencies_hz` si el material o el barrido requieren supervisión.

Los candidatos entre dos modos principales se muestran como sobretonos de la familia del modo inferior, según su orden espectral. **No se exige que sus frecuencias sean múltiplos enteros:** los sobretonos de una geometría radial, por ejemplo, no tienen por qué seguir `n × f0`. Para frecuencias posteriores al último modo principal, solo se aceptan como armónico si el cociente se aproxima a un entero de orden 2 o superior dentro de un 8 %. Los picos cercanos que no cumplen esa regla aparecen en `unclassified_candidates`, no se fuerzan dentro de una familia.

La antirresonancia asociada se empareja con la primera candidata posterior a cada resonancia y anterior a la siguiente resonancia detectada. Es una heurística de vecindad; `pair_status` la identifica como pareja candidata.

## Columnas utilizadas

1. `frequency_hz` es obligatoria y se trata en Hz.
2. El módulo construye Z a partir de `z_real_ohm`/`z_imag_ohm` o, si faltan, desde `z_magnitude_ohm`/`z_phase_rad`. También admite las columnas Y equivalentes y usa `Z = 1/Y` si no hay Z.
3. Usa la Y traducida para conductancia y módulo de admitancia, y Z para módulo, componentes y fase. Si existen ambas, comprueba la reciprocidad y avisa si la mediana de `|Z·Y−1|` supera el 5 %.
4. Ignora `selection_label`, que puede aparecer en los CSV exportados desde la GUI.
5. Las frecuencias duplicadas exactas se promedian en una copia temporal. El archivo de entrada no se modifica.

## Uso desde Python

```python
from piezo_app.services.resonance_analysis import ResonanceAnalyzer

analyzer = ResonanceAnalyzer(
    prominence_db=1.5,
    min_distance_hz=None,
    principal_mode_count=2,
)
result = analyzer.analyze_csv("medida_normalizada.csv")

print(result.modes)                   # solo M1, M2 principales
print(result.overtones)               # sobretonos agrupados por familia
print(result.unclassified_candidates) # picos cercanos/ambiguos
print(result.warnings)
```

También acepta un DataFrame: `analyzer.analyze_dataframe(dataframe)`.

`result.resonance_candidates` lista todos los máximos de conductancia y su evidencia en |Y|, |Z| y fase; `result.antiresonance_candidates` lista los máximos de |Z| y la evidencia local de |Y|/fase. Las frecuencias interpoladas se estiman con una parábola local en escala dB; `sample_frequency_hz` conserva el punto real del barrido. `sample_value` está en S para resonancias y en Ω para antirresonancias.

## Umbral y limitaciones

- `prominence_db=1.5` es un punto de partida para conservar sobretonos menos intensos; baja el umbral si quieres más candidatas o súbelo si hay demasiadas ondulaciones.
- `principal_mode_count=2` es una hipótesis de trabajo apropiada para este análisis, no una regla universal. Si hay más o menos modos principales, cámbialo o proporciona objetivos de frecuencia.
- Los extremos del barrido no se aceptan como máximos locales, porque faltan vecinos por uno de sus lados.
- La interpolación no compensa un barrido demasiado grueso para una resonancia estrecha.
- Picos acoplados, artefactos y solapamientos permanecen como candidatas dudosas para revisión; no deben convertirse automáticamente en modos u armónicos.
- No se estiman todavía constantes materiales ni se ajusta un circuito BVD.

La extracción de constantes desde impedancia compleja es más fiable cuando los modos están suficientemente separados; el acoplamiento modal complica la identificación. [Ejemplo de caracterización de cerámicas piezoeléctricas](https://pmc.ncbi.nlm.nih.gov/articles/PMC8348714/).
