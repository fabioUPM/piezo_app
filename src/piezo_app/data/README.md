# Capa de datos

Esta carpeta contiene el traductor, la configuración de formatos y el verificador que utiliza la GUI.

- `piezo_data_translator.py` lee exportaciones configuradas y las normaliza al esquema SI común. Su método `read_dataframe()` entrega un DataFrame y metadatos; `write_dataframe()` guarda únicamente las columnas canónicas.
- `piezo_format_configs.py` define los formatos de origen que se reconocen automáticamente.
- `piezo_data_validator.py` revisa el DataFrame normalizado y produce un informe con errores y avisos.
- `../services/data_service.py` coordina los tres componentes para la interfaz.

Los módulos se copiaron desde `programa/traductor` y `programa/verificador` del proyecto del usuario para que esta aplicación sea autocontenida y multiplataforma. La copia de la aplicación no altera esos originales. Si se corrige el traductor o verificador original, hay que trasladar el cambio aquí y conservar la importación relativa del verificador (`.piezo_data_translator`).

Para agregar un formato, añada una entrada a `FORMATS` en `piezo_format_configs.py`: delimitador, separador decimal, textos que identifican la cabecera, mapa de nombres de columna y unidades de fase. Use las claves canónicas definidas en `OUTPUT_COLUMNS`. No añada lógica específica de interfaz en estos módulos.
