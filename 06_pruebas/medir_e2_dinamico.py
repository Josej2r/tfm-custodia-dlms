"""Experimento E2, parte dinámica: heap y pila del contador durante sesiones reales.

Requiere el firmware compilado con CONFIG_TFM_E2 (main/prueba_e2.c) y la suite indicada. Reinicia
la placa, recoge por el puerto serie las líneas «E2,...» y, mientras tanto, abre sesiones:
  - pública (cliente 16): lee el nombre del dispositivo lógico;
  - lectura (cliente 4, cifrada): lista de objetos, reloj, potencia, energía, curva de carga
    completa y registro de eventos;
  - renovación (cliente 4, cifrada): key_transfer de EK y AK. En la Suite 0 la hace el servicio
    de renovación con la KEK reconstruida por los custodios (arranca los custodios locales);
    en la Suite 2, el cliente con la KEK del archivo local (su KEK de 32 B no está en custodia).
Añade las filas a 07_resultados/<fecha>_e2_dinamico.csv (una ejecución por suite).

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python 06_pruebas\\medir_e2_dinamico.py --suite 0
"""

import argparse
import csv
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

import serial

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from contador import Contador  # noqa: E402
from contador import claves  # noqa: E402
from contador.conexion import IP_CONTADOR  # noqa: E402
from contador.placa import PLACAS, PUERTO_SERIE, puerto_de  # noqa: E402

RESULTADOS = RAIZ / "07_resultados"
CAMPOS = ["int_libre", "int_min", "psram_libre", "psram_min", "pila_dlms_libre", "pila_curva_libre",
          "int_inicio_sesion", "psram_inicio_sesion"]


class LectorSerie(threading.Thread):
    """Reinicia la placa y guarda las líneas «E2,...» que va enviando."""

    def __init__(self, puerto):
        super().__init__(daemon=True)
        self.puerto, self.lineas, self.parar = puerto, [], False

    def run(self):
        with serial.Serial(self.puerto, 115200, timeout=0.2) as s:
            # Reinicio por RTS reescribiendo DTR después (truco de esptool, ver contador/placa.py).
            s.dtr = False
            s.rts = True
            s.dtr = s.dtr
            time.sleep(0.1)
            s.rts = False
            s.dtr = s.dtr
            pendiente = b""
            while not self.parar:
                pendiente += s.read(4096)
                *lineas, pendiente = pendiente.split(b"\n")
                for linea in lineas:
                    texto = linea.decode("utf-8", "replace").strip()
                    if texto.startswith("E2,"):
                        self.lineas.append(texto.split(","))

    def sesiones(self):
        return [l for l in self.lineas if l[1] == "sesion"]

    def tras(self, operacion, tipo, quietud_s=1.5, espera_s=30):
        """Ejecuta la operación y devuelve, etiquetadas con su tipo, las sesiones que ha abierto.

        El servicio de renovación abre sesiones auxiliares (p. ej., para leer el contador de
        invocaciones), así que una operación puede generar varias líneas «sesion».
        """
        antes = len(self.sesiones())
        resultado = operacion()
        fin, ultima, n = time.time() + espera_s, time.time(), antes
        while time.time() < fin and (n == antes or time.time() - ultima < quietud_s):
            time.sleep(0.1)
            if len(self.sesiones()) != n:
                n, ultima = len(self.sesiones()), time.time()
        nuevas = self.sesiones()[antes:]
        return resultado, [(f"{tipo} {k + 1}/{len(nuevas)}" if len(nuevas) > 1 else tipo, l) for k, l in enumerate(nuevas)]

    def esperar(self, cuantas, espera_s=20):
        fin = time.time() + espera_s
        while len(self.lineas) < cuantas and time.time() < fin:
            time.sleep(0.1)
        if len(self.lineas) < cuantas:
            raise TimeoutError(f"esperaba {cuantas} líneas E2 y hay {len(self.lineas)}: ¿firmware con CONFIG_TFM_E2?")


