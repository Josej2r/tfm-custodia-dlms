r"""Descifra las APDU glo- (Suite 0) de una captura con las claves del archivo local.

Prueba las claves vigentes y las del histórico (06_pruebas/claves/claves_local.json), así que
sirve también para capturas antiguas. Interpreta GET y ACTION normales; el resto lo muestra en
hexadecimal. Demuestra que el tráfico es AES-GCM estándar de la Suite 0: IV = system title + IC,
dato autenticado = byte de control de seguridad + AK, etiqueta de 12 B.

Uso:
    .venv\Scripts\python 06_pruebas\descifrar_captura.py 06_pruebas\capturas\<captura>.pcapng
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from Crypto.Cipher import AES

from contador import claves

TSHARK = r"C:\Program Files\Wireshark\tshark.exe"
ST_CONTADOR = bytes.fromhex("54464D72A1D63BD8")
ST_CLIENTE = bytes.fromhex("54464D0000000004")
datos = json.loads(claves.ARCHIVO.read_text(encoding="utf-8"))
JUEGOS = [(bytes.fromhex(j["ek"]), bytes.fromhex(j["ak"])) for j in [datos["vigentes"]] + datos["historico"][::-1]]


def descifrar(st, ic, sc, cuerpo, etiqueta):
    for ek, ak in JUEGOS:
        c = AES.new(ek, AES.MODE_GCM, nonce=st + ic, mac_len=12)
        c.update(bytes([sc]) + ak)
        try:
            return c.decrypt_and_verify(cuerpo, etiqueta)
        except ValueError:
            continue
    return None


salida = subprocess.run([TSHARK, "-r", sys.argv[1], "-Y", "tcp.len > 0", "-T", "fields", "-e", "frame.number",
                         "-e", "ip.src", "-e", "tcp.payload"], capture_output=True, text=True, check=True).stdout
peticion = None
for linea in salida.splitlines():
    num, src, carga = linea.split("\t")
    d = bytes.fromhex(carga)[8:]
    if not d or d[0] not in (0xC8, 0xCC, 0xCB, 0xCF):
        continue
    pos = 2 if d[1] < 0x80 else 2 + (d[1] & 0x7F)
    sc, ic = d[pos], d[pos + 1:pos + 5]
    cuerpo, etiqueta = d[pos + 5:-12], d[-12:]
    st = ST_CONTADOR if src == "192.0.2.10" else ST_CLIENTE
    claro = descifrar(st, ic, sc, cuerpo, etiqueta)
    if claro is None:
        print(f"{num:>3}: no se pudo descifrar con ninguna clave del archivo local")
        continue
    if src != "192.0.2.10":
        # get-request-normal: C0 01 invoke  clase(2) LN(6) atributo(1) acceso(1)
        if claro[:2] == b"\xc0\x01":
            ln = ".".join(str(b) for b in claro[5:11])
            peticion = f"clase {int.from_bytes(claro[3:5], 'big'):3} {ln:18} atr. {claro[11]}"
        else:
            peticion = claro[:6].hex(" ")
    else:
        # get-response-normal: C4 01 invoke  00 datos | 01 resultado
        if claro[:2] == b"\xc4\x01":
            res = "OK  " + claro[4:20].hex(" ") if claro[3] == 0 else f"ERROR resultado {claro[4]}"
        else:
            res = claro[:12].hex(" ")
        print(f"{num:>3}: {peticion} -> {res}")
