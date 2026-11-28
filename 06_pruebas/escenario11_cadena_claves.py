"""Escenarios de compromiso 11 y 13: cadena de claves desde las de fábrica.

Un atacante tiene las claves de fábrica del contador (EK, AK y KEK), porque capturó el traspaso desde
el fabricante o porque el fabricante conservó una copia. La propuesta rota todas las claves justo
después del reparto. El ensayo comprueba, con el contador real:
  1. que, si el atacante también captura esa primera rotación, descifra el key_transfer con la EK
     antigua, desenvuelve las claves nuevas con la KEK antigua y obtiene la KEK nueva (la cadena sigue);
  2. que con esas claves descifra el tráfico posterior a la rotación;
  3. que sin la captura de la rotación, con las claves de fábrica solas, no descifra ese tráfico.
Las claves vigentes del contador hacen de claves de fábrica: es una rotación normal, sin borrar la NVS.

Uso (desde la raíz del repositorio, con los custodios en marcha):
    .venv\\Scripts\\python 06_pruebas\\escenario11_cadena_claves.py
"""

import sys
from datetime import date
from pathlib import Path

from Crypto.Cipher import AES

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from analizar_captura import leer_tramas  # noqa: E402
from contador import Contador, claves, envoltura  # noqa: E402
from contador.captura import capturar  # noqa: E402
from contador.conexion import PUERTO_DLMS  # noqa: E402
from contador.placa import PLACAS  # noqa: E402
from custodia import reparto  # noqa: E402
from custodia.renovacion import ServicioRenovacion, id_custodia  # noqa: E402
from medir_e3 import ETIQUETA_GCM, longitud_axdr, st_contador  # noqa: E402

CONTADOR = "contador1"
IP = PLACAS[CONTADOR]["ip"]
TIPOS = {0: "ek", 2: "ak", 3: "kek"}          # GlobalKeyType de IEC 62056-6-2


def descifrar(apdu, st, ek, ak):
    """Texto en claro de una APDU glo-* (None si no se verifica con esas claves)."""
    largo, n = longitud_axdr(apdu, 1)
    inicio = 1 + n
    sc, ic = apdu[inicio], apdu[inicio + 1:inicio + 5]
    cuerpo = apdu[inicio + 5:inicio + largo - ETIQUETA_GCM]
    etiqueta = apdu[inicio + largo - ETIQUETA_GCM:inicio + largo]
    c = AES.new(ek, AES.MODE_GCM, nonce=st + ic, mac_len=ETIQUETA_GCM)
    c.update(bytes([sc]) + ak)
    try:
        return c.decrypt_and_verify(cuerpo, etiqueta)
    except ValueError:
        return None


def apdus_protegidas(captura):
    for t in leer_tramas(captura, IP, PUERTO_DLMS):
        apdu = bytes.fromhex(t["carga"])[8:]
        if apdu and 0xC8 <= apdu[0] <= 0xCF:
            st = st_contador(CONTADOR) if t["sentido"] == "contador->PC" else claves.SYSTEM_TITLE_CLIENTE4_BYTES
            yield apdu, st, t["sentido"]


def claves_envueltas(texto):
    """Extrae {tipo: clave envuelta} del parámetro de key_transfer (array de {enum, octet-string})."""
    encontradas, i = {}, 0
    while (i := texto.find(b"\x02\x02\x16", i)) >= 0:
        tipo, etiqueta, largo = texto[i + 3], texto[i + 4], texto[i + 5]
        if etiqueta == 0x09 and tipo in TIPOS:
            encontradas[TIPOS[tipo]] = texto[i + 6:i + 6 + largo]
        i += 3
    return encontradas


def capturar_lectura(nombre):
    with capturar(nombre, 12, ip=IP) as salida:
        with Contador(4, IP) as c:              # el head-end legítimo lee la potencia
            c.leer("potencia")
    return salida


def cuantas(captura, ek, ak):
    lista = list(apdus_protegidas(captura))
    return sum(descifrar(a, st, ek, ak) is not None for a, st, _ in lista), len(lista)


def main():
    claves.SYSTEM_TITLE_CLIENTE4_BYTES = bytes.fromhex(claves.SYSTEM_TITLE_CLIENTE4)
    hoy = date.today().isoformat()
    servicio = ServicioRenovacion()
    with Contador(16, IP) as c:
        ldn = bytes(c.leer("ldn")).decode()
    ident = id_custodia(ldn, 0)

    # Lo que tiene el atacante: las claves globales y la KEK «de fábrica» (las vigentes ahora).
    fabrica = claves.cargar(claves.archivo_de(0, CONTADOR))
    kek_fabrica = claves.kek_laboratorio(claves.kek_laboratorio_de(CONTADOR, 0))
    version_antes = servicio.registro()[ident]["version"]
    print(f"Claves de fábrica del atacante: EK {claves.huella(fabrica['ek'])}, AK {claves.huella(fabrica['ak'])}, "
          f"KEK {claves.huella(kek_fabrica)} (versión {version_antes} en los custodios)")

    with capturar(f"{hoy}_escenario11_rotacion", 15, ip=IP) as rotacion:
        servicio.renovar(ident, rotar_kek=True, ip=IP)
    entrada = servicio.registro()[ident]
    print(f"1. Primera rotación con los custodios (EK, AK y KEK): versión {version_antes} -> {entrada['version']}")

    obtenidas = {}
    for apdu, st, sentido in apdus_protegidas(rotacion):
        texto = descifrar(apdu, st, fabrica["ek"], fabrica["ak"])
        if texto and sentido != "contador->PC" and texto[:1] == b"\xc3":      # action-request
            envueltas = claves_envueltas(texto)
            if envueltas:
                print(f"2. key_transfer capturado y descifrado con la EK de fábrica: claves envueltas "
                      f"{', '.join(f'{t} ({len(v)} B)' for t, v in envueltas.items())}")
                obtenidas = {t: envoltura.desenvolver(kek_fabrica, v) for t, v in envueltas.items()}
    if not obtenidas:
        sys.exit("no se encontró el key_transfer en la captura")
    ok = reparto.valor_comprobacion(obtenidas["kek"], ident, entrada["version"]) == bytes.fromhex(entrada["vc"])
    print(f"3. Desenvueltas con la KEK de fábrica: KEK nueva {claves.huella(obtenidas['kek'])}; "
          f"coincide con la de los custodios (valor de comprobación): {'SÍ' if ok else 'no'}")
    legitimas = claves.cargar(claves.archivo_de(0, CONTADOR))
    print(f"   EK y AK nuevas iguales a las del head-end: "
          f"{'SÍ' if (obtenidas['ek'], obtenidas['ak']) == (legitimas['ek'], legitimas['ak']) else 'no'}")

    despues = capturar_lectura(f"{hoy}_escenario11_despues")
    print("4. Tráfico posterior a la rotación descifrado con las claves obtenidas de la captura: "
          "{} de {}".format(*cuantas(despues, obtenidas["ek"], obtenidas["ak"])))
    print("5. El mismo tráfico con las claves de fábrica solas (sin la captura de la rotación): "
          "{} de {}".format(*cuantas(despues, fabrica["ek"], fabrica["ak"])))
    print("   Comprobación: el head-end legítimo lo descifra: {} de {}".format(
        *cuantas(despues, legitimas["ek"], legitimas["ak"])))
    for k in obtenidas.values():
        reparto.borrar(bytearray(k))


if __name__ == "__main__":
    main()
