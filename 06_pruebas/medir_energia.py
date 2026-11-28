"""Energía por operación de E1: ráfagas del contador (placa A) medidas por la placa C con el INA219.

El contador debe llevar el firmware con CONFIG_TFM_ENERGIA (main/prueba_energia.c) y el medidor el de
04_firmware/medidor. Las dos placas comparten la señal de la marca (GPIO7 de A → GPIO10 de C) y GND (06_pruebas/energia/README.md).

El script reinicia primero el medidor y después el contador, lee los dos puertos serie a la vez y
empareja cada ráfaga por su orden: la línea «EN,R,…» del contador con la «MED,…» del medidor.
  - Sin sensor: comprueba la sincronización (duración medida por A frente a la medida por C).
  - Con sensor: energía por operación = (potencia media de la ráfaga - potencia media de la espera
    activa) × duración / operaciones, que descuenta lo que consume la placa sin cifrar.

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python 06_pruebas\\medir_energia.py
"""

import argparse
import csv
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pandas as pd
import serial

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "06_pruebas"))
from contador import estadistica  # noqa: E402
from contador.placa import puerto_de  # noqa: E402

RESULTADOS = RAIZ / "07_resultados"
CAMPOS_MED = ["rafaga", "dur_c_us", "muestras", "v_mV", "i_mA", "p_mW", "e_uJ", "desbordes", "errores_i2c",
              "descartadas"]


def reiniciar(s):
    """Reinicio por RTS reescribiendo DTR (truco de esptool, ver contador/placa.py)."""
    s.dtr = False
    s.rts = True
    s.dtr = s.dtr
    time.sleep(0.1)
    s.rts = False
    s.dtr = s.dtr


def leer(s, prefijo, destino, parar):
    pendiente = b""
    while not parar.is_set():
        pendiente += s.read(4096)
        *lineas, pendiente = pendiente.split(b"\n")
        for linea in lineas:
            texto = linea.decode("utf-8", "replace").strip()
            if texto.startswith(prefijo):
                destino.append(texto.split(","))
                if prefijo == "EN," and texto == "EN,FIN":
                    parar.set()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--contador", default="contador1")
    ap.add_argument("--espera", type=float, default=600, help="segundos máximos de la campaña")
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()

    com_a, com_c = puerto_de(a.contador), puerto_de("medidor")
    print(f"Contador: {com_a} · medidor: {com_c}")
    lineas_a, lineas_c, parar = [], [], threading.Event()
    with serial.Serial(com_c, 115200, timeout=0.2) as sc, serial.Serial(com_a, 115200, timeout=0.2) as sa:
        hilo_c = threading.Thread(target=leer, args=(sc, "MED,", lineas_c, parar), daemon=True)
        hilo_c.start()
        reiniciar(sc)
        fin = time.time() + 10
        while not any(l[1] == "INICIO" for l in lineas_c) and time.time() < fin:
            time.sleep(0.1)
        inicio_c = [l for l in lineas_c if l[1] == "INICIO"]
        if not inicio_c:
            sys.exit("el medidor no ha arrancado (no llega «MED,INICIO»)")
        hay_sensor = inicio_c[0][2] == "1"
        print(f"Medidor listo: sensor {'detectado' if hay_sensor else 'NO detectado (solo sincronización)'}")
        lineas_c.clear()
        hilo_a = threading.Thread(target=leer, args=(sa, "EN,", lineas_a, parar), daemon=True)
        hilo_a.start()
        reiniciar(sa)
        # Si A estaba a mitad de una ráfaga de la tanda anterior, al reiniciarse baja la marca y el medidor
        # envía una ráfaga truncada: se descarta. La primera ráfaga nueva empieza ~1,4 s tras el arranque.
        time.sleep(0.5)
        lineas_c.clear()
        parar.wait(a.espera)
        time.sleep(1)                    # la última línea del medidor llega tras la bajada de la señal
        parar.set()
        hilo_a.join(1)
        hilo_c.join(1)

    # Solo las ráfagas posteriores al último arranque de A: el hilo empieza a leer antes del reinicio y
    # puede recoger líneas de la tanda anterior (el 26/11/2026 eso desplazó una posición el emparejamiento).
    inicios = [i for i, l in enumerate(lineas_a) if l[1] == "INICIO"]
    if not inicios:
        sys.exit("el contador no ha arrancado (no llega «EN,INICIO»)")
    rafagas_a = [l for l in lineas_a[inicios[-1]:] if l[1] == "R"]
    if not rafagas_a:
        sys.exit("el contador no ha enviado ráfagas: ¿lleva CONFIG_TFM_ENERGIA?")
    filas = []
    for la, lc in zip(rafagas_a, lineas_c):
        m = dict(zip(CAMPOS_MED, lc[1:]))
        filas.append({"indice": int(la[2]), "variante": la[3], "operaciones": int(la[4]), "dur_a_us": int(la[5]),
                      **{k: float(v) for k, v in m.items()}})
    print(f"Ráfagas: {len(rafagas_a)} del contador, {len(lineas_c)} del medidor")
    if len(rafagas_a) != len(lineas_c):
        print("AVISO: el número de ráfagas no coincide; revisar el cable de la marca (GPIO7 de A → GPIO10 de C) y la GND común")

    d = pd.DataFrame(filas)
    d["dif_us"] = d["dur_c_us"] - d["dur_a_us"]
    print("\nSincronización (duración según el medidor - según el contador, µs):")
    print(d.groupby("variante", sort=False)["dif_us"].describe()[["count", "mean", "min", "max"]].round(1).to_string())

    sufijo = "e1_energia" if hay_sensor else "e1_energia_sincronizacion"
    ruta = RESULTADOS / f"{a.fecha}_{sufijo}.csv"
    d.to_csv(ruta, index=False, quoting=csv.QUOTE_MINIMAL)
    print(f"\nDatos en {ruta.name}")
    if not hay_sensor:
        return

    p_espera = d.loc[d["variante"] == "espera", "p_mW"].median()
    p_reposo = d.loc[d["variante"] == "reposo", "p_mW"].median()
    print(f"\nPotencia media: reposo {p_reposo:.1f} mW, espera activa {p_espera:.1f} mW")
    cif = d[d["operaciones"] > 0].copy()
    cif["e_op_uJ"] = (cif["p_mW"] - p_espera) * 1e-3 * cif["dur_a_us"] / cif["operaciones"]
    cif["t_op_us"] = cif["dur_a_us"] / cif["operaciones"]
    resumen = []
    for variante, g in cif.groupby("variante", sort=False):
        resumen.append({"variante": variante, "metrica": "e_op_uJ", **estadistica.resumen(g["e_op_uJ"])})
        resumen.append({"variante": variante, "metrica": "p_mW", **estadistica.resumen(g["p_mW"])})
        resumen.append({"variante": variante, "metrica": "t_op_us", **estadistica.resumen(g["t_op_us"])})
    r = pd.DataFrame(resumen)
    r.to_csv(RESULTADOS / f"{a.fecha}_e1_energia_resumen.csv", index=False)
    print(r[["variante", "metrica", "n", "mediana", "media"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
