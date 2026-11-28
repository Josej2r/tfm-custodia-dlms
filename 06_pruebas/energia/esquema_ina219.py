"""Esquema de conexión del sensor INA219 (módulo CJMCU-219) para medir el consumo de la placa.

El INA219 se intercala en la línea VBUS del cable USB-C del puerto «UART» de la placa, mediante
un adaptador USB-C macho-hembra con los pines accesibles. Los datos (D+, D-) y las líneas CC
pasan directamente: la placa sigue grabándose y comunicándose por COM3 mientras se mide.

Genera esquema_ina219.png y esquema_ina219.svg en esta misma carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_ina219.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, VERDE, GRIS, NARANJA = "#c62828", "#212121", "#1565c0", "#2e7d32", "#9e9e9e", "#ef6c00"

fig, ax = plt.subplots(figsize=(13, 7.2))
ax.set_xlim(0, 130)
ax.set_ylim(0, 72)
ax.axis("off")


def caja(x, y, w, h, titulo, subtitulo=None, color="#eef3fa"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.5",
                                fc=color, ec="#5b6472", lw=1.4))
    ax.text(x + w / 2, y + h - 1.6, titulo, ha="center", va="top", fontsize=11, weight="bold")
    if subtitulo:
        ax.text(x + w / 2, y + h - 4.8, subtitulo, ha="center", va="top", fontsize=8.5, color="#5b6472")


def pin(x, y, texto, lado="der"):
    ax.plot(x, y, "o", ms=5, color="#37474f", zorder=5)
    ax.text(x + (1.3 if lado == "der" else -1.3), y, texto, ha="left" if lado == "der" else "right",
            va="center", fontsize=8.5, family="monospace")


def cable(puntos, color, ancho=2.2):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=ancho, solid_capstyle="round", zorder=3)


# ---------------------------------------------------------------- bloques
caja(2, 40, 16, 14, "Ordenador", "puerto USB")
caja(26, 34, 24, 28, "Adaptador USB-C", "macho-hembra con pines,\nVBUS cortado entre lados", "#fff7ec")
caja(58, 2, 26, 28, "Módulo INA219", "CJMCU-219 · shunt 0,1 Ω · I2C 0x40", "#f1f8e9")
caja(93, 22, 35, 44, "ESP32-S3-DevKitC-1", "v1.1 · N16R8")

# Ordenador -> adaptador
cable([(18, 46), (26, 46)], GRIS, 6)
ax.text(22, 48, "cable USB", ha="center", fontsize=8, color="#5b6472")

# Adaptador: lado del ordenador (izquierda) y lado de la placa (derecha)
filas = ((52, "CC"), (48.5, "D−"), (45, "D+"), (41.5, "GND"), (38, "VBUS"))
for y, n in filas:
    pin(28, y, n, "der")
    pin(48, y, n, "izq")
for y, n in filas[:4]:
    cable([(33, y), (43, y)], NEGRO if n == "GND" else GRIS, 2.2 if n == "GND" else 1.6)
ax.plot([33.5, 42.5], [38, 38], color=ROJO, lw=1.2, ls=":")
ax.text(38, 39.2, "corte", ha="center", fontsize=7.5, color=ROJO)

# Adaptador -> placa (GND, datos y CC pasan directos)
cable([(50, 46), (88, 46), (88, 58), (95, 58)], GRIS, 6)
ax.text(69, 47.8, "USB-C hacia la placa: GND, D+, D−, CC", ha="center", fontsize=8, color="#5b6472")

# INA219
pin(60, 21, "VIN−", "der")
pin(60, 16, "VIN+", "der")
for y, n in ((21, "VCC"), (16, "GND"), (11, "SDA"), (6, "SCL")):
    pin(82, y, n, "izq")

# Placa: conector UART (USB-C) y cabecera J1
pin(95, 58, "USB-C «UART»  (COM3)", "der")
pin(95, 40, "3V3   (J1-1)", "der")
pin(95, 35, "GND   (G)", "der")
pin(95, 30, "GPIO8 (J1-12)  SDA", "der")
pin(95, 25, "GPIO9 (J1-15)  SCL", "der")

# VBUS a través del shunt: del ordenador a VIN+, de VIN- a la placa
cable([(28, 38), (28, 16), (60, 16)], ROJO)
cable([(48, 38), (48, 21), (60, 21)], ROJO)
ax.text(27, 27, "VBUS 5 V\ndel ordenador", ha="right", va="center", fontsize=8, color=ROJO)
ax.text(49.5, 30, "VBUS medido,\nhacia la placa", ha="left", va="center", fontsize=8, color=ROJO)

# Alimentación y bus I2C del INA219, desde la cabecera de la placa
cable([(82, 21), (87, 21), (87, 40), (95, 40)], NARANJA)
cable([(82, 16), (88.5, 16), (88.5, 35), (95, 35)], NEGRO)
cable([(82, 11), (90, 11), (90, 30), (95, 30)], AZUL)
cable([(82, 6), (91.5, 6), (91.5, 25), (95, 25)], VERDE)

# Leyenda y notas
leyenda = [(ROJO, "VBUS (corriente medida)"), (NEGRO, "GND común"), (NARANJA, "3,3 V para el INA219"),
           (AZUL, "SDA (I2C)"), (VERDE, "SCL (I2C)"), (GRIS, "datos USB y CC, sin cortar")]
for k, (c, t) in enumerate(leyenda):
    y = 13 - k * 2.4
    ax.plot([2, 6], [y, y], color=c, lw=3)
    ax.text(7, y, t, va="center", fontsize=8.5)
ax.text(2, 70, "Medida del consumo de la placa con el INA219 intercalado en VBUS", fontsize=13, weight="bold")
ax.text(2, 66.6, "La placa se alimenta y se comunica por el mismo cable: la grabación y el puerto COM3 siguen funcionando.",
        fontsize=9, color="#5b6472")
ax.text(93, 19.5, "No usar a la vez el pin 5V ni el puerto «USB»:\nlas tres formas de alimentar la placa\nson excluyentes.",
        fontsize=8.2, color=ROJO, va="top")

fig.tight_layout()
for ext in ("png", "svg"):
    fig.savefig(CARPETA / f"esquema_ina219.{ext}", dpi=170)
print("Esquema guardado en", CARPETA)
