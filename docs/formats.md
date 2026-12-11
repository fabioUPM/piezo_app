# Formatos de entrada y esquema normalizado

## Configuración de formatos

Los formatos se describen en `src/piezo_app/data/piezo_format_configs.py`, dentro del diccionario `FORMATS`. Para incorporar una exportación:

1. Añada una clave única con descripción, delimitador y separadores numéricos.
2. Configure `header_contains` con fragmentos de cabecera que distingan ese instrumento.
3. Mapee cada columna de entrada a una clave canónica.
4. Declare en `phase_units` si las fases de origen llegan en grados o radianes.
5. Pruebe la configuración con un fichero real y compruebe el informe antes de distribuirla.

Una configuración debe evitar tokens de cabecera que coincidan con varios formatos. Si el formato no se detecta, se puede añadir en el futuro un selector explícito de formato a la ventana.

## Columnas canónicas

Todas las frecuencias se expresan en Hz, impedancias en ohmios, admitancias en siemens y fases en radianes.

| Columna | Significado |
|---|---|
| `frequency_hz` | Frecuencia de medida |
| `z_real_ohm`, `z_imag_ohm` | Partes real e imaginaria de la impedancia |
| `z_magnitude_ohm`, `z_phase_rad` | Módulo y fase de impedancia |
| `y_real_s`, `y_imag_s` | Partes real e imaginaria de la admitancia |
| `y_magnitude_s`, `y_phase_rad` | Módulo y fase de admitancia |

El traductor deriva formas polar/rectangular y el recíproco complejo Z/Y cuando hay datos suficientes. Una magnitud sin fase no permite reconstruir las partes real e imaginaria; esos campos se mantienen vacíos.

## Metadatos

El traductor conserva metadatos de cabecera como información auxiliar durante la lectura. El CSV normalizado contiene las nueve columnas canónicas; cuando se guarda desde la interfaz, se añade además `selection_label`, con la etiqueta personalizada de las muestras marcadas y celdas vacías en las filas no seleccionadas. El conversor directo del traductor sigue escribiendo solo las nueve columnas canónicas.
