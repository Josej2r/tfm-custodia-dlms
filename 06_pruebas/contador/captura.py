"""Capturas de tráfico del contador con dumpcap (Wireshark), reproducibles desde la librería.

dumpcap captura en la interfaz por la que sale el ordenador (hoy, Ethernet) solo el
tráfico con el contador, durante un tiempo fijo; el escenario se ejecuta dentro de ese
tiempo. Con autoparada por duración, dumpcap cierra el archivo pcapng limpiamente.
"""

import contextlib
import subprocess
import time
from pathlib import Path

from .conexion import IP_CONTADOR

DUMPCAP = Path(r"C:\Program Files\Wireshark\dumpcap.exe")
INTERFAZ = "Ethernet"
CARPETA = Path(__file__).resolve().parent.parent / "capturas"


@contextlib.contextmanager
def capturar(nombre, segundos=10, interfaz=INTERFAZ, ip=IP_CONTADOR):
    """Captura en CARPETA/<nombre>.pcapng mientras se ejecuta el bloque `with`."""
    salida = CARPETA / f"{nombre}.pcapng"
    proceso = subprocess.Popen(
        [str(DUMPCAP), "-i", interfaz, "-f", f"host {ip}", "-a", f"duration:{segundos}", "-q", "-w", str(salida)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(1.5)                       # dumpcap tarda en abrir la interfaz
    if proceso.poll() is not None:
        raise RuntimeError(f"dumpcap no arrancó: {proceso.stderr.read().decode(errors='replace')}")
    inicio = time.monotonic()
    try:
        yield salida
    finally:
        if time.monotonic() - inicio > segundos - 1:
            print(f"Aviso: el escenario se acercó a los {segundos} s de captura; puede faltar tráfico.")
        proceso.wait(timeout=segundos + 10)
    if not salida.exists() or salida.stat().st_size == 0:
        raise RuntimeError("dumpcap no generó la captura")
