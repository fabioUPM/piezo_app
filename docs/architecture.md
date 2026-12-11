# Arquitectura

## Objetivo

La aplicación de escritorio permite cargar y normalizar medidas piezoeléctricas, revisar su validación, explorar señales y calcular indicadores de resonancia. Los análisis materiales y modelos equivalentes son herramientas adicionales con supuestos y limitaciones documentados; no constituyen una certificación normativa.

## Capas

```text
Interfaz Qt (ui/)
       │ acciones del usuario / resultados
       ▼
Servicios de aplicación (services/)
       ├── DataService
       │     ├── Traductor (data/piezo_data_translator.py)
       │     ├── Configuración (data/piezo_format_configs.py)
       │     └── Verificador (data/piezo_data_validator.py)
       ├── PhaseCrossingAnalyzer (phase_crossing_analysis.py)
       ├── ResonanceAnalyzer (resonance_analysis.py)
       ├── AdvancedResonanceAnalyzer (advanced_resonance_analysis.py)
       └── Análisis material (piezo_material_analysis.py)
```

- **`ui/`** contiene widgets y presentación. No debe interpretar formatos de instrumentos ni duplicar reglas de validación.
- **`services/`** coordina operaciones de alto nivel y separa el código de interfaz de los módulos de datos.
- **`data/`** contiene las reglas de traducción, configuración y validación reutilizadas del programa existente.
- **`main.py`** crea `QApplication`, la ventana principal y el bucle de eventos.

## Flujo de carga

1. El usuario selecciona uno o varios ficheros del mismo piezo en `MainWindow`; cada carga crea una instancia `PiezoWorkspace` con estado aislado.
2. `LoadWorker`, un hilo Qt, llama a `DataService.load_many_and_merge()` para no bloquear la interfaz durante la lectura y unión.
3. El traductor normaliza cada fichero a las columnas canónicas.
4. `DataService` concatena las filas, resuelve duplicados de frecuencia exacta entre ficheros según completitud y orden de selección, y ordena el resultado por frecuencia. No interpola ni promedia.
5. El verificador comprueba el DataFrame unido y genera un `ValidationReport`.
6. La sección del piezo presenta el resumen, actualiza su tabla y entrega su DataFrame a todos sus paneles `PlotPanel`; otras secciones mantienen sus propios datos y estado.
7. La exportación conserva el orden y formato numérico canónico y añade `selection_label` para las muestras seleccionadas en la sesión.
8. Cada sección analiza los grupos de cruces y presenta M1/M2 y los parámetros disponibles. `NaN` indica que no se ha podido obtener un valor. Al generar un JSON se exportan forma y parámetros por modo; no se garantiza la identificación física de los modos. Véase [modos y parámetros](../ANALISIS_MODOS.md).

## Decisiones de implementación

- **PySide6** proporciona ventanas, controles, señales y gestión de hilos Qt.
- **pyqtgraph** dibuja una o dos señales por panel, con ViewBox enlazados por frecuencia y escalas Y independientes; permite zoom por rectángulo, desplazamiento y restablecimiento de escala.
- **pandas/NumPy** son la representación interna de datos y soportan las operaciones vectorizadas.
- `QTableView` y `DataFrameTableModel` presentan el DataFrame bajo demanda, evitando construir un widget por cada celda.
- El gráfico mantiene los datos completos y delega el recorte/downsampling visual a pyqtgraph. La exportación nunca usa los datos reducidos de la vista.
- Los paneles `PlotPanel` muestran curvas distintas sobre el mismo DataFrame y aparecen simultáneamente. La selección de filas, sus etiquetas editables y el rango de frecuencia X se comparten y sincronizan entre paneles; cada Y conserva su escala apropiada a la señal. El usuario puede añadir o eliminar paneles sin volver a cargar el piezo. Cada clic añade una fila con identificador y color estables; su tarjeta incluye un campo editable y un botón de eliminación, y ese mismo color se usa para el punto, la línea vertical y la etiqueta en cada eje visible. Ctrl+clic y el botón de limpieza general también están disponibles. El restablecimiento del zoom fija rangos a partir de la curva actual, sin incluir overlays.
- El modo **Zoom por región** activa `ViewBox.RectMode`: arrastrar un rectángulo amplía esa región. El divisor vertical del gráfico permite cambiar en tiempo real el espacio asignado al gráfico y al panel de selecciones.

## Errores y validación

Los errores que impiden la lectura aparecen en un diálogo. Si el fichero se puede leer pero el verificador encuentra errores, la aplicación conserva la tabla y presenta el informe para que el usuario pueda inspeccionar el problema. Los avisos no se convierten automáticamente en errores.

## Mantenimiento de los módulos existentes

Las copias bajo `data/` mantienen la aplicación portable y evitan depender de una ruta local de OneDrive. Los originales permanecen en `programa/`. Al actualizar uno, copie el cambio correspondiente a esta aplicación y revise las importaciones del paquete. Consulte [capa de datos](../src/piezo_app/data/README.md).
