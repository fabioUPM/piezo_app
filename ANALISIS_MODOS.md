# Detección de modos y parámetros derivados

Este documento describe la implementación de `src/piezo_app/services/phase_crossing_analysis.py`, utilizada en la aplicación para analizar un barrido normalizado de un piezoeléctrico. La pestaña «Parámetros por modo» presenta los resultados; «Estado y validación» muestra los cruces y su estado. Los cálculos son estimaciones a partir del CSV, no una caracterización completa conforme a IEEE 176.

## Datos de entrada

La frecuencia está en Hz, la impedancia en Ω y la admitancia en S. Se emplean `frequency_hz`, `z_real_ohm`, `z_imag_ohm`, `z_magnitude_ohm` y `y_real_s` para detectar cruces; el cálculo de parámetros requiere además `y_imag_s`. Se definen

```text
Z = R + jX        Y = G + jB
```

El análisis convierte columnas a números, descarta filas incompletas y frecuencias no positivas, ordena y promedia las frecuencias repetidas. La detección requiere al menos nueve muestras con los valores por defecto; los parámetros requieren al menos cinco. No se verifica aquí que `Y = 1/Z`: datos incoherentes afectan a los resultados.

## Detección de cruces y agrupación

1. Se buscan cambios de signo en la reactancia medida `X = Im(Z)`. Para un cambio entre dos muestras se interpola linealmente: `f_cruce = f0 - X0·(f1-f0)/(X1-X0)`. También se considera una muestra exactamente cero seguida de una no nula.
2. Se filtra X mediante una mediana de 5 muestras y un filtro Savitzky–Golay de 9 muestras y orden 2. Sobre el residuo entre X y la curva suavizada se calcula `sigma = 1,4826·mediana(|residuo - mediana(residuo)|)`. La histéresis es `max(3·sigma, epsilon numérico)`.
3. Los cruces originales próximos se agrupan en orden ascendente si la separación al cruce anterior no supera `max(5·paso_local, 0,002·frecuencia)`. El paso local es la mediana de las diferencias entre frecuencias cercanas. Así, varios cambios de signo próximos pueden representar un único evento.
4. Para cada grupo se examina una ventana de radio `max(5·paso_local, 0,005·frecuencia_central)`, con centro en la mediana de los cruces originales. Se localiza el cruce suavizado más cercano al centro y se interpola. Si no existe y hay evidencia fuerte de resonancia, se usa un cruce original representativo; de lo contrario, la frecuencia del grupo es `NaN`.
5. Se considera persistente un signo cuando las 3 muestras anteriores y las 3 posteriores al cruce suavizado quedan fuera de la banda de histéresis con los signos correspondientes. La persistencia y los extremos de G, R y |Z| describen la calidad, pero no eliminan grupos antes del emparejamiento.

La evidencia se calcula comparando los extremos locales con la mediana de las muestras de ambos bordes de la ventana: para resonancia, `Gmáx/Gborde ≥ 1,15` o `|Z|mín/|Z|borde ≤ 0,85`; para antirresonancia, `Rmáx/Rborde ≥ 1,15` o `|Z|máx/|Z|borde ≥ 1,15`. Evidencia fuerte significa `Gmáx/Gborde ≥ 1,50` o `|Z|mín/|Z|borde ≤ 0,70`. Los cocientes no se calculan si el valor de referencia no es positivo.

Los estados de cada cruce son `accepted` (persistencia y evidencia), `accepted_irregular` (aceptado por evidencia fuerte sin persistencia) y `ambiguous_noise` (revisar). La interfaz muestra respectivamente «confirmada», «cruce irregular» y «revisar». La etiqueta indica un criterio automático, no una confirmación experimental.

## Pares M1 y M2

Los grupos ordenados por frecuencia se emparejan consecutivamente: 1–2, 3–4, etc. El primer miembro se denomina ida o resonancia `fs`; el segundo, vuelta o antirresonancia `fp`. El primer par es M1 y el último par es M2, siempre que existan al menos dos pares. Si solo existe un par, M2 es `NaN`; un grupo final sin pareja no se utiliza. Un par puede incluir una frecuencia `NaN` si no se pudo resolver el cruce suavizado.

Como verificación conservadora de M2, se calcula |Y| = 1/|Z| y se aplica una mediana de 9 muestras. Si hay al menos dos pares y suficientes muestras después del primer par, se compara la mediana del último 2 % del barrido (mínimo 5 muestras) con la del 2 % anterior y con el máximo posterior a M1. Si la primera es mayor que la segunda y alcanza al menos el 95 % de ese máximo, M2 se marca no resuelto y sus valores se exportan como null. Esta heurística puede rechazar un M2 real en un barrido dominado por una respuesta capacitiva creciente, o no detectar un modo fuera de rango; no identifica armónicos. Debe revisarse la gráfica y, si procede, ampliarse el barrido. M1 y la tabla interna de pares no se alteran.

La calidad del par se marca `validated` si el primer grupo tiene evidencia de resonancia y el segundo evidencia de antirresonancia; en caso contrario es `review`. Esta calidad no cambia la selección. El algoritmo empareja por orden **sin verificar la dirección real de cada cambio de signo**. Un cruce espurio, un modo fuera del rango o un número impar de grupos puede alterar las parejas. El primer y último par son una regla de trabajo, no una identificación demostrada de modos fundamentales o sobretonos.

