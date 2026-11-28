"""Experimento E2, parte estática: memoria del firmware con la Suite 0 y con la Suite 2.

Compila el firmware dos veces a partir del sdkconfig actual (cambiando solo la suite y con
CONFIG_TFM_E1 desactivada), en carpetas aparte para no tocar 04_firmware/build ni su sdkconfig,
y guarda en 07_resultados/:
  - <fecha>_e2_estatico.csv: flash y RAM estática por tipo de memoria y suite (idf.py size).
  - <fecha>_e2_componentes.csv: flash y RAM estática por biblioteca y suite (idf.py size-components).

Es un valor por compilación: no necesita repeticiones (apartado 3.2.3).

Uso (desde la raíz del repositorio, en una consola con ESP-IDF activado):
    . C:\\Espressif\\tools\\Microsoft.v5.5.6.PowerShell_profile.ps1
    python 06_pruebas\\medir_e2.py

Las compilaciones van a 04_firmware/build_e2/ (fuera de Git). La ruta debe ser corta: CMake admite
como máximo 250 caracteres por archivo objeto y la compilación falla en carpetas profundas.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FIRMWARE = RAIZ / "04_firmware"
RESULTADOS = RAIZ / "07_resultados"
SUITES = {"suite0": "CONFIG_TFM_SUITE_0", "suite2": "CONFIG_TFM_SUITE_2"}

# Campos de «idf.py size --format json» que se publican, con su nombre en la memoria
CAMPOS = [
    ("flash_code", "Flash: código (.text)"),
    ("flash_rodata", "Flash: datos constantes (.rodata)"),
    ("diram_data", "RAM interna: datos inicializados (.data)"),
    ("diram_bss", "RAM interna: datos sin inicializar (.bss)"),
    ("diram_text", "RAM interna: código en IRAM (.text)"),
    ("used_iram", "IRAM (.text y .vectors)"),
    ("total_size", "Imagen total"),
]


def sdkconfig_para(texto, suite):
    """Devuelve el sdkconfig con solo la suite pedida activa y E1 desactivada."""
    for nombre, opcion in SUITES.items():
        activa = nombre == suite
        texto = re.sub(rf"^(# )?{opcion}(=y| is not set)$",
                       f"{opcion}=y" if activa else f"# {opcion} is not set", texto, flags=re.M)
    texto = re.sub(r"^CONFIG_TFM_E1=y$", "# CONFIG_TFM_E1 is not set", texto, flags=re.M)
    texto = re.sub(r"^CONFIG_TFM_E1_REPETICIONES=.*\n", "", texto, flags=re.M)
    return texto


def idf(*args):
    orden = ["idf.py", "-C", str(FIRMWARE), *args]
    r = subprocess.run(orden, capture_output=True, text=True, shell=sys.platform == "win32")
    if r.returncode != 0:
        sys.exit(f"Falló {' '.join(args[:5])}:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def medir(directorio, suite, base):
    cfg = directorio / f"sdkconfig_{suite}"
    cfg.write_text(sdkconfig_para(base, suite), encoding="utf-8")
    build = directorio / f"build_{suite}"
    comunes = ["-B", str(build), "-D", f"SDKCONFIG={cfg}"]
    idf(*comunes, "build")
    idf(*comunes, "size", "--format", "json", "--output-file", str(directorio / f"size_{suite}.json"))
    idf(*comunes, "size-components", "--format", "json", "--output-file", str(directorio / f"comp_{suite}.json"))
    leer = lambda n: json.loads((directorio / n).read_text(encoding="utf-8-sig"))
    return leer(f"size_{suite}.json"), leer(f"comp_{suite}.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=FIRMWARE / "build_e2", help="carpeta de las compilaciones")
    ap.add_argument("--fecha", default=date.today().isoformat())
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    base = (FIRMWARE / "sdkconfig").read_text(encoding="utf-8")
    datos = {s: medir(a.dir, s, base) for s in SUITES}

    with open(RESULTADOS / f"{a.fecha}_e2_estatico.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["metrica", "campo_idf", "suite0_B", "suite2_B", "diferencia_B"])
        for campo, nombre in CAMPOS:
            v0, v2 = datos["suite0"][0][campo], datos["suite2"][0][campo]
            w.writerow([nombre, campo, v0, v2, v2 - v0])

    c0, c2 = datos["suite0"][1], datos["suite2"][1]
    with open(RESULTADOS / f"{a.fecha}_e2_componentes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["componente", "flash_suite0_B", "flash_suite2_B", "ram_estatica_suite0_B", "ram_estatica_suite2_B"])
        for k in sorted(set(c0) | set(c2), key=lambda k: -c0.get(k, {}).get("flash_total", 0)):
            g = lambda c, m: c.get(k, {}).get(m, 0)
            w.writerow([k, g(c0, "flash_total"), g(c2, "flash_total"), g(c0, "ram_st_total"), g(c2, "ram_st_total")])
    print(f"Resultados en {RESULTADOS} ({a.fecha}_e2_estatico.csv y _componentes.csv)")


if __name__ == "__main__":
    main()
