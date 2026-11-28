"""E2, búsqueda de la pérdida de memoria: heap perdido por sesión según el tipo de sesión.

La prueba larga (07/11/2026) mostró, con la curva de carga ya llena, una bajada del heap de unos
63 B/min (~30 B por sesión). Este script separa las causas posibles con fases independientes:

  A. reposo: nada durante unos minutos (pérdida con el tiempo y crecimiento de la curva);
  B. sesiones públicas: cliente 16, lectura del LDN;
  C. sesiones cifradas: cliente 4, lectura del reloj (asociación HIGH_GMAC y AES-GCM);
  D. lectura de la curva: cliente 4, curva de carga completa.

Requiere el firmware con CONFIG_TFM_E2, que escribe el heap libre cada 10 s («E2,periodo») y al
cerrar cada sesión. El heap de cada fase se toma de los registros periódicos en el reposo de antes y
de después; se descuenta el crecimiento de la curva (la pendiente de la fase A) y se divide por el
número de sesiones que registró el contador. Guarda las líneas en 07_resultados/<fecha>_e2_fuga.csv.

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python 06_pruebas\\medir_e2_fuga.py --contador contador2
"""

import argparse
import csv
import statistics
import time
from datetime import date

from medir_e2_dinamico import RESULTADOS, opciones_contador, resolver_contador
from medir_e2_larga import LectorConHora
from contador import Contador


def sesiones(ip, cliente, objeto, n):
    hechas = 0
    for _ in range(n):
        try:
            with Contador(cliente, ip) as c:
                c.leer_perfil(objeto) if objeto == "curva" else c.leer(objeto)
            hechas += 1
        except Exception as ex:  # noqa: BLE001  (se anota y se sigue)
            print("  fallo:", repr(ex)[:100])
    return hechas


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opciones_contador(ap)
    ap.add_argument("--n", type=int, default=300, help="sesiones de las fases B y C (la D usa n/3)")
    ap.add_argument("--reposo", type=float, default=180, help="segundos de la fase A")
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()
    ip, puerto, sufijo = resolver_contador(a)

    lector = LectorConHora(puerto)
    lector.start()
    marcas = []                                     # (fase, inicio, fin) en segundos desde el arranque
    t = lambda: time.time() - lector.t0             # noqa: E731

    def fase(nombre, accion):
        inicio = t()
        print(f"{inicio / 60:6.1f} min · fase {nombre}...", flush=True)
        resultado = accion()
        marcas.append((nombre, inicio, t()))
        return resultado

    try:
        lector.esperar(2, espera_s=30)
        time.sleep(60)                              # la red y el reloj se estabilizan
        fase("A reposo", lambda: time.sleep(a.reposo))
        time.sleep(30)
        fase("B públicas", lambda: sesiones(ip, 16, "ldn", a.n))
        time.sleep(30)
        fase("C cifradas", lambda: sesiones(ip, 4, "reloj", a.n))
        time.sleep(30)
        fase("D curva", lambda: sesiones(ip, 4, "curva", max(1, a.n // 3)))
        time.sleep(40)
    finally:
        lector.parar = True

    lineas = list(zip(lector.lineas.horas, lector.lineas))
    ruta = RESULTADOS / f"{a.fecha}_e2_fuga{sufijo}.csv"
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["segundo", "momento", "int_libre", "int_min", "psram_libre", "psram_min", "pila_dlms", "pila_curva",
                    "int_inicio_sesion", "psram_inicio_sesion"])
        for h, l in lineas:
            w.writerow([round(h, 1), l[1]] + l[2:10] + [""] * (10 - len(l)))
        for nombre, ini, fin in marcas:
            w.writerow([round(ini, 1), f"inicio {nombre}", *[""] * 8])
            w.writerow([round(fin, 1), f"fin {nombre}", *[""] * 8])

    periodo = [(h, int(l[2])) for h, l in lineas if l[1] == "periodo"]
    sesion = [h for h, l in lineas if l[1] == "sesion"]

    def heap_en(ini, fin):
        valores = [v for h, v in periodo if ini <= h <= fin]
        return statistics.median(valores) if valores else None

    a_ini, a_fin = marcas[0][1], marcas[0][2]
    muestras_a = [(h, v) for h, v in periodo if a_ini <= h <= a_fin]
    pendiente = 0.0
    if len(muestras_a) >= 3:
        xs, ys = zip(*muestras_a)
        mx, my = statistics.mean(xs), statistics.mean(ys)
        pendiente = sum((x - mx) * (y - my) for x, y in muestras_a) / sum((x - mx) ** 2 for x in xs)
    print(f"\nFase A (reposo): {pendiente * 60:+.1f} B/min de heap libre (crecimiento de la curva y otros)")
    for nombre, ini, fin in marcas[1:]:
        antes = heap_en(ini - 30, ini)
        despues = heap_en(fin + 5, fin + 35)
        n = sum(1 for h in sesion if ini <= h <= fin + 3)
        if antes is None or despues is None or n == 0:
            print(f"Fase {nombre}: sin datos suficientes")
            continue
        bruto = despues - antes
        neto = bruto - pendiente * (fin - ini + 35)
        print(f"Fase {nombre}: {n} sesiones en {fin - ini:.0f} s · heap {bruto:+.0f} B "
              f"({neto:+.0f} B descontando el reposo): {neto / n:+.1f} B por sesión")
    print(f"Datos en {ruta}")


if __name__ == "__main__":
    main()
