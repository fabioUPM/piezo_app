# Instalación y ejecución

## Requisitos

- Windows 10/11 de 64 bits o una distribución Linux de escritorio compatible con Qt 6.
- Miniconda/Anaconda o Miniforge.
- Python 3.12 o posterior.

El proyecto usa la estructura `src/`: ejecuta los comandos de instalación desde la carpeta que contiene `pyproject.toml`. Tras clonar el repositorio, entra en su carpeta:

```powershell
# PowerShell en Windows: sustituye la ruta por la carpeta donde clonaste.
Set-Location -LiteralPath 'C:\ruta\al\repositorio\piezo_app'
```

```bash
# Linux: sustituye la ruta por la carpeta donde clonaste.
cd /ruta/al/repositorio/piezo_app
```

Si el repositorio se clona en una carpeta llamada directamente `piezo_app`, entra en ella; no dupliques el nombre de carpeta en la ruta. En PowerShell usa comillas si hay espacios y no utilices `cd /d`, que corresponde a otra consola.

## Crear el entorno

Desde Anaconda Prompt/Miniconda Prompt en Windows o una terminal en Linux:

```bash
conda create -n piezo-gui -c conda-forge python=3.12 pandas numpy scipy pyside6 pyqtgraph pip
conda activate piezo-gui
```

Desde la carpeta que contiene `pyproject.toml`, instalar la aplicación en modo editable:

```bash
python -m pip install -e .
```

La instalación editable permite que los cambios locales en el código se usen al iniciar la aplicación. No modifica `base`.

### Dependencias

La instalación de la aplicación usa las versiones declaradas en `pyproject.toml`: NumPy ≥ 2.0, pandas ≥ 2.2, SciPy ≥ 1.13, PySide6 ≥ 6.8 y pyqtgraph ≥ 0.14. Python debe ser ≥ 3.12. Pip resuelve estas dependencias al instalar el paquete.

Para los notebooks de gráficos y aprendizaje automático instala también el extra de análisis desde la misma carpeta:

```bash
python -m pip install -e ".[analysis]"
```

Ese extra incluye Matplotlib, scikit-learn y Jupyter. Los extras opcionales `.[yaml-config]` y `.[package]` instalan, respectivamente, PyYAML y PyInstaller; no son necesarios para abrir la aplicación o ejecutar los notebooks con la configuración habitual. Evita mezclar sin control instalaciones `pip` y `conda` en distintos entornos: comprueba que el Python de la terminal es el del entorno activado.

## Iniciar

```bash
piezo-viewer
```

También puede iniciarse con:

```bash
python -m piezo_app
```

Ambas opciones requieren que el paquete esté instalado en el entorno activo. `main.py` pertenece a un paquete y utiliza importaciones relativas: usa `python -m piezo_app` en vez de ejecutarlo como archivo suelto.

## Ejecutar notebooks

Con el entorno activado, instala el extra de análisis y, desde la raíz del proyecto, inicia:

```bash
python -m jupyter notebook
```

En el navegador, abre `notebooks/` y el notebook elegido. Selecciona un kernel del entorno que tiene las dependencias y ejecuta las celdas en orden. Las rutas por defecto buscan `dataset/` desde la raíz del proyecto: inicia Jupyter desde la raíz o desde `notebooks/`. Consulta el [catálogo de notebooks](notebooks.md) y edita la ruta de entrada en la primera celda cuando quieras usar otros datos.

## Verificar dependencias

```bash
python -c "import numpy, pandas, scipy, PySide6, pyqtgraph; print('Dependencias disponibles')"
```

Para los notebooks:

```bash
python -c "import sklearn, matplotlib, jupyter; print('Dependencias de análisis disponibles')"
```

Si aparece `ModuleNotFoundError`, comprueba `conda info --envs`, vuelve a activar el entorno y ejecuta `python -m pip install -e ".[analysis]"` desde la raíz. En Jupyter verifica que el kernel usa ese mismo entorno; el `python` de la terminal y el kernel pueden ser distintos.

## Notas de Linux

La aplicación y sus dependencias son multiplataforma. Use un entorno Conda distinto en Linux e instale/cree allí el paquete correspondiente. Las bibliotecas del escritorio Qt y el soporte de gráficos dependen de la distribución; consulte [Distribución](packaging.md) para entregar una compilación a otros usuarios.
