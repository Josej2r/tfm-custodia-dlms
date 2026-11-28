"""Experimento E3: tamaño de las APDU con la Suite 0 y con la Suite 2.

Captura con dumpcap dos escenarios con el cliente 4 y la suite del firmware:
  - lectura: lista de objetos, reloj, potencia, energía, curva de carga completa y registro
    de eventos;
  - key-transfer: renovación de EK y AK. En la Suite 0 la hace el servicio de renovación con la
    KEK reconstruida por los custodios (arranca los custodios locales); en la Suite 2, el cliente
    con la KEK del archivo local.
De cada APDU anota el tamaño y, si está protegida (glo-*), el de la APDU en claro, que se obtiene
de su estructura: etiqueta, longitud, byte de control de seguridad (1 B), contador de
invocaciones (4 B), texto cifrado y etiqueta GCM (12 B). Lo comprueba descifrándola con las claves
vigentes o con las del histórico de la suite. Añade las filas a 07_resultados/<fecha>_e3_apdu.csv.

Es un valor por compilación y contenido: no necesita repeticiones (apartado 3.2.3).

Uso (desde la raíz del repositorio; firmware y --suite deben coincidir):
    .venv\\Scripts\\python 06_pruebas\\medir_e3.py --suite 0
    .venv\\Scripts\\python 06_pruebas\\medir_e3.py --suite 0 --analizar <captura>.pcapng --escenario lectura
"""

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from Crypto.Cipher import AES

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from analizar_captura import leer_tramas  # noqa: E402
from contador import Contador, claves  # noqa: E402
from contador.conexion import PUERTO_DLMS  # noqa: E402
from contador.placa import PLACAS  # noqa: E402

RESULTADOS = RAIZ / "07_resultados"
CABECERA_SEGURIDAD = 5                              # byte de control de seguridad + contador de invocaciones
ETIQUETA_GCM = 12
CAMPOS = ["suite", "escenario", "trama", "sentido", "tipo", "apdu_B", "claro_B", "sobrecoste_B", "verificada"]


def st_contador(contador):
    """System title del contador: «TFM» + los 5 últimos bytes de la MAC Wi-Fi (como el firmware)."""
    return b"TFM" + bytes.fromhex(PLACAS[contador]["mac"].replace(":", ""))[1:]


def juegos_de_claves(suite, contador="contador1"):
    """(EK, AK) vigentes y del histórico de la suite, del más reciente al más antiguo."""
    datos = json.loads(claves.archivo_de(suite, contador).read_text(encoding="utf-8"))
    return [(bytes.fromhex(j["ek"]), bytes.fromhex(j["ak"])) for j in [datos["vigentes"]] + datos["historico"][::-1]
            if j and "ek" in j and "ak" in j]


def longitud_axdr(datos, pos):
    """Longitud A-XDR en datos[pos:]: devuelve (valor, bytes que ocupa)."""
    primero = datos[pos]
    if primero < 0x80:
        return primero, 1
    n = primero & 0x7F
    return int.from_bytes(datos[pos + 1:pos + 1 + n], "big"), 1 + n


def analizar_apdu(apdu, st, juegos):
    """Para una APDU glo-*: (tamaño en claro, verificada). Para el resto: (None, None)."""
    if not 0xC8 <= apdu[0] <= 0xCF:
        return None, None
    largo, n = longitud_axdr(apdu, 1)
    inicio = 1 + n
    sc, ic = apdu[inicio], apdu[inicio + 1:inicio + 5]
    cuerpo = apdu[inicio + 5:inicio + largo - ETIQUETA_GCM]
    etiqueta = apdu[inicio + largo - ETIQUETA_GCM:inicio + largo]
    claro = largo - CABECERA_SEGURIDAD - ETIQUETA_GCM
    for ek, ak in juegos:
        c = AES.new(ek, AES.MODE_GCM, nonce=st + ic, mac_len=ETIQUETA_GCM)
        c.update(bytes([sc]) + ak)
        try:
            texto = c.decrypt_and_verify(cuerpo, etiqueta)
            return claro, len(texto) == claro
        except ValueError:
            continue
    return claro, False