En `disco/example_d.csv`, los resultados comprobados fueron aproximadamente M1 = 106,320/120,680 kHz y M2 = 1,976/2,205 MHz. La frecuencia M2 debe revisarse visualmente: uno de sus cruces recibió el estado «revisar».

## Parámetros por modo

Los cálculos siguientes solo se realizan si `fs` y `fp` son finitas, `fs < fp` y ambas están dentro del rango de las filas válidas. De lo contrario los valores derivados son `NaN`. Las componentes de Z e Y en cada frecuencia se interpolan linealmente por separado; después se calcula el módulo. Son valores interpolados de la curva, no necesariamente muestras medidas directamente.

| Parámetro mostrado | Cálculo | Unidad |
|---|---|---|
| Separación | `fp - fs` | Hz |
| Relación | `fp/fs` | adimensional |
| Acoplamiento efectivo al cuadrado | `k_eff² = 1 - (fs/fp)²` | adimensional |
| Acoplamiento efectivo | `k_eff = sqrt(k_eff²)` | adimensional |
| Impedancia y admitancia en cada cruce | `R`, `X`, `G`, `B`, `|Z| = sqrt(R²+X²)`, `|Y| = sqrt(G²+B²)` | Ω o S |
| Contraste de impedancia | `|Z(fp)|/|Z(fs)|` | adimensional |
| Contraste de conductancia | `G(fs)/G(fp)` | adimensional |
| Figura de mérito | `k_eff²·Q_3dB` | adimensional |

Los cocientes con denominador cero se presentan como `NaN`. `k_eff` es una estimación basada en la separación de frecuencias: no debe confundirse con `kp`, `k31` o `kt` obtenidos con las ecuaciones, geometría y condiciones correspondientes. Además, aquí `fs` y `fp` son nombres operativos para cruces de fase; en una pieza con pérdidas no tienen por qué coincidir con las frecuencias de máximo de G, máximo de R, mínimo de |Z| o máximo de |Z|.

## Ancho de banda y Q

Se busca el máximo de conductancia en una ventana alrededor de `fs` cuyo radio es `max(0,25·(fp-fs), 6·paso_mediano)`, limitado al barrido. Su frecuencia de muestra es `f_G`. La línea de base es la mediana de las primeras y últimas `max(2, min(8, n//5))` muestras de esa ventana. El nivel de semialtura es `G_base + (G_máx-G_base)/2`. Se buscan los cruces más cercanos a ambos lados del máximo y se interpolan linealmente:

```text
ancho de banda = f_derecha - f_izquierda
Q_3dB = f_G / ancho de banda
```

Se muestra `NaN` si hay menos de cinco muestras, el pico no supera la línea de base o no se encuentran ambos cruces. Este Q es una estimación local dependiente de la resolución, el ruido, el fondo y los modos próximos; no equivale automáticamente al Q mecánico normalizado IEEE. Un máximo de otro modo dentro de la ventana puede producir un resultado incorrecto. Comprueba visualmente el pico y los dos puntos de semialtura, especialmente cuando el estado del cruce indique revisión.

## Exportación y límites

«Generar dataset JSON» guarda la forma seleccionada y todos los parámetros de M1/M2 con sus nombres y unidades SI en las claves. Los valores ausentes o no finitos se guardan como `null`; el esquema es `piezo-mode-dataset/v2`. Las frecuencias conservan las claves anteriores `resonance_hz` y `antiresonance_hz`. La forma seleccionada no cambia las ecuaciones descritas.

## Extremos, fases y ajuste BVD

Se buscan el mínimo local de |Z| y el máximo de |Y| alrededor de fs, y los máximos de R y |Z| alrededor de fp. Cada ventana tiene radio `max(0,25·(fp−fs), 6·paso_mediano)`. Se informan las frecuencias y valores de las muestras extremas, y sus diferencias con el cruce correspondiente; si el extremo cae en el borde de la ventana se devuelve NaN. El máximo de G corresponde a la ventana utilizada para el cálculo de Q. Los límites de semialtura se exportan por separado. Las fases en los cruces se calculan a partir de las componentes complejas interpoladas, en radianes.

La capacitancia aparente `B/(2πf)` y el cociente de pérdidas `G/B` se calculan en la frecuencia válida más baja del CSV, que también se informa. El segundo se limita a G no negativa y B positiva. Son valores aparentes en esa frecuencia, no una medición garantizada de capacitancia estática o pérdidas intrínsecas, y pueden estar influidos por modos y parásitos.

El ajuste BVD local usa una rama móvil serie y capacitancia y conductancia paralelas. El indicador `bvd_fit_accepted` es 1 cuando el ajuste supera los controles de convergencia, residual, límites y frecuencia propios del ajuste y además su Q difiere como máximo un 30 % del Q por ancho de banda y su frecuencia paralela calculada difiere como máximo un 5 % del cruce fp. Un 0 indica rechazo; se conserva el error normalizado disponible, pero Rm, Lm, Cm, C0 y Q se muestran como NaN. La aceptación no demuestra la identificación física del modo ni que el circuito sea único. Si falta el par, todos estos campos son NaN. No se obtienen automáticamente constantes intrínsecas del material.