def sesion_publica(ip=IP_CONTADOR):
    for _ in range(60):          # la red tarda unos segundos en estar disponible tras el reinicio
        try:
            with Contador(16, ip) as c:
                return bytes(c.leer("ldn")).decode()
        except (OSError, TimeoutError):
            time.sleep(1)
    raise TimeoutError("el contador no responde en la red")


def sesion_lectura(suite, ip=IP_CONTADOR):
    with Contador(4, ip, suite=suite) as c:
        c.objetos_visibles()
        for nombre in ("reloj", "potencia", "energia"):
            c.leer(nombre)
        c.leer_perfil("curva")
        c.leer_perfil("eventos")


def sesion_renovacion(suite, ldn, ip=IP_CONTADOR, motivo="E2"):
    """key_transfer de EK y AK: con los custodios si la KEK de esa suite está repartida; si no, con la local."""
    from contador.placa import contador_de_ip
    if claves.modo_custodia(claves.archivo_de(suite, contador_de_ip(ip))):
        from custodia.renovacion import ServicioRenovacion, id_custodia
        ServicioRenovacion().renovar(id_custodia(ldn, suite), ip=ip, suite=suite)
    else:
        with Contador(4, ip, suite=suite) as c:
            c.key_transfer(claves.nuevas_aleatorias(("ek", "ak"), suite=suite), motivo=motivo)


def opciones_contador(ap):
    """Añade --contador y --puerto; el COM se busca por el número de serie de la placa si no se indica."""
    ap.add_argument("--contador", choices=[n for n, d in PLACAS.items() if d["ip"]], default="contador1",
                    help="placa del banco de pruebas (por defecto, contador1)")
    ap.add_argument("--puerto", default=None, help="COM de la placa (por defecto, el de su número de serie)")


def resolver_contador(a):
    """(ip, puerto, sufijo de los archivos de resultados) del contador elegido."""
    puerto = a.puerto or puerto_de(a.contador)
    sufijo = "" if a.contador == "contador1" else f"_{a.contador}"
    print(f"Contador: {a.contador} · IP {PLACAS[a.contador]['ip']} · {puerto}")
    return PLACAS[a.contador]["ip"], puerto, sufijo


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--suite", type=int, choices=(0, 2), required=True)
    ap.add_argument("--ciclos", type=int, default=3, help="pares de sesiones lectura + renovación")
    opciones_contador(ap)
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()
    ip, a.puerto, sufijo = resolver_contador(a)

    custodios = None
    if claves.modo_custodia(claves.archivo_de(a.suite, a.contador)):   # KEK repartida: hacen falta los custodios
        custodios = subprocess.Popen([sys.executable, str(RAIZ / "05_custodia" / "tfm_custodia.py"), "custodios"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lector = LectorSerie(a.puerto)
    lector.start()
    etiquetadas = []
    try:
        lector.esperar(2)
        ldn, nuevas = lector.tras(lambda: sesion_publica(ip), "publica")
        etiquetadas += nuevas
        for _ in range(a.ciclos):
            etiquetadas += lector.tras(lambda: sesion_lectura(a.suite, ip), "lectura")[1]
            etiquetadas += lector.tras(lambda: sesion_renovacion(a.suite, ldn, ip), "renovacion")[1]
    finally:
        lector.parar = True
        if custodios:
            custodios.terminate()

    fijas = [l for l in lector.lineas if l[1] != "sesion"]
    ruta = RESULTADOS / f"{a.fecha}_e2_dinamico{sufijo}.csv"
    nuevo = not ruta.exists()
    with open(ruta, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["suite", "momento", "sesion"] + CAMPOS)
        for l in fijas:
            w.writerow([a.suite, l[1], ""] + l[2:8] + ["", ""])
        for tipo, l in etiquetadas:
            w.writerow([a.suite, "sesion", tipo] + l[2:10])
    for l in fijas:
        print(",".join(l))
    for tipo, l in etiquetadas:
        print(f"{tipo:16s}", ",".join(l[2:]))
    print(f"Añadido a {ruta}")


if __name__ == "__main__":
    main()
