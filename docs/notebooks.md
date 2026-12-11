# Guía de notebooks

Los notebooks son análisis independientes de la ventana principal. Abre Jupyter desde la raíz de `piezo_app` o desde `notebooks/`, con el entorno de análisis instalado según [instalación](installation.md). Selecciona el kernel adecuado y ejecuta las celdas en orden. Las rutas de entrada son editables y, por defecto, apuntan a `dataset/` dentro del proyecto.

| Notebook | Entrada y finalidad |
|---|---|
| [analisis_resonancias.ipynb](../notebooks/analisis_resonancias.ipynb) | CSV normalizado; candidatos, modos y sobretonos del analizador de resonancias. |
| [comparacion_analizadores_resonancia.ipynb](../notebooks/comparacion_analizadores_resonancia.ipynb) | CSV de ejemplo; comparación exploratoria de detectores DSP/ML y parámetros. |
| [diferencia_fases_impedancia_admitancia.ipynb](../notebooks/diferencia_fases_impedancia_admitancia.ipynb) | CSV normalizado; cruces de fase y tratamiento de cruces próximos. |
| [extraccion_parametros_ieee.ipynb](../notebooks/extraccion_parametros_ieee.ipynb) | CSV y supuestos de geometría/material; cálculos condicionales de parámetros. |
| [comparacion_metodos_parametros.ipynb](../notebooks/comparacion_metodos_parametros.ipynb) | CSV de ejemplo; comparación de métodos de extracción. |
| [clasificacion_geometria_correlaciones.ipynb](../notebooks/clasificacion_geometria_correlaciones.ipynb) | CSV de ejemplo y sus metadatos; relaciones y clasificación exploratoria por geometría. |
| [analisis_m1_ml.ipynb](../notebooks/analisis_m1_ml.ipynb) | Carpeta de JSON exportados; DataFrame de M1, correlaciones, PCA y clasificación exploratoria. |
| [anomalias_cuadrados_zumbadores.ipynb](../notebooks/anomalias_cuadrados_zumbadores.ipynb) | JSON de cuadrados y zumbadores; estadística, PCA y alertas de anomalías por grupo. |

Para analizar datos propios, modifica `CSV_PATH`, `CSV_PATHS`, `FILES` o `CARPETA`, según la celda de configuración del notebook. El CSV debe tener el formato normalizado indicado en [formatos](formats.md); los notebooks de JSON esperan el formato exportado por la aplicación. Puedes utilizar rutas relativas a la raíz del proyecto o rutas que elijas en tu sistema.

Los notebooks pueden contener resultados guardados de una ejecución anterior: vuelve a ejecutar las celdas para reflejar los datos actuales. Algunas celdas permiten exportar resultados de forma opcional; comprueba el nombre de destino antes de activarlas para evitar sobrescribir un fichero. Los resultados DSP, ML, BVD y las asignaciones modales deben revisarse: una correlación o alerta no demuestra una propiedad física o un defecto. La validación de clasificadores requiere suficientes piezas independientes y, para agrupar repeticiones, un mapa `archivo,pieza_id`.
