"""Experimento E4 con dos contadores: renovación de las placas A y B con la custodia distribuida.

Comprueba cómo se comporta la custodia cuando hay que renovar más de un contador. Configuraciones,
todas con las participaciones pedidas en paralelo a los 5 custodios (3 de 5):
  - uno: solo el contador 1, como referencia medida en la misma sesión;
  - dos-secuencial: el contador 1 y después el contador 2;
  - dos-simultaneo: los dos a la vez, en dos hilos, cada uno con su propio servicio de renovación
    (el servicio guarda las métricas de comunicación por instancia).
Por repetición se guarda el tiempo del lote (desde que empieza la primera renovación hasta que
termina la última) y, por contador, las métricas de ServicioRenovacion.renovar.

Cada custodio entrega como mucho 60 participaciones por minuto (MAX_OBTENER_POR_MINUTO): con dos
renovaciones por lote, los lotes se espacian --pausa segundos (2,5 por defecto).

Uso (desde la raíz del repositorio; firmware con la Suite 0 en las dos placas y custodios en Docker):
    .venv\\Scripts\\python 06_pruebas\\medir_e4_multi.py

Relación con el resto: usa el servicio de renovación de 05_custodia (renovacion.py) y la librería
06_pruebas/contador para leer el LDN; el resumen estadístico sale de contador/estadistica.py.
Escribe 07_resultados/<fecha>_e4_multi.csv y <fecha>_e4_multi_resumen.csv.
"""

import argparse
import csv
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from contador import Contador, estadistica  # noqa: E402
from contador.placa import PLACAS  # noqa: E402
from custodia.renovacion import ServicioRenovacion, id_custodia  # noqa: E402

RESULTADOS = RAIZ / "07_resultados"
CONTADORES = ("contador1", "contador2")
CONFIGS = ("uno", "dos-secuencial", "dos-simultaneo")
METRICAS = ["total_ms", "obtener_participaciones_ms", "key_transfer_ms", "ventana_exposicion_kek_ms", "mensajes", "bytes"]


def preparar():
    """Identificador en la custodia y servicio de renovación propio de cada contador."""
    datos = {}
    for nombre in CONTADORES:
        ip = PLACAS[nombre]["ip"]
        with Contador(16, ip) as c:
            ldn = bytes(c.leer("ldn")).decode()
        datos[nombre] = {"ip": ip, "id": id_custodia(ldn, 0), "servicio": ServicioRenovacion()}
    return datos


def renovar(d, nombre, salida):
    t0 = time.perf_counter()
    try:
        m = d[nombre]["servicio"].renovar(d[nombre]["id"], ip=d[nombre]["ip"], estrategia="paralela", suite=0)
        salida[nombre] = {"inicio": t0, "fin": time.perf_counter(), **{k: m[k] for k in METRICAS}}
    except Exception as ex:  # noqa: BLE001  (se cuenta como fallo de la repetición)
        salida[nombre] = {"error": repr(ex)[:160]}


def lote(d, config):
    """Ejecuta una repetición de la configuración; devuelve {contador: métricas} y el tiempo del lote."""
    salida = {}
    if config == "uno":
        renovar(d, "contador1", salida)
    elif config == "dos-secuencial":
        for nombre in CONTADORES:
            renovar(d, nombre, salida)
    else:
        hilos = [threading.Thread(target=renovar, args=(d, n, salida)) for n in CONTADORES]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
    validos = [v for v in salida.values() if "error" not in v]
    lote_ms = (max(v["fin"] for v in validos) - min(v["inicio"] for v in validos)) * 1000 if validos else float("nan")
    return salida, lote_ms


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--pausa", type=float, default=2.5, help="segundos mínimos entre el inicio de dos lotes")
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()

    d = preparar()
    filas = []
    for config in a.configs:
        fallos = 0
        print(f"{config}: ", end="", flush=True)
        for rep in range(a.n):
            inicio = time.time()
            salida, lote_ms = lote(d, config)
            for nombre, v in salida.items():
                if "error" in v:
                    fallos += 1
                    print(f"\n  fallo {nombre} rep {rep}: {v['error']}", end="")
                    continue
                filas.append({"config": config, "repeticion": rep, "contador": nombre, "lote_ms": lote_ms,
                              **{k: v[k] for k in METRICAS}})
            if rep % 10 == 9:
                print(rep + 1, end=" ", flush=True)
            time.sleep(max(0.0, a.pausa - (time.time() - inicio)))
        print(f"· fallos {fallos}")

    ruta = RESULTADOS / f"{a.fecha}_e4_multi.csv"
    nuevo = not ruta.exists()
    with open(ruta, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["config", "repeticion", "contador", "lote_ms", *METRICAS])
        if nuevo:
            w.writeheader()
        w.writerows(filas)

    df = pd.DataFrame(filas)
    resumen = []
    for config, g in df.groupby("config", sort=False):
        lotes = g.drop_duplicates("repeticion")["lote_ms"].dropna()
        resumen.append({"config": config, "contador": "lote", "metrica": "lote_ms", **estadistica.resumen(lotes)})
        for nombre, h in g.groupby("contador"):
            for metrica in ("total_ms", "obtener_participaciones_ms", "key_transfer_ms", "ventana_exposicion_kek_ms"):
                x = h[metrica].dropna()
                if len(x) >= 3 and x.std() > 0:
                    resumen.append({"config": config, "contador": nombre, "metrica": metrica, **estadistica.resumen(x)})
            resumen.append({"config": config, "contador": nombre, "metrica": "mensajes", "n": len(h), "mediana": h["mensajes"].median()})
            resumen.append({"config": config, "contador": nombre, "metrica": "bytes", "n": len(h), "mediana": h["bytes"].median()})
    ruta_res = RESULTADOS / f"{a.fecha}_e4_multi_resumen.csv"
    pd.DataFrame(resumen).to_csv(ruta_res, mode="a", header=not ruta_res.exists(), index=False)
    print(df.groupby(["config", "contador"], sort=False)[["lote_ms", *METRICAS]].median().round(2).to_string())
    print(f"Datos en {ruta.name} y {ruta_res.name}")


if __name__ == "__main__":
    main()
