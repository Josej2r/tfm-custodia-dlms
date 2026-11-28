"""Experimento E1: recoge por el puerto serie las medidas de prueba_e1.c y las analiza.

Requiere el firmware compilado con CONFIG_TFM_E1 (menú «Contador TFM»). Reinicia la placa,
espera a «E1,FIN» y guarda en 07_resultados/:
  - <fecha>_e1_cifrado.csv: una fila por operación (variante, repetición, ciclos, µs).
  - <fecha>_e1_resumen.csv: estadísticos por variante (contador/estadistica.py).
  - <fecha>_e1_qq.png: gráficos Q-Q frente a la normal, para la comprobación de normalidad.

Uso (desde la raíz del repositorio):
    .venv\\Scripts\\python 06_pruebas\\medir_e1.py
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
import serial
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contador import estadistica  # noqa: E402
from contador.placa import PLACAS, puerto_de  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTADOS = Path(__file__).resolve().parents[1] / "07_resultados"


def recoger(puerto, espera_s):
    """Reinicia la placa y devuelve (cabecera, {variante: [ciclos]}) leídos del puerto serie."""
    datos, cabecera, descartadas = {}, None, []
    with serial.Serial(puerto, 115200, timeout=0.5) as s:
        # Reinicio por RTS reescribiendo DTR después (truco de esptool, ver contador/placa.py).
        s.dtr = False
        s.rts = True
        s.dtr = s.dtr
        time.sleep(0.1)
        s.rts = False
        s.dtr = s.dtr
        fin = time.time() + espera_s
        pendiente = b""
        while time.time() < fin:
            pendiente += s.read(65536)
            *lineas, pendiente = pendiente.split(b"\n")
            for linea in lineas:
                campos = linea.decode("utf-8", "replace").strip().split(",")
                if campos[:2] == ["E1", "INICIO"]:
                    cabecera = {"repeticiones": int(campos[2]), "calentamiento": int(campos[3]),
                                "frecuencia_hz": int(campos[4]), "bytes": int(campos[5])}
                elif campos[:2] == ["E1", "DATOS"]:
                    try:
                        valores = [int(v) for v in campos[4].split(";")]
                    except (IndexError, ValueError):
                        descartadas.append(linea[:80])   # mensaje del sistema mezclado con los datos
                        continue
                    datos.setdefault(campos[2], []).extend(valores)
                elif campos[:2] == ["E1", "FIN"]:
                    if descartadas:
                        print(f"Aviso: {len(descartadas)} líneas de datos descartadas por estar mal formadas")
                    return cabecera, datos
    raise TimeoutError("no llegó «E1,FIN»: ¿está compilado el firmware con CONFIG_TFM_E1?")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--contador", choices=[n for n, d in PLACAS.items() if d["ip"]], default="contador1",
                   help="placa que se mide (por defecto, contador1)")
    p.add_argument("--puerto", default=None, help="COM de la placa (por defecto, el de su número de serie)")
    p.add_argument("--espera", type=int, default=300, help="segundos máximos de espera")
    p.add_argument("--salida", type=Path, default=RESULTADOS, help="carpeta de resultados (por defecto, 07_resultados)")
    args = p.parse_args()

    args.puerto = args.puerto or puerto_de(args.contador)
    print(f"Contador: {args.contador} · {args.puerto}")
    cabecera, datos = recoger(args.puerto, args.espera)
    mhz = cabecera["frecuencia_hz"] / 1e6
    hoy = date.today().isoformat() + ("" if args.contador == "contador1" else f"_{args.contador}")
    args.salida.mkdir(exist_ok=True)

    filas = [{"variante": v, "repeticion": i, "ciclos": c, "us": c / mhz}
             for v, ciclos in datos.items() for i, c in enumerate(ciclos)]
    pd.DataFrame(filas).to_csv(args.salida / f"{hoy}_e1_cifrado.csv", index=False)

    resumen = []
    for v, ciclos in datos.items():
        if len(ciclos) != cabecera["repeticiones"]:
            print(f"Aviso: {v} tiene {len(ciclos)} medidas de {cabecera['repeticiones']}")
        resumen.append({"variante": v, **estadistica.resumen(np.array(ciclos) / mhz)})
    tabla = pd.DataFrame(resumen)
    tabla.to_csv(args.salida / f"{hoy}_e1_resumen.csv", index=False)

    fig, ejes = plt.subplots(1, len(datos), figsize=(4 * len(datos), 4))
    for eje, (v, ciclos) in zip(np.atleast_1d(ejes), datos.items()):
        stats.probplot(np.array(ciclos) / mhz, dist="norm", plot=eje)
        eje.set_title(v)
        eje.set_xlabel("Cuantiles teóricos (normal)")
        eje.set_ylabel("Tiempo medido (µs)")
    fig.tight_layout()
    fig.savefig(args.salida / f"{hoy}_e1_qq.png", dpi=150)

    print(f"E1: {cabecera['repeticiones']} repeticiones por variante, {cabecera['bytes']} B, CPU a {mhz:.0f} MHz")
    columnas = ["variante", "media", "desv_tipica", "ic95_media_inf", "ic95_media_sup", "mediana",
                "ic95_mediana_inf", "ic95_mediana_sup", "p5", "p95", "shapiro_p", "n_necesario_piloto"]
    with pd.option_context("display.width", 200, "display.float_format", "{:.2f}".format):
        print(tabla[columnas].to_string(index=False))
    print(f"Archivos en {args.salida}: {hoy}_e1_cifrado.csv, {hoy}_e1_resumen.csv, {hoy}_e1_qq.png")


if __name__ == "__main__":
    main()
