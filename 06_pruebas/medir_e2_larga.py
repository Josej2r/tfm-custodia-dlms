"""Experimento E2, prueba larga: evolución del heap y de la pila durante horas de funcionamiento.

Comprueba si el heap libre que baja de una sesión a otra es una fuga o una reserva que se
estabiliza: la curva de carga guarda un registro por minuto hasta CONFIG_TFM_CURVA_FILAS (96)
y el registro de eventos hasta 50, y después ambos sustituyen los más antiguos.

Requiere el firmware con CONFIG_TFM_E2 y la Suite 0. Reinicia la placa y, durante --horas:
  - cada --cada segundos, una sesión de lectura (curva de carga completa incluida);
  - cada --renovar minutos, una renovación de EK y AK con el servicio de renovación
    (arranca los custodios locales).
Guarda cada línea «E2,...» con su hora en 07_resultados/<fecha>_e2_larga.csv y, al terminar,
la gráfica <fecha>_e2_larga.png.

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python 06_pruebas\\medir_e2_larga.py --horas 3
"""

import argparse
import csv
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

import matplotlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from medir_e2_dinamico import (CAMPOS, RAIZ, RESULTADOS, LectorSerie, opciones_contador,  # noqa: E402
                               resolver_contador, sesion_lectura, sesion_publica, sesion_renovacion)

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


class LectorConHora(LectorSerie):
    """Igual que LectorSerie, pero anota el instante de llegada de cada línea."""

    def __init__(self, puerto):
        super().__init__(puerto)
        self.t0 = time.time()

    @property
    def lineas(self):
        return self._lineas

    @lineas.setter
    def lineas(self, valor):
        self._lineas = _ListaConHora(self, valor)


class _ListaConHora(list):
    def __init__(self, lector, inicial):
        super().__init__(inicial)
        self.lector, self.horas = lector, []

    def append(self, linea):
        self.horas.append(time.time() - self.lector.t0)
        super().append(linea)


def grafica(ruta_csv, ruta_png):
    import pandas as pd
    d = pd.read_csv(ruta_csv)
    s = d[d.momento == "sesion"]
    fig, ejes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    ejes[0].plot(s.minuto, s.int_inicio_sesion / 1024, ".", ms=3, label="libre al empezar la sesión")
    ejes[0].plot(s.minuto, s.int_min / 1024, ".", ms=3, alpha=0.5, label="mínimo durante la sesión")
    ejes[0].set_ylabel("Heap interno libre (KiB)")
    ejes[0].legend(loc="lower left")
    ejes[1].plot(s.minuto, s.pila_dlms_libre, ".", ms=3, label="tarea DLMS")
    ejes[1].plot(s.minuto, s.pila_curva_libre, ".", ms=3, label="tarea de la curva de carga")
    ejes[1].set_ylabel("Pila libre mínima (B)")
    ejes[1].set_xlabel("Minutos desde el arranque")
    ejes[1].legend(loc="lower left")
    for e in ejes:
        e.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(ruta_png, dpi=150)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--horas", type=float, default=3.0)
    ap.add_argument("--cada", type=float, default=60.0, help="segundos entre sesiones de lectura")
    ap.add_argument("--renovar", type=float, default=30.0, help="minutos entre renovaciones (0 = ninguna)")
    opciones_contador(ap)
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()
    ip, a.puerto, sufijo = resolver_contador(a)

    ruta = RESULTADOS / f"{a.fecha}_e2_larga{sufijo}.csv"
    custodios = None
    if a.renovar:
        custodios = subprocess.Popen([sys.executable, str(RAIZ / "05_custodia" / "tfm_custodia.py"), "custodios"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(15)   # en la prueba corta, la primera petición llegó antes de que respondieran
    lector = LectorConHora(a.puerto)
    lector.start()
    fallos, renovaciones = [], 0
    inicio = time.time()
    try:
        lector.esperar(2)
        ldn = sesion_publica(ip)
        proxima_renovacion = inicio + a.renovar * 60 if a.renovar else float("inf")
        while time.time() - inicio < a.horas * 3600:
            ciclo = time.time()
            try:
                if ciclo >= proxima_renovacion:
                    sesion_renovacion(0, ldn, ip)
                    renovaciones += 1
                    proxima_renovacion += a.renovar * 60
                else:
                    sesion_lectura(0, ip)
            except Exception as e:  # una sesión fallida no detiene la prueba: se anota
                fallos.append((datetime.now().isoformat(timespec="seconds"), repr(e)[:200]))
            transcurrido = (time.time() - inicio) / 60
            print(f"\r{transcurrido:6.1f} min | líneas E2 {len(lector.lineas)} | renovaciones {renovaciones} | fallos {len(fallos)}",
                  end="", flush=True)
            time.sleep(max(0.0, a.cada - (time.time() - ciclo)))
        time.sleep(3)
    finally:
        lector.parar = True
        if custodios:
            custodios.terminate()

    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["minuto", "momento"] + CAMPOS)
        for t, l in zip(lector.lineas.horas, lector.lineas):
            w.writerow([round(t / 60, 3), l[1]] + l[2:10] + [""] * (10 - len(l)))
    grafica(ruta, ruta.with_suffix(".png"))
    print(f"\nGuardado {ruta} y {ruta.with_suffix('.png').name}; renovaciones {renovaciones}; fallos {len(fallos)}")
    for f_ in fallos:
        print("  fallo:", *f_)


if __name__ == "__main__":
    main()
