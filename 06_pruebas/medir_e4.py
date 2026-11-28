"""Experimento E4: renovación de claves con custodia centralizada frente a distribuida.

Cada repetición renueva de verdad EK y AK en el contador con key_transfer. Configuraciones:
  - centralizada: el head-end guarda la KEK (aquí, la copia de laboratorio, que es lo que tendría un
    sistema centralizado) y envuelve las claves sin consultar a nadie. La KEK está siempre en memoria;
  - paralela: el servicio de renovación pide la participación a los 5 custodios a la vez y usa las K
    primeras (3 de 5);
  - secuencial: pide solo K, de una en una;
  - paralela-1caido y paralela-2caidos: en paralelo con 1 o 2 contenedores de custodio parados;
  - secuencial-1caido y secuencial-2caidos: de uno en uno con los primeros custodios de la lista parados,
    para medir la espera que añade cada custodio que no responde.
Las de custodios caídos paran y vuelven a arrancar contenedores de Docker (05_custodia/docker-compose.yml).

Métricas por repetición (ms): total, reconstrucción de la KEK, key_transfer (sesión DLMS), ventana de
exposición de la KEK; y mensajes y bytes con los custodios. Las renovaciones se espacian (--pausa)
para no superar el límite de 60 participaciones por minuto de cada custodio.

Uso (desde la raíz del repositorio; la suite debe coincidir con la del firmware):
    .venv\\Scripts\\python 06_pruebas\\medir_e4.py --suite 0
    .venv\\Scripts\\python 06_pruebas\\medir_e4.py --suite 2 --configs centralizada paralela
"""

import argparse
import csv
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
sys.path.insert(0, str(RAIZ / "05_custodia"))
from contador import Contador, claves, estadistica  # noqa: E402
from contador.placa import PLACAS  # noqa: E402
from custodia import reparto  # noqa: E402
from custodia.renovacion import ServicioRenovacion, id_custodia  # noqa: E402

RESULTADOS = RAIZ / "07_resultados"
COMPOSE = RAIZ / "05_custodia" / "docker-compose.yml"
CONFIGS = {
    "centralizada": {"estrategia": None, "caidos": []},
    "paralela": {"estrategia": "paralela", "caidos": []},
    "secuencial": {"estrategia": "secuencial", "caidos": []},
    "paralela-1caido": {"estrategia": "paralela", "caidos": ["c5"]},
    "paralela-2caidos": {"estrategia": "paralela", "caidos": ["c4", "c5"]},
    # En secuencial se piden las participaciones en orden (c1, c2, c3…): se paran los primeros de la
    # lista para que el servicio tenga que esperar a que venza el plazo de cada custodio caído.
    "secuencial-1caido": {"estrategia": "secuencial", "caidos": ["c1"]},
    "secuencial-2caidos": {"estrategia": "secuencial", "caidos": ["c1", "c2"]},
}
METRICAS = ["total_ms", "obtener_participaciones_ms", "key_transfer_ms", "ventana_exposicion_kek_ms", "mensajes", "bytes"]


def docker(*args):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE), *args], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"docker compose {' '.join(args)} falló: {r.stderr[-500:]}")


