# Distribución

## Entornos reproducibles

Mantenga un entorno por plataforma. Para preparar una instalación de desarrollo, use el procedimiento de [instalación](installation.md). Para crear un archivo explícito de dependencias Conda en cada sistema:

```bash
conda env export --from-history > environment.yml
```

Revise el archivo antes de compartirlo; un `environment.yml` puede contener rutas locales o paquetes específicos de una plataforma.

## Ejecutable con PyInstaller

PyInstaller se incluye como extra opcional:

```bash
python -m pip install -e ".[package]"
pyinstaller --name PiezoDataViewer --windowed --clean src/piezo_app/main.py
```

La carpeta resultante está en `dist/`. Para una primera distribución, `--onedir` (comportamiento predeterminado) suele ser más fácil de depurar que un único ejecutable. Pruebe el paquete en un equipo limpio del mismo sistema operativo.

## Windows y Linux

Genere y valide el paquete en el sistema operativo de destino. PyInstaller no convierte una compilación de Windows en Linux ni al revés. En Linux, el destino también debe disponer de una versión de glibc compatible con la compilación; conviene construir en la distribución Linux más antigua que se quiera soportar.

## Licencias

PySide6/Qt se distribuye bajo opciones LGPLv3/GPLv3 y comercial; revise las obligaciones aplicables al modo de distribución del programa. pyqtgraph y sus dependencias tienen sus propias licencias, que deberán acompañar cualquier distribución. Esta nota es informativa y no sustituye una revisión legal.
