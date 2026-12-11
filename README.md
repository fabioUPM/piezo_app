# Piezo Data Viewer

Aplicación de escritorio para abrir medidas piezoeléctricas, normalizarlas al esquema común del proyecto, comprobarlas y explorarlas con gráficas interactivas y una tabla.

## Inicio rápido

```bash
conda create -n piezo-gui -c conda-forge python=3.12 pandas numpy scipy pyside6 pyqtgraph pip
conda activate piezo-gui
python -m pip install -e .
piezo-viewer
```

Los pasos detallados para Windows y Linux están en [Instalación](docs/installation.md).

## Rutas y notebooks

Los notebooks buscan la raíz del proyecto desde el directorio de trabajo. Abre Jupyter desde `piezo_app/` o desde `piezo_app/notebooks/` y ejecuta las celdas en orden. Los ejemplos se leen por defecto desde `dataset/`, incluido en el proyecto; puedes cambiar las rutas editables para analizar tus propias mediciones. Las salidas guardadas en los notebooks son resultados históricos y pueden no corresponder al conjunto actual: vuelve a ejecutar las celdas para actualizarlas.

En los JSON de dataset, `source_files` contiene rutas relativas a la carpeta donde está el JSON. Son metadatos de procedencia, no datos de entrenamiento. Algunos JSON históricos hacen referencia a archivos originales que no están incluidos en `dataset/` (por ejemplo, partes anteriores a la unión de medidas); esas referencias se conservan para identificar su origen, pero no se pueden abrir hasta que se aporten los archivos. Al exportar un JSON nuevo, las rutas de origen se guardan relativas al JSON; si el archivo está en otra unidad de Windows, se guarda solo su nombre y se incluye un aviso.

## Funciones de esta versión

- Selección de varios ficheros de un mismo piezo y unión ordenada por frecuencia.
- Secciones con pestañas para cargar y analizar varios piezos en una misma sesión.
- Carga de formatos configurados `.csv`, `.txt` y `.tsv`.
- Normalización y validación en segundo plano.
- Gráfica seleccionable de partes real/imaginaria, módulo y fase de Z/Y, con segundo eje Y opcional.
- Varias gráficas simultáneas para el mismo piezo, con selección de muestras y zoom en frecuencia sincronizados; los detalles de puntos aparecen una sola vez y el espacio se reparte al añadir o eliminar paneles.
- Zoom por región arrastrable, desplazamiento y restablecimiento de escala.
- Panel de puntos seleccionados ajustable en tamaño.
- Etiquetas editables por muestra seleccionada; aparecen en las gráficas y en una columna del CSV exportado.
- Análisis espectral que distingue dos modos principales por defecto, sus sobretonos y picos ambiguos, usando conductancia, admitancia, impedancia y fase.
- Analizador experimental comparativo con procesamiento digital de señal (DSP), wavelets y agrupamiento ML no supervisado; sus candidatas no se presentan como modos físicos confirmados.
- Extracción condicional de parámetros IEEE de resonadores radiales, barras y placas; conserva supuestos y estados de disponibilidad.
- Notebook para comparar extracción de resonancia, Q, BVD y correlaciones, además de un flujo de rasgos por ejemplar para futura clasificación geométrica.
- Tabla de valores estandarizados.
- Guardado del resultado combinado al esquema común CSV.

## Estructura

```text
piezo_app/
├── README.md
├── pyproject.toml
├── ANALISIS_MODOS.md             # Detección por cruces y parámetros M1/M2
├── dataset/                      # CSV de ejemplo y JSON de parámetros
├── notebooks/                    # Análisis reproducibles en Jupyter
├── config/                       # Configuración complementaria
├── docs/                         # Guías de uso, arquitectura, formatos y distribución
└── src/piezo_app/                # Paquete Python instalable
    ├── main.py, __main__.py      # Puntos de entrada
    ├── data/                     # Traducción, formatos y validación
    ├── services/                 # Carga, exportación y análisis de resonancia
    └── ui/                       # Ventana, gráficas y tabla
```

## Documentación

- [Índice de guías](docs/README.md)
- [Arquitectura](docs/architecture.md)
- [Uso](docs/usage.md)
- [Análisis de resonancias](docs/resonance-analysis.md)
- [Comparación DSP/ML y estimación de parámetros](docs/advanced-resonance-analysis.md)
- [Parámetros materiales y clasificación de geometría](docs/material-parameter-analysis.md)
- [Notebook ejecutable de resonancias](notebooks/analisis_resonancias.ipynb)
- [Notebook de extracción IEEE por geometría](notebooks/extraccion_parametros_ieee.ipynb)
- [Notebook comparativo de parámetros](notebooks/comparacion_metodos_parametros.ipynb)
- [Notebook de correlaciones/clasificación](notebooks/clasificacion_geometria_correlaciones.ipynb)
- [Notebooks: guía y catálogo](docs/notebooks.md)
- [Cálculo de M1/M2 y parámetros](ANALISIS_MODOS.md)
- [Formatos de entrada y columnas](docs/formats.md)
- [Estado y alcance](docs/project-status.md)
- [Distribución Windows/Linux](docs/packaging.md)

## Formatos y módulos existentes

La configuración de formatos está en `src/piezo_app/data/piezo_format_configs.py`. La carpeta [data](src/piezo_app/data/README.md) explica cómo se integran las copias autocontenidas del traductor y verificador existentes. Los originales de OneDrive no se modifican.

## Dependencias

PySide6 y pyqtgraph construyen la interfaz; pandas, NumPy y SciPy procesan las medidas. Para ejecutar las notebooks y el bloque opcional de clasificación, instala `python -m pip install -e ".[analysis]"` dentro del entorno del proyecto. El extra no es necesario para abrir la GUI.