def analizar(captura, suite, escenario, contador="contador1"):
    juegos = juegos_de_claves(suite, contador)
    st_cliente = claves.cargar(claves.archivo_de(suite, contador))["system_title"]
    st_servidor = st_contador(contador)
    filas = []
    for t in leer_tramas(captura, PLACAS[contador]["ip"], PUERTO_DLMS):
        apdu = bytes.fromhex(t["carga"])[8:] if "carga" in t else None
        if apdu is None or not apdu:
            continue
        st = st_servidor if t["sentido"] == "contador->PC" else st_cliente
        claro, ok = analizar_apdu(apdu, st, juegos)
        filas.append({"suite": suite, "escenario": escenario, "trama": t["trama"], "sentido": t["sentido"],
                      "tipo": t["tipo"], "apdu_B": len(apdu), "claro_B": claro if claro is not None else "",
                      "sobrecoste_B": len(apdu) - claro if claro is not None else "",
                      "verificada": "" if ok is None else ok})
    return filas


def escenario_lectura(suite, ip):
    with Contador(4, ip, suite=suite) as c:
        c.objetos_visibles()
        for nombre in ("reloj", "potencia", "energia"):
            c.leer(nombre)
        c.leer_perfil("curva")
        c.leer_perfil("eventos")


def escenario_key_transfer(suite, ip):
    """Renovación de EK y AK: con los custodios si la KEK de esa suite está repartida (las dos suites)."""
    from medir_e2_dinamico import sesion_renovacion
    with Contador(16, ip) as c:
        ldn = bytes(c.leer("ldn")).decode()
    sesion_renovacion(suite, ldn, ip, motivo="E3")


ESCENARIOS = {"lectura": escenario_lectura, "key-transfer": escenario_key_transfer}


def guardar(filas, fecha, sufijo=""):
    ruta = RESULTADOS / f"{fecha}_e3_apdu{sufijo}.csv"
    nuevo = not ruta.exists()
    with open(ruta, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if nuevo:
            w.writeheader()
        w.writerows(filas)
    return ruta


def resumen(filas):
    por_tipo = {}
    for f in filas:
        por_tipo.setdefault((f["escenario"], f["tipo"]), []).append(f)
    for (esc, tipo), fs in sorted(por_tipo.items()):
        tam = [f["apdu_B"] for f in fs]
        sob = [f["sobrecoste_B"] for f in fs if f["sobrecoste_B"] != ""]
        ver = [f["verificada"] for f in fs if f["verificada"] != ""]
        extra = f" | sobrecoste {min(sob)}–{max(sob)} B | verificadas {sum(ver)}/{len(ver)}" if sob else ""
        print(f"  {esc:13s} {tipo:22s} n={len(fs):3d} | media {sum(tam) / len(tam):7.1f} B{extra}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--suite", type=int, choices=(0, 2), required=True)
    ap.add_argument("--fecha", default=date.today().isoformat())
    ap.add_argument("--analizar", type=Path, help="solo analiza esta captura (no captura)")
    ap.add_argument("--escenario", choices=list(ESCENARIOS), help="escenario de la captura de --analizar")
    ap.add_argument("--contador", choices=[n for n, d in PLACAS.items() if d["ip"]], default="contador1")
    a = ap.parse_args()
    ip = PLACAS[a.contador]["ip"]
    sufijo = "" if a.contador == "contador1" else f"_{a.contador}"

    if a.analizar:
        filas = analizar(a.analizar, a.suite, a.escenario or a.analizar.stem, a.contador)
        resumen(filas)
        return
    print(f"Contador: {a.contador} · IP {ip}")
    from contador.captura import capturar
    custodios = None
    if claves.modo_custodia(claves.archivo_de(a.suite, a.contador)):   # KEK repartida: hacen falta los custodios
        custodios = subprocess.Popen([sys.executable, str(RAIZ / "05_custodia" / "tfm_custodia.py"), "custodios"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(15)
    filas = []
    try:
        for nombre, operacion in ESCENARIOS.items():
            with capturar(f"{a.fecha}_e3_suite{a.suite}_{nombre}{sufijo}", 30, ip=ip) as salida:
                operacion(a.suite, ip)
            filas += analizar(salida, a.suite, nombre, a.contador)
    finally:
        if custodios:
            custodios.terminate()
    ruta = guardar(filas, a.fecha, sufijo)
    resumen(filas)
    print(f"Añadido a {ruta}")


if __name__ == "__main__":
    main()
