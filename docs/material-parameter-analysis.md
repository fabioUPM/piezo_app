# Parámetros piezoeléctricos y rasgos para geometría

## Interfaz del módulo

`PiezoMaterialAnalyzer.analyze_dataframe(df, sample_id=..., geometry_label=..., geometry=..., mode_assignments=...)` utiliza el analizador espectral existente y devuelve `PiezoMaterialResult`:

- `spectrum`: candidatas, seis frecuencias IEEE para resonadores con pérdidas, Q/BVD, derivadas y correlaciones.
- `ieee_parameters`: tabla larga con parámetro, valor, unidad, ecuación, supuestos y estado.
- `dielectric_parameters`: propiedades que pueden calcularse a partir de una lectura en banda dieléctrica y geometría de electrodos.
- `classification_features`: una fila por ejemplar. Usa **solo** `PiezoMaterialAnalyzer.MODEL_FEATURE_COLUMNS` como predictores; `sample_id`, `geometry_label` y metadatos de dimensión/densidad son para agrupar o describir y deben excluirse del modelo.
- `warnings`: asignaciones no confirmadas, modos acoplados y mediciones dieléctricas ausentes.

`mode_assignments` es explícito. No se convierte un máximo espectral en un modo longitudinal, radial o de espesor sin que el usuario lo asigne. Para disco radial, la asignación requiere `fs_fundamental_hz`, `fs_first_overtone_hz`, `fp_fundamental_hz` y `radius_m`. Para barra 31, requiere el par `fs_hz/fp_hz`, dimensiones, densidad y área de electrodo. Para espesor, requiere `fs_hz/fp_hz`, espesor activo y dimensión transversal menor. La geometría del cilindro de muestra no se ajusta a una fórmula de disco delgado ni a una barra esbelta sin validación modal.

## Parámetros incluidos y método preferido

| Propiedad | Método recomendado | Qué representa / condición |
|---|---|---|
| $f_m,f_s,f_r$ | máximos $|Y|$, $G$ y cruce $B=0$ | observables de resonancia con pérdidas, según IEEE 176 §6.4.2 |
| $f_n,f_p,f_a$ | máximos $|Z|$, $R$ y cruce $X=0$ | observables de antirresonancia; comprobar el emparejamiento con el mismo modo |
| $\Delta f,Q_{3dB}$ | ancho a media potencia de $G$, $Q=f_s/\Delta f$ | aproximación local para resonancia aislada |
| $R_m,L_m,C_m,C_0,Q_m$ | ajuste no lineal complejo de una rama BVD | usar solo si pasa convergencia, error, cercanía de $f_s$, límites, coherencia de Q con ancho de banda y $f_p$ ajustada con el máximo R medido |
| $k_{eff}$ | separación medida $f_s/f_p$ | factor efectivo del resonador, no constante intrínseca $k_p$ |
| $s_{11}^E,s_{12}^E,c_{11}^p,u_p,k_p,k_{31}$ | IEEE 176 §6.4.6 para disco radial | requiere primer sobretono radial correcto, densidad, radio, polarización y forma de disco |
| $s_{11}^E,k_{31},N_1$ | IEEE 176 Eqs. 143–145 para barra con campo transversal | geometría esbelta; $\epsilon_{33}^T,|d_{31}|$ además requieren BVD aceptado y electrodos confirmados |
| $k_t,c^E,s^E$ | IEEE 176 Eqs. 160–163 para placa de espesor | requiere un modo puro y relación espesor/dimensión transversal adecuada |
| $\epsilon_r,\tan\delta$ | capacitancia y disipación a 1 kHz ±200 Hz y campo <1 V/mm | medir por separado; no extrapolar una curva de resonancia |

El acoplamiento efectivo desde frecuencias medido no reemplaza $k_p$, $k_{31}$ o $k_t$. Del mismo modo, el circuito BVD describe una vecindad resonante y no determina por sí solo todo el tensor constitutivo del material.

## Lectura de los tres CSV disponibles

Los archivos contienen disco (80 kHz–4,2 MHz), cilindro (100 kHz–4,2 MHz) y paralelepípedo (10 kHz–4,8 MHz), cada uno con una muestra. Ninguno contiene datos en 800–1 200 Hz. Por ello no se reporta $\epsilon_r$ ni pérdida dieléctrica normalizada. La notebook de extracción usa como asignación radial inicial del disco $f_s\approx106,3$ kHz, primer sobretono candidato $\approx273,5$ kHz y $f_p\approx120,7$ kHz; la asignación se debe verificar en la gráfica. Con esa hipótesis, las ecuaciones producen $\sigma_p\approx0,387$, $s_{11}^E\approx1,52\cdot10^{-11}$ m²/N, $c_{11}^p\approx77,3$ GPa, $u_p\approx3,18$ km/s, $k_p\approx0,728$ y $k_{31}\approx0,403$. Son valores condicionales, no certificados.

Para el paralelepípedo se muestra una hipótesis longitudinal 31 con $f_s\approx61,44$ kHz y $f_p\approx64,20$ kHz; la relación ancho/espesor incumple ligeramente la guía de barra y se etiqueta como aproximación. No se asigna un modo material al cilindro de forma automática: con altura/diámetro 2,5, múltiples picos cercanos y sin orientación/electrodos documentados, hace falta confirmar el modo primero.

## Correlaciones y clasificación

Las correlaciones calculadas entre columnas de un barrido describen el cambio con frecuencia y relaciones algebraicas entre $Z$ y $Y$; no equivalen a replicados materiales. Para clasificar geometría, cada CSV se resume a **una fila por ejemplar físico**. No se entrenan puntos de frecuencia como muestras independientes.

Los tres archivos disponibles tienen una sola pieza por geometría. Las matrices de correlación entre clases son ilustrativas y el notebook bloquea el entrenamiento. El código opcional compara SVM-RBF, Random Forest y Extra Trees solo al haber al menos cinco piezas independientes de cada clase. Esto es un umbral exploratorio, no suficiente para una afirmación de rendimiento; la selección final debe usar más especímenes, partición por pieza/lote y un conjunto externo. El módulo no usa dimensión, clase o nombre de archivo como predictor.

Instalación opcional de dependencias para notebooks:

```bash
python -m pip install -e ".[analysis]"
```

## Referencias

- [ANSI/IEEE Std 176-1987, §6.4 y §6.4.6–6.4.7](https://studylib.net/doc/27307332/ieee-std-176-1987-standard-on-piezoelectricity).
- [Pérez et al., *Numerical Characterization of Piezoceramics Using Resonance Curves*](https://pmc.ncbi.nlm.nih.gov/articles/PMC5456513/).
- [EN 50324-2, §8.1](https://cdn.standards.iteh.ai/samples/7541/a546524460fb43fd8b7e6a52a07b51ab/SIST-EN-50324-2-2004.pdf).
- [scikit-learn: validación con grupos](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupKFold.html).
