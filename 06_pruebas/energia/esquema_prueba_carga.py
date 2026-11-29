"""Prueba del INA219 sin la placa A: la placa C lo alimenta, lo lee y le hace pasar una corriente conocida.

La corriente sale del 3V3 de la placa C, entra por VIN+, atraviesa el shunt de 0,1 Ω, sale por VIN− y
vuelve al punto común de GND a través de una resistencia de 100-330 Ω, que la limita a 33-10 mA. Sin esa resistencia,
VIN− quedaría unido a GND y el 3V3 estaría en cortocircuito a través del shunt.

La medida se dispara tocando con el cable de GPIO4 de la placa C cualquier punto a 3V3 (el tornillo
VIN+) durante unos segundos: el medidor (04_firmware/medidor) mide mientras GPIO4 está a 1.

Genera esquema_prueba_carga.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_prueba_carga.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, VERDE, NARANJA, MORADO, MARRON = ("#c62828", "#212121", "#1565c0", "#2e7d32", "#ef6c00",
                                                     "#6a1b9a", "#5d4037")

fig, ax = plt.subplots(figsize=(13, 8.8))
ax.set_xlim(0, 132)
ax.set_ylim(-4, 84)
ax.axis("off")


def caja(x, y, w, h, titulo, sub, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.5",
                                fc=color, ec="#5b6472", lw=1.4))
    ax.text(x + w / 2, y + h - 1.5, titulo, ha="center", va="top", fontsize=12, weight="bold")
    ax.text(x + w / 2, y + h - 5, sub, ha="center", va="top", fontsize=8.5, color="#5b6472")


def pin(x, y, texto, lado):
    ax.plot(x, y, "o", ms=6, color="#37474f", zorder=5)
    ha, dx = ("right", -1.2) if lado == "izq" else ("left", 1.2)
    ax.text(x + dx, y, texto, ha=ha, va="center", fontsize=9.5, family="monospace")


def cable(puntos, color, lw=2.8):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=3)


# --- Placa C
caja(4, 8, 32, 70, "Placa C · medidor", "ESP32-S3-DevKitC-1", "#f3e5f5")
ax.text(20, 10.5, "USB «UART» → ordenador", ha="center", fontsize=8.5, color="#5b6472")
XC = 36
filas_c = [(66, "J1 pin 1 · 3V3"), (61, "J1 pin 2 · 3V3"), (52, "J1 pin 4 · GPIO4"), (44, "J1 pin 12 · GPIO8"),
           (38, "J1 pin 15 · GPIO9"), (18, "J1 pin 22 · GND")]
for y, t in filas_c:
    pin(XC, y, t, "izq")

# --- INA219: fila de pines a la izquierda, bornera de tornillo a la derecha
caja(72, 22, 26, 52, "INA219", "shunt 0,1 Ω · I2C 0x40", "#f1f8e9")
XI, XB = 72, 98
for nombre, y in {"VCC": 66, "VIN+": 61, "SDA": 44, "SCL": 38, "VIN−  (libre)": 32, "GND": 28}.items():
    pin(XI, y, nombre, "der")
ax.text(XB - 1.2, 56.5, "bornera de tornillo", ha="right", fontsize=8, color="#5b6472")
pin(XB, 52, "VIN+", "izq")
pin(XB, 46, "VIN−", "izq")
ax.text(XB + 1.5, 52, "← aquí se toca con el extremo\n    suelto de GPIO4 (2 s, al avisar)", ha="left", va="center",
        fontsize=8.5, color=MORADO, weight="bold")

# --- cables directos placa C -> INA219
cable([(XC, 66), (XI, 66)], NARANJA)
cable([(XC, 61), (XI, 61)], ROJO)
cable([(XC, 44), (XI, 44)], AZUL)
cable([(XC, 38), (XI, 38)], VERDE)

# --- punto común de GND: llegan el GND de la placa C, el GND del INA219 y la resistencia (nunca VIN− directo)
XP, YP = 58, 18
cable([(XC, 18), (XP, YP)], NEGRO)
cable([(XP, YP), (XP, 28), (XI, 28)], NEGRO)
ax.plot(XP, YP, "o", ms=13, color=NEGRO, zorder=6)
ax.text(XP, YP - 2.6, "PUNTO COMÚN GND", ha="center", va="top", fontsize=9, weight="bold")

# --- carga: tornillo VIN− -> resistencia -> punto común GND
XR = 116
cable([(XB, 46), (XR, 46), (XR, 38)], ROJO)
ax.add_patch(Rectangle((XR - 2.5, 26), 5, 12, fc="#fff8e1", ec=NEGRO, lw=1.6, zorder=4))
for yb, c in zip((35.5, 33, 30.5), ("#6d4c41", NEGRO, "#6d4c41")):
    ax.add_patch(Rectangle((XR - 2.5, yb - 0.6), 5, 1.2, fc=c, ec="none", zorder=5))
ax.text(XR + 4, 32, "RESISTENCIA\n100–330 Ω, ¼ W\n(100 Ω: marrón,\nnegro, marrón)", ha="left", va="center",
        fontsize=8.5, weight="bold", color=MARRON)
cable([(XR, 26), (XR, YP), (XP, YP)], NEGRO)
ax.text(87, YP + 1.2, "la resistencia vuelve al punto común", ha="center", fontsize=8.5, color="#37474f")

# --- disparo: GPIO4 con un extremo suelto
cable([(XC, 52), (52, 52)], MORADO)
ax.plot(52, 52, "o", ms=8, mfc="white", mec=MORADO, mew=2, zorder=6)
ax.text(52, 54, "extremo SUELTO", ha="center", va="bottom", fontsize=8.5, color=MORADO, weight="bold")

# --- avisos
ax.text(66, 3.5, "NUNCA un cable directo de GND a VIN−: entre los dos va SIEMPRE la resistencia.",
        ha="center", fontsize=10, color=ROJO, weight="bold")
ax.text(66, -0.5, "Antes de enchufar, con el polímetro entre VIN+ y GND: el valor de la resistencia (nunca 0 Ω).   "
        "Corriente esperada: 3,3 V / R (100 Ω → 33 mA).", ha="center", fontsize=8.5, color="#37474f")

fig.savefig(CARPETA / "esquema_prueba_carga.png", dpi=150, bbox_inches="tight")
print("esquema_prueba_carga.png")
