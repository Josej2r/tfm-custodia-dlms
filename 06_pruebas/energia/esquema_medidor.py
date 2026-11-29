"""Esquema del banco de energía: contador 1 medido, INA219 leído por la placa medidora y contador 2.

- Placa A (contador 1): se alimenta por su puerto «UART» a través de dos placas adaptadoras USB-C
  macho-hembra con pines; VBUS pasa por el shunt del INA219 y el resto de líneas van directas.
- Placa C (medidor): alimenta el INA219 desde su 3V3, lo lee por I2C y recibe de A una señal de
  sincronización (GPIO4) más una GND común.
- Placa B (contador 2): directamente al ordenador.

Genera esquema_ina219_medidor.png y .svg en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_medidor.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, VERDE, GRIS, NARANJA, MORADO = ("#c62828", "#212121", "#1565c0", "#2e7d32", "#9e9e9e",
                                                   "#ef6c00", "#6a1b9a")

fig, ax = plt.subplots(figsize=(14, 8.4))
ax.set_xlim(0, 140)
ax.set_ylim(-2, 91)
ax.axis("off")


def caja(x, y, w, h, titulo, subtitulo=None, color="#eef3fa", alto_titulo=1.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.5",
                                fc=color, ec="#5b6472", lw=1.4))
    ax.text(x + w / 2, y + h - alto_titulo, titulo, ha="center", va="top", fontsize=10.5, weight="bold")
    if subtitulo:
        ax.text(x + w / 2, y + h - alto_titulo - 3.2, subtitulo, ha="center", va="top", fontsize=8, color="#5b6472")


def pin(x, y, texto, lado="der", dy=0.0):
    ax.plot(x, y, "o", ms=5, color="#37474f", zorder=5)
    if texto:
        ha = {"der": "left", "izq": "right", "centro": "center"}[lado]
        dx = {"der": 1.2, "izq": -1.2, "centro": 0}[lado]
        ax.text(x + dx, y + dy, texto, ha=ha, va="center", fontsize=8, family="monospace")


def cable(puntos, color, ancho=2.2):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=ancho, solid_capstyle="round", zorder=3)


# ---------------------------------------------------------------- bloques
caja(2, 2, 14, 74, "Ordenador", "3 puertos USB")
caja(22, 46, 20, 30, "Adaptador 1", "hembra · lado ordenador", "#fff7ec")
caja(56, 46, 20, 30, "Adaptador 2", "macho · lado placa A", "#fff7ec")
caja(82, 50, 24, 26, "Placa A · contador 1", "COM3 · 192.0.2.10")
caja(112, 50, 26, 26, "Placa B · contador 2", "COM4 · 192.0.2.11")
caja(38, 24, 22, 18, "INA219", "shunt 0,1 Ω · I2C 0x40", "#f1f8e9", alto_titulo=5.0)
caja(36, 1, 42, 15, "Placa C · medidor", "COM5 · sin Wi-Fi", "#f3e5f5", alto_titulo=5.6)

# Ordenador: tres puertos
for y, t in ((68, "USB 2"), (59, "USB 1"), (8.5, "USB 3")):
    pin(16, y, t, "izq")

# USB 1 -> adaptador 1 (cable USB-A a USB-C o C a C)
cable([(16, 59), (22, 59)], GRIS, 6)
# USB 2 -> placa B, por arriba
cable([(16, 68), (19, 68), (19, 81), (125, 81), (125, 76)], GRIS, 6)
ax.text(72, 82.6, "cable USB directo al puerto «UART» de la placa B", ha="center", fontsize=8, color="#5b6472")
# USB 3 -> placa C
cable([(16, 8.5), (36, 8.5)], GRIS, 6)
ax.text(26, 10.3, "puerto «UART»", ha="center", fontsize=7.5, color="#5b6472")

# Adaptadores: cabeceras y puentes Dupont
filas = ((66, "CC (A5)"), (62.5, "D−"), (59, "D+"), (55.5, "GND"), (50, "VCC"))
for y, n in filas:
    pin(40, y, n, "izq")
    pin(58, y, n, "der")
for y, n in filas[:4]:
    cable([(40, y), (58, y)], NEGRO if n == "GND" else GRIS, 2.2 if n == "GND" else 1.6)
ax.text(49, 68, "cables Dupont", ha="center", fontsize=7.5, color="#5b6472")
# Adaptador 2 -> placa A
cable([(76, 61), (82, 61)], GRIS, 6)
pin(82, 61, None)
ax.text(83.5, 61, "USB-C «UART»", va="center", fontsize=8, family="monospace")

# VBUS a través del shunt
pin(44, 42, "VIN+", "centro", dy=-2.0)
pin(54, 42, "VIN−", "centro", dy=-2.0)
cable([(40, 50), (40, 45), (44, 45), (44, 42)], ROJO)
cable([(58, 50), (58, 45), (54, 45), (54, 42)], ROJO)
ax.text(37, 42.5, "VBUS 5 V\ndel ordenador", ha="right", va="center", fontsize=7.5, color=ROJO)
ax.text(61, 42.5, "VBUS medido,\nhacia la placa A", ha="left", va="center", fontsize=7.5, color=ROJO)

# INA219 -> placa C (alimentación e I2C), en vertical
for x, n_ina, n_c, color in ((42, "VCC", "3V3", NARANJA), (47, "GND", "GND", NEGRO),
                             (52, "SDA", "GPIO8", AZUL), (57, "SCL", "GPIO9", VERDE)):
    pin(x, 24, n_ina, "centro", dy=2.0)
    pin(x, 16, n_c, "centro", dy=-2.2)
    cable([(x, 24), (x, 16)], color)

# Sincronización y GND común: placa A -> placa C
pin(88, 50, "GPIO4", "centro", dy=2.2)
pin(97, 50, "GND", "centro", dy=2.2)
pin(78, 11, "GPIO4", "izq")
pin(78, 6, "GND", "izq")
cable([(88, 50), (88, 11), (78, 11)], MORADO)
cable([(97, 50), (97, 6), (78, 6)], NEGRO)
ax.text(99, 30, "sincronización:\nA pone GPIO4 a 1\ndurante cada ráfaga", ha="left", va="center", fontsize=7.5,
        color=MORADO)

# Leyenda y notas
leyenda = [(ROJO, "VBUS de la placa A (corriente medida)"), (NEGRO, "GND común"),
           (NARANJA, "3,3 V de la placa C al INA219"), (AZUL, "SDA (I2C)"), (VERDE, "SCL (I2C)"),
           (MORADO, "sincronización (GPIO4)"), (GRIS, "USB: datos, CC y alimentación")]
for k, (c, t) in enumerate(leyenda):
    y = 21 - k * 2.6
    ax.plot([112, 116], [y, y], color=c, lw=3)
    ax.text(117, y, t, va="center", fontsize=8)
ax.text(2, 90, "Banco de energía: contador 1 medido con el INA219, que lee la placa medidora", fontsize=12.5,
        weight="bold", va="top")
ax.text(112, 47.5, "En cada placa, solo el conector «UART»:\nel puerto «USB» nativo y el pin 5V\nquedan libres.",
        fontsize=7.5, color=ROJO, va="top")

fig.tight_layout()
for ext in ("png", "svg"):
    fig.savefig(CARPETA / f"esquema_ina219_medidor.{ext}", dpi=160)
print("Esquema guardado en", CARPETA)
