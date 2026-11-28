"""Configuración de pytest: las pruebas usan la librería 06_pruebas/contador y la placa real.

Por defecto se prueban con el contador 1 (placa A). Con --placa contador2 se pasan en la placa B:
la opción fija la variable de entorno TFM_PLACA antes de que se carguen las pruebas, y de ella salen
la IP del contador, sus archivos de claves y el puerto del reinicio (contador/placa.py).

    .venv\\Scripts\\python -m pytest 06_pruebas\\tests --placa contador2
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pytest_addoption(parser):
    parser.addoption("--placa", choices=("contador1", "contador2"), default=None,
                     help="contador con el que se pasan las pruebas (por defecto, el 1 o el de TFM_PLACA)")


def pytest_configure(config):
    placa = config.getoption("--placa")
    if placa:
        os.environ["TFM_PLACA"] = placa
    config.addinivalue_line("markers", "reinicio: reinicia la placa por el puerto serie; tarda unos 10 s")


def pytest_report_header(config):
    return f"placa de las pruebas: {os.environ.get('TFM_PLACA', 'contador1')}"
