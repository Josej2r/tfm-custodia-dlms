"""Placas del banco de pruebas y acceso a ellas por el puerto serie (conector «UART», conversor CH343).

Windows asocia cada COM al número de serie del CH343, no al conector físico del ordenador, así
que cada placa conserva su COM. Aun así, los scripts pueden buscar el COM por el número de serie
con puerto_de(), para no hablar nunca con la placa equivocada si Windows reasigna los COM.
"""

import os
import time

import serial

PUERTO_SERIE = "COM3"            # contador 1, el de por defecto

# Placas del banco de pruebas (ESP32-S3-DevKitC-1 v1.1, módulo N16R8, todas del mismo lote).
# REPOSITORIO PÚBLICO: los datos de las placas del autor se han sustituido por marcadores. Rellenar con los de
# las placas propias antes de usar las herramientas:
#   serie: número de serie USB del conversor CH343 (python -m serial.tools.list_ports -v);
#   ip:    IP del contador en la red local (mejor reservada en el router por DHCP);
#   mac:   MAC de la placa (esptool.py read_mac), solo informativa.
# Las IP 192.0.2.x son de documentación (RFC 5737) y las MAC 02:00:..., locales: no son de ninguna red real.
# La IP la da el router por DHCP, con reserva por MAC.
PLACAS = {
    "contador1": {"serie": "SERIE_USB_PLACA_A", "ip": "192.0.2.10", "mac": "02:00:00:00:00:0a"},
    "contador2": {"serie": "SERIE_USB_PLACA_B", "ip": "192.0.2.11", "mac": "02:00:00:00:00:0b"},
    "medidor": {"serie": "SERIE_USB_PLACA_C", "ip": None, "mac": "02:00:00:00:00:0c"},
}

# Contador por defecto de la librería: el 1, salvo que la variable de entorno TFM_PLACA indique otro.
# La fija la opción --placa de pytest (06_pruebas/tests/conftest.py) para pasar las pruebas en otra placa.
PLACA_ACTIVA = os.environ.get("TFM_PLACA", "contador1")
if PLACA_ACTIVA not in PLACAS or PLACAS[PLACA_ACTIVA]["ip"] is None:
    raise ValueError(f"TFM_PLACA={PLACA_ACTIVA!r} no es un contador del banco ({', '.join(PLACAS)})")


def puerto_de(nombre):
    """COM actual de la placa por su número de serie USB; lanza LookupError si no está conectada."""
    from serial.tools import list_ports
    serie = PLACAS[nombre]["serie"]
    for p in list_ports.comports():
        if p.serial_number == serie:
            return p.device
    raise LookupError(f"la placa «{nombre}» (número de serie {serie}) no está conectada")


def contador_de_ip(ip):
    """Nombre del contador que tiene esa IP; los que no están en la tabla se tratan como el contador 1."""
    for nombre, datos in PLACAS.items():
        if datos["ip"] == ip:
            return nombre
    return "contador1"


def reiniciar(puerto=None, espera_s=10.0):
    """Reinicia el ESP32-S3 con la línea EN (RTS) y espera a que vuelva a la red.

    Sin puerto, reinicia la placa activa (PLACA_ACTIVA): el contador 1 en COM3 o, si es otra, la que
    tenga su número de serie.

    Hay que reescribir DTR después de cada cambio de RTS (truco de esptool): si no,
    el driver deja DTR activo y la placa arranca en modo de descarga.
    """
    if puerto is None:
        puerto = PUERTO_SERIE if PLACA_ACTIVA == "contador1" else puerto_de(PLACA_ACTIVA)
    with serial.Serial(puerto, 115200) as s:
        s.dtr = False
        s.rts = True
        s.dtr = s.dtr
        time.sleep(0.1)
        s.rts = False
        s.dtr = s.dtr
    time.sleep(espera_s)
