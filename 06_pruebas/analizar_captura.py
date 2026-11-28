"""Analiza una captura de Wireshark del contador DLMS/COSEM (wrapper TCP).

Para cada APDU obtiene el tamaño (carga TCP menos los 8 bytes de la cabecera
wrapper, comprobado con el campo «length» de esa cabecera), el tipo de APDU
según su etiqueta y la latencia petición -> respuesta vista desde el ordenador.
No necesita el disector DLMS de Wireshark, así que también sirve con las APDU
cifradas (Suite 0 y Suite 2), que ese disector no interpreta.

Uso:
    python 06_pruebas/analizar_captura.py 06_pruebas/capturas/<captura>.pcapng
    python 06_pruebas/analizar_captura.py <captura> --csv 07_resultados/<salida>.csv

Requiere TShark (Wireshark 4.6 o posterior). Solo usa la biblioteca estándar.
"""

import argparse
import csv
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

TSHARK_WINDOWS = Path(r"C:\Program Files\Wireshark\tshark.exe")
CABECERA_WRAPPER = 8

# Etiqueta del primer byte de la APDU (IEC 62056-5-3, Green Book).
TIPOS_APDU = {
    0x60: "AARQ", 0x61: "AARE", 0x62: "RLRQ", 0x63: "RLRE",
    0xC0: "get-request", 0xC4: "get-response",
    0xC1: "set-request", 0xC5: "set-response",
    0xC3: "action-request", 0xC7: "action-response",
    0xC8: "glo-get-request", 0xCC: "glo-get-response",
    0xC9: "glo-set-request", 0xCD: "glo-set-response",
    0xCB: "glo-action-request", 0xCF: "glo-action-response",
    0xD0: "ded-get-request", 0xD4: "ded-get-response",
    0xD1: "ded-set-request", 0xD5: "ded-set-response",
    0xD3: "ded-action-request", 0xD7: "ded-action-response",
    0xD8: "exception-response",
    0xDB: "general-glo-ciphering", 0xDC: "general-ded-ciphering",
    0x0F: "data-notification",
}


def buscar_tshark():
    ruta = shutil.which("tshark")
    if ruta:
        return ruta
    if TSHARK_WINDOWS.exists():
        return str(TSHARK_WINDOWS)
    sys.exit("No se encuentra tshark: instala Wireshark o añádelo al PATH.")


def leer_tramas(captura, ip_contador, puerto):
    """Devuelve las tramas TCP con carga útil entre el ordenador y el contador."""
    filtro = f"ip.addr == {ip_contador} && tcp.port == {puerto} && tcp.len > 0"
    salida = subprocess.run(
        [buscar_tshark(), "-r", str(captura), "-Y", filtro, "-T", "fields",
         "-E", "separator=;", "-e", "frame.number", "-e", "frame.time_relative",
         "-e", "ip.src", "-e", "tcp.len", "-e", "tcp.payload", "-e", "_ws.col.Info"],
        capture_output=True, text=True, check=True).stdout

    tramas = []
    for linea in salida.splitlines():
        if not linea.strip():
            continue
        numero, tiempo, origen, longitud, carga, info = linea.split(";", 5)
        datos = bytes.fromhex(carga.replace(":", ""))
        apdu = int(longitud) - CABECERA_WRAPPER
        tramas.append({
            "trama": int(numero),
            "tiempo_s": float(tiempo),
            "sentido": "contador->PC" if origen == ip_contador else "PC->contador",
            "tcp_bytes": int(longitud),
            "wrapper_len": int.from_bytes(datos[6:8], "big"),
            "apdu_bytes": apdu,
            "tipo": TIPOS_APDU.get(datos[CABECERA_WRAPPER], f"0x{datos[CABECERA_WRAPPER]:02X}")
            if apdu > 0 else "",
            "info": info,
            "carga": carga.replace(":", ""),
            "latencia_ms": None,
        })
    return tramas


def emparejar(tramas):
    """Asigna a cada respuesta la latencia desde la última petición del ordenador."""
    peticion = None
    for t in tramas:
        if t["sentido"] == "PC->contador":
            peticion = t
        elif peticion is not None:
            t["latencia_ms"] = (t["tiempo_s"] - peticion["tiempo_s"]) * 1000
            peticion = None


def resumen(valores):
    if not valores:
        return "—"
    texto = f"media {statistics.mean(valores):.1f}, mín. {min(valores):.1f}, máx. {max(valores):.1f}"
    if len(valores) > 1:
        texto += f", desv. típ. {statistics.stdev(valores):.1f}"
    return texto + f" (n = {len(valores)})"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("captura", type=Path)
    parser.add_argument("--ip", default="192.0.2.10", help="IP del contador")
    parser.add_argument("--puerto", type=int, default=4059, help="puerto DLMS del contador")
    parser.add_argument("--csv", type=Path, help="guarda la tabla en un CSV")
    args = parser.parse_args()

    tramas = leer_tramas(args.captura, args.ip, args.puerto)
    if not tramas:
        sys.exit("La captura no contiene tráfico con el contador.")
    emparejar(tramas)

    print(f"{'Trama':>6}  {'Sentido':<13}{'Tipo APDU':<23}{'TCP':>5}{'APDU':>6}{'Lat. (ms)':>11}  Info")
    for t in tramas:
        latencia = f"{t['latencia_ms']:.1f}" if t["latencia_ms"] is not None else ""
        print(f"{t['trama']:>6}  {t['sentido']:<13}{t['tipo']:<23}{t['tcp_bytes']:>5}"
              f"{t['apdu_bytes']:>6}{latencia:>11}  {t['info'][:50]}")

    incoherentes = [t["trama"] for t in tramas if t["wrapper_len"] != t["apdu_bytes"]]
    print()
    if incoherentes:
        print(f"AVISO: el campo length del wrapper no coincide con tcp.len - 8 en las tramas "
              f"{incoherentes} (APDU fragmentada en varios segmentos TCP o varias APDU por segmento).")
    else:
        print("Comprobación: el campo length del wrapper coincide con tcp.len - 8 en todas las tramas.")

    print("\nTamaño de APDU (B) por tipo:")
    for tipo in dict.fromkeys(t["tipo"] for t in tramas):
        print(f"  {tipo:<23}{resumen([t['apdu_bytes'] for t in tramas if t['tipo'] == tipo])}")

    print("\nLatencia petición -> respuesta (ms) por tipo de respuesta:")
    for tipo in dict.fromkeys(t["tipo"] for t in tramas if t["latencia_ms"] is not None):
        print(f"  {tipo:<23}{resumen([t['latencia_ms'] for t in tramas if t['tipo'] == tipo and t['latencia_ms'] is not None])}")
    print("\nLa latencia incluye la red (Wi-Fi); el coste criptográfico se mide en el contador.")

    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=list(tramas[0].keys()), delimiter=";")
            escritor.writeheader()
            escritor.writerows(tramas)
        print(f"\nTabla guardada en {args.csv}")


if __name__ == "__main__":
    main()
