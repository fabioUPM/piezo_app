# Uso de la aplicación

## Abrir medidas

1. Inicie Piezo Data Viewer.
2. Pulse **Añadir piezo…** y seleccione uno o varios ficheros de medidas del mismo piezoeléctrico. Si selecciona varios, se unirán en una única sección.
3. Para cargar otro piezo, vuelva a pulsar **Añadir piezo…** y seleccione sus ficheros. Cada carga crea una pestaña independiente con sus gráficas, selecciones, tabla, informe y exportación. Puede cambiar entre piezos con las pestañas superiores y cerrar una sección con su **×**.
4. La aplicación normaliza los ficheros, los une y ordena las muestras por frecuencia. Cada sección informa del estado de validación, número de ficheros y muestras, frecuencias repetidas resueltas y rango resultante.

Los archivos originales no se sobrescriben. La lectura, unión y validación se ejecutan en segundo plano para mantener disponible la ventana.

### Cómo se unen las frecuencias

- Las filas se ordenan de menor a mayor frecuencia.
- Si la misma frecuencia exacta aparece en varios ficheros, se conserva una fila: primero se prefiere la que tenga más cantidades medidas y, si hay empate, la del fichero seleccionado antes.
- Frecuencias cercanas pero no idénticas se conservan como muestras distintas. No se interpola ni se promedian datos.
- Las repeticiones dentro de un mismo fichero se conservan.

## Explorar las gráficas

La pestaña **Gráficas** muestra simultáneamente los paneles del piezo, uno debajo de otro, y la lista de datos seleccionados queda debajo de todas las gráficas. El espacio se distribuye por igual entre las gráficas visibles: una ocupa toda el área disponible y, al añadir o eliminar paneles, se reajusta el tamaño de las restantes. Pulse **Añadir gráfica** para crear otro panel y el botón **×** del panel para eliminarlo. Todos los paneles comparten los mismos puntos seleccionados: añadir o quitar una muestra en una gráfica actualiza las demás. Los marcadores se sitúan sobre la curva de cada panel y la lista con los valores de las muestras aparece una sola vez. El zoom de frecuencia (eje X) también se sincroniza; el eje Y conserva la escala adecuada para la señal que muestra cada panel. La tabla y los datos cargados se mantienen disponibles aunque se eliminen todos los paneles; se puede añadir una nueva gráfica cuando se quiera.

En cada panel, elija una señal para el eje Y izquierdo. Si quiere comparar otra magnitud con una escala distinta, elija también una señal en **Eje Y derecho**. La segunda señal se dibuja con su propia escala vertical a la derecha y ambas quedan identificadas en la leyenda. El mismo campo no se puede seleccionar en los dos ejes. El eje X representa la frecuencia en Hz.

Al ampliar o desplazar por frecuencia, la escala del eje Y derecho se ajusta a la parte visible de su serie. Los puntos seleccionados y sus etiquetas aparecen sobre ambas curvas cuando hay un valor para cada eje.

Para ampliar una zona concreta, pulse **Zoom por región** y arrastre un rectángulo sobre el gráfico. Vuelva a pulsar el botón para salir de ese modo y recuperar el desplazamiento normal. **Restablecer zoom** vuelve a encuadrar los datos completos.

Haga clic cerca de una muestra para añadirla a la selección. Cada muestra recibe una etiqueta inicial (`P1`, `P2`, …), que puede editarse en su tarjeta. El mismo nombre y color aparecen en todos los gráficos, sobre las curvas y en la lista común de valores Z/Y. Pulse la **×** de una tarjeta para quitar esa selección; también puede usar **Ctrl+clic** sobre el punto o **Limpiar puntos seleccionados** para borrar todas. Al cambiar la señal Y, la leyenda se actualiza y se conservan las selecciones. **Restablecer zoom** ajusta los ejes a los datos completos de la señal actual.

El panel común de puntos seleccionados se puede hacer más alto o más bajo arrastrando el divisor entre todas las gráficas y la lista.

Las fases se muestran en radianes, que es la unidad del CSV estandarizado. La conversión de fase para representación en grados puede añadirse como opción de visualización sin cambiar los datos exportados.

## Consultar la tabla

La pestaña **Datos normalizados** presenta el DataFrame canónico con las columnas disponibles. Las cantidades no informadas se dejan vacías; el traductor puede completar representaciones complejas cuando la información de entrada lo permite.

## Interpretar el informe

- **Válido** significa que no se encontraron errores según las comprobaciones del verificador.
- **Aviso** identifica condiciones que se pueden revisar, pero que no invalidan necesariamente el conjunto.
- **Error** señala incumplimientos que conviene corregir antes de usar o compartir el archivo.

La aplicación permite inspeccionar los datos aunque el informe marque errores si el traductor pudo leerlos.

## Exportar

En la sección del piezo, pulse **Guardar este piezo como CSV…** para exportar solo las medidas de esa pestaña. El archivo contiene las columnas canónicas en SI, ordenadas por frecuencia y sin índice de pandas, además de `selection_label`. Esta última columna contiene la etiqueta personalizada en las filas seleccionadas y queda vacía en las demás. Las señales elegidas y el nivel de zoom no cambian el contenido exportado.

Para generar un dataset de parámetros, seleccione la forma y pulse **Generar dataset JSON…**. El JSON incluye las frecuencias y parámetros disponibles de M1/M2, `null` para valores ausentes, procedencia y avisos. Las rutas de `source_files` son relativas al directorio del JSON; para un origen en otra unidad Windows se guarda el nombre y un aviso. La pestaña **Parámetros por modo** muestra los valores calculados. Revise las alertas de M2 y los límites explicados en [modos y parámetros](../ANALISIS_MODOS.md): una detección automática no confirma la naturaleza física de un modo.