def renovar_centralizada(ip, suite, contador):
    """Modelo centralizado: la KEK vive en el head-end; solo hay envoltura local y sesión DLMS."""
    kek = claves.kek_laboratorio(claves.kek_laboratorio_de(contador, suite))
    t0 = time.perf_counter()
    nuevas = claves.nuevas_aleatorias(("ek", "ak"), suite)
    envueltas = Contador.envolver(nuevas, kek)
    t1 = time.perf_counter()
    with Contador(4, ip, suite=suite) as c:
        c.key_transfer(nuevas, motivo="E4 centralizada", envueltas=envueltas)
    t2 = time.perf_counter()
    return {"total_ms": (t2 - t0) * 1000, "obtener_participaciones_ms": 0.0, "key_transfer_ms": (t2 - t1) * 1000,
            "ventana_exposicion_kek_ms": float("nan"), "mensajes": 0, "bytes": 0}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--suite", type=int, choices=(0, 2), required=True)
    ap.add_argument("--contador", choices=[n for n, d in PLACAS.items() if d["ip"]], default="contador1")
    ap.add_argument("--configs", nargs="+", choices=list(CONFIGS), default=list(CONFIGS))
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--pausa", type=float, default=1.3, help="segundos mínimos entre el inicio de dos renovaciones")
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()

    ip = PLACAS[a.contador]["ip"]
    with Contador(16, ip) as c:
        ldn = bytes(c.leer("ldn")).decode()
    ident = id_custodia(ldn, a.suite)
    servicio = ServicioRenovacion()
    # La KEK de la línea base centralizada debe ser la misma que custodian los custodios.
    kek, _ = servicio.obtener_kek(ident)
    if bytes(kek) != claves.kek_laboratorio(claves.kek_laboratorio_de(a.contador, a.suite)):
        sys.exit("la copia de laboratorio de la KEK no coincide con la de los custodios")
    reparto.borrar(kek)

    ruta = RESULTADOS / f"{a.fecha}_e4_renovacion.csv"
    nuevo = not ruta.exists()
    filas = []
    for nombre in a.configs:
        cfg = CONFIGS[nombre]
        if cfg["caidos"]:
            docker("stop", *cfg["caidos"])
            time.sleep(2)
        fallos = 0
        print(f"{nombre} (Suite {a.suite}): ", end="", flush=True)
        try:
            for rep in range(a.n):
                inicio = time.time()
                try:
                    if cfg["estrategia"] is None:
                        m = renovar_centralizada(ip, a.suite, a.contador)
                    else:
                        m = servicio.renovar(ident, ip=ip, estrategia=cfg["estrategia"], suite=a.suite)
                    filas.append({"suite": a.suite, "config": nombre, "repeticion": rep,
                                  **{k: m[k] for k in METRICAS}})
                except Exception as ex:  # noqa: BLE001  (se cuenta y se sigue)
                    fallos += 1
                    print(f"\n  fallo en la repetición {rep}: {repr(ex)[:120]}", end="")
                if rep % 10 == 9:
                    print(rep + 1, end=" ", flush=True)
                time.sleep(max(0.0, a.pausa - (time.time() - inicio)))
        finally:
            if cfg["caidos"]:
                docker("start", *cfg["caidos"])
                time.sleep(3)
        print(f"· fallos {fallos}")

    with open(ruta, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["suite", "config", "repeticion", *METRICAS])
        if nuevo:
            w.writeheader()
        w.writerows(filas)

    d = pd.DataFrame(filas)
    resumen = []
    for (suite, nombre), g in d.groupby(["suite", "config"], sort=False):
        for metrica in ("total_ms", "obtener_participaciones_ms", "key_transfer_ms", "ventana_exposicion_kek_ms"):
            x = g[metrica].dropna()
            if len(x) >= 3 and x.std() > 0:
                resumen.append({"suite": suite, "config": nombre, "metrica": metrica, **estadistica.resumen(x)})
        resumen.append({"suite": suite, "config": nombre, "metrica": "mensajes", "n": len(g), "mediana": g["mensajes"].median()})
        resumen.append({"suite": suite, "config": nombre, "metrica": "bytes", "n": len(g), "mediana": g["bytes"].median()})
    ruta_res = RESULTADOS / f"{a.fecha}_e4_resumen.csv"
    pd.DataFrame(resumen).to_csv(ruta_res, mode="a", header=not ruta_res.exists(), index=False)
    tabla = d.groupby("config", sort=False)[["total_ms", "obtener_participaciones_ms", "key_transfer_ms",
                                              "ventana_exposicion_kek_ms", "mensajes", "bytes"]].median().round(2)
    print(tabla.to_string())
    print(f"Datos en {ruta.name} y {ruta_res.name}")


if __name__ == "__main__":
    main()
