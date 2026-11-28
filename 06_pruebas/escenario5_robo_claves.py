"""Escenario de compromiso 5: robo de las claves globales (EK y AK) del sistema central.

El atacante obtiene del head-end las claves globales vigentes, pero no la KEK (repartida entre los
custodios). El ensayo comprueba, con el contador real:
  1. que puede descifrar el tráfico capturado mientras esas claves están vigentes;
  2. que puede suplantar al head-end y abrir una sesión cifrada con el contador;
  3. que no puede cambiar las claves del contador (key_transfer) porque no tiene la KEK;
y que, tras renovar EK y AK con los custodios, ni descifra el tráfico nuevo ni suplanta al head-end.

Uso (desde la raíz del repositorio, con los custodios en marcha):
    .venv\\Scripts\\python 06_pruebas\\escenario5_robo_claves.py
"""

import os
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from analizar_captura import leer_tramas  # noqa: E402
from contador import Contador, claves  # noqa: E402
from contador.captura import capturar  # noqa: E402
from contador.conexion import PUERTO_DLMS  # noqa: E402
from contador.placa import PLACAS  # noqa: E402
from custodia.renovacion import ServicioRenovacion, id_custodia  # noqa: E402
from medir_e3 import analizar_apdu, st_contador  # noqa: E402

CONTADOR = "contador1"
IP = PLACAS[CONTADOR]["ip"]


def capturar_lectura(nombre):
    with capturar(nombre, 12, ip=IP) as salida:
        with Contador(4, IP) as c:              # el head-end legítimo lee la potencia
            c.leer("potencia")
    return salida


def descifrables(captura, ek, ak):
    """(APDU protegidas, cuántas se descifran) con las claves dadas."""
    total = ok = 0
    for t in leer_tramas(captura, IP, PUERTO_DLMS):
        apdu = bytes.fromhex(t["carga"])[8:]
        if not apdu or not 0xC8 <= apdu[0] <= 0xCF:
            continue
        st = st_contador(CONTADOR) if t["sentido"] == "contador->PC" else claves.SYSTEM_TITLE_CLIENTE4_BYTES
        _, verificada = analizar_apdu(apdu, st, [(ek, ak)])
        total += 1
        ok += bool(verificada)
    return total, ok


def suplantar(robadas):
    try:
        with Contador(4, IP, claves=dict(robadas)) as c:
            return f"sesión abierta; potencia leída: {c.leer('potencia')} W"
    except Exception as ex:  # noqa: BLE001
        return f"rechazado ({repr(ex)[:70]})"


def key_transfer_sin_kek(robadas):
    """El atacante envuelve claves nuevas con una KEK inventada: el contador debe rechazarlas."""
    try:
        with Contador(4, IP, claves=dict(robadas)) as c:
            c.key_transfer(claves.nuevas_aleatorias(("ek", "ak")), kek=os.urandom(16))
        return "ACEPTADO (fallo de seguridad)"
    except Exception as ex:  # noqa: BLE001
        return f"rechazado ({repr(ex)[:70]})"


def main():
    claves.SYSTEM_TITLE_CLIENTE4_BYTES = bytes.fromhex(claves.SYSTEM_TITLE_CLIENTE4)
    hoy = date.today().isoformat()
    robadas = claves.cargar(claves.archivo_de(0, CONTADOR))          # lo que hay en el head-end
    print(f"Claves robadas del head-end: EK {claves.huella(robadas['ek'])}, AK {claves.huella(robadas['ak'])}, "
          f"KEK {'no está' if robadas['kek'] is None else 'SÍ ESTÁ'}")

    antes = capturar_lectura(f"{hoy}_escenario5_antes")
    print("1. Tráfico capturado ANTES de renovar, descifrado con las claves robadas: "
          "{1} de {0} APDU protegidas".format(*descifrables(antes, robadas["ek"], robadas["ak"])))
    print("2. Suplantación del head-end con las claves robadas:", suplantar(robadas))
    print("3. key_transfer sin la KEK:", key_transfer_sin_kek(robadas))

    with Contador(16, IP) as c:
        ldn = bytes(c.leer("ldn")).decode()
    ServicioRenovacion().renovar(id_custodia(ldn, 0), ip=IP)
    nuevas = claves.cargar(claves.archivo_de(0, CONTADOR))
    print(f"4. Claves globales renovadas con los custodios: EK {claves.huella(nuevas['ek'])}, "
          f"AK {claves.huella(nuevas['ak'])}")

    despues = capturar_lectura(f"{hoy}_escenario5_despues")
    print("5. Tráfico capturado DESPUÉS de renovar, descifrado con las claves robadas: "
          "{1} de {0} APDU protegidas".format(*descifrables(despues, robadas["ek"], robadas["ak"])))
    print("   Suplantación con las claves robadas:", suplantar(robadas))
    print("   Comprobación: el head-end legítimo descifra el tráfico nuevo con las claves nuevas: "
          "{1} de {0}".format(*descifrables(despues, nuevas["ek"], nuevas["ak"])))


if __name__ == "__main__":
    main()
