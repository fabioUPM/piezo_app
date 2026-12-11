# Estado del proyecto

## Versión inicial (0.1.0)

Incluye:

- Aplicación de escritorio Qt multiplataforma.
- Carga de varios CSV/TXT/TSV del mismo piezo y unión ordenada por frecuencia.
- Traducción y validación en segundo plano.
- Resumen de validación en la ventana.
- Gráfica interactiva para una señal seleccionable.
- Varias gráficas simultáneas del mismo piezo; selección de muestras y zoom de frecuencia sincronizados, con opción de añadir o eliminar cada panel.
- Leyenda dinámica, selección múltiple identificada por colores, marcadores y líneas verticales, tarjetas de valores con botón individual de eliminación.
- Tabla de datos normalizados.
- Exportación del CSV estandarizado.
- Análisis inicial de resonancia desde el CSV estandarizado: dos modos principales por defecto, sobretonos por orden espectral, candidatas de antirresonancia y picos ambiguos con evidencia cruzada de Z/Y/fase (API Python; aún sin panel gráfico propio).
- Prototipo comparativo de análisis de resonancia por DSP multicanal, Savitzky–Golay, CWT y clustering k-means, con notebook para disco/cilindro/paralelepípedo; comparación exploratoria sin verdad terreno.
- Extracción exploratoria de características IEEE para resonador con pérdidas (fm/fs/fr y fn/fp/fa), Q por ancho de banda, ajuste BVD local, correlaciones entre columnas medidas/derivadas y métricas de calidad del ajuste.
- Extracción condicional de parámetros de disco radial y barra transversal IEEE, método de placa de espesor, disponibilidad dieléctrica y vector de rasgos de una fila por ejemplar.
- Tres notebooks para ecuaciones IEEE por geometría, comparación de Q/BVD/candidatos y correlaciones/clasificación geométrica; entrenamiento bloqueado si no hay suficientes piezas por clase.
- Documentación de instalación, arquitectura, formatos y distribución.

## Fuera del alcance inicial

- Extracción completa del tensor piezoeléctrico o caracterización certificada de material desde un solo barrido.
- Asignación automática validada de picos a modos físicos para todas las geometrías.
- Clasificador de geometría entrenado y validado: los CSV actuales tienen una sola pieza por clase.
- Interpolación o promedio de muestras cercanas, pero no idénticas, en frecuencia.
- Edición manual de datos.
- Configuración de formatos por YAML.
- Paquetes de instalación firmados o publicación en una tienda.

## Mejoras siguientes sugeridas

1. Seleccionar varias curvas y mostrar leyenda.
2. Añadir cursor con lectura de frecuencia y valor, y elegir fase en grados/radianes.
3. Permitir fijar formato manualmente si falla la detección automática.
4. Mostrar errores y avisos en un panel con opción de copiar el informe.
5. Añadir exportación PNG/SVG y metadatos JSON.
6. Incorporar pruebas automatizadas del flujo con muestras anonimizadas.
