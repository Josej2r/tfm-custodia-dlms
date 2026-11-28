"""Prueba de carga del INA219 de Soldered montado en la protoboard (25/11/2026).

La placa C alimenta y lee el INA219 por el cable easyC (ya conectado) y le hace pasar una corriente
conocida: 3V3 de C → IN+ → shunt de 0,1 Ω → IN− → resistencia de 100 Ω → GND. Con 3,3 V salen unos 33 mA
(0,11 W: vale una resistencia de 1/4 W). El 3V3 se toma de J1-2 (fila 43), porque el agujero libre
de la fila 42 lo ocupa el cable rojo del easyC. Sin la resistencia, el 3V3 quedaría en cortocircuito a través
del shunt.

Entre el cable que sale de IN− (fila X) y la resistencia (fila Y) se deja un hueco: con un puente se mide
la tensión y, quitándolo, el polímetro en mA cierra el circuito y mide la corriente. Las lecturas se
comparan con las líneas MON del medidor (V_mV e I_mA), que salen cada segundo sin necesidad de la marca.

Genera esquema_prueba_soldered.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_prueba_soldered.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, AMARILLO, NARANJA, GRIS = "#d32f2f", "#212121", "#1565c0", "#f9c000", "#ef6c00", "#8d8d8d"

fig, ax = plt.subplots(figsize=(13, 8.6))
ax.set_xlim(0, 132)
ax.set_ylim(-2, 86)
ax.set_aspect("equal")
ax.axis("off")
ax.text(66, 83, "Prueba de carga del INA219 de Soldered (placa C, sin la placa A)", ha="center", fontsize=13,
        weight="bold")


def cable(puntos, color, lw=3.0, z=4, estilo="-"):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=lw, ls=estilo, solid_capstyle="round", zorder=z)
    for px, py in (puntos[0], puntos[-1]):
        ax.plot(px, py, "o", ms=6, color=color, mec="white", mew=0.8, zorder=z + 1)


def nota(x, y, texto, color="#37474f", size=8.5, ha="left", fondo=None, weight="normal"):
    caja = dict(boxstyle="round,pad=0.3", fc=fondo, ec="none") if fondo else None
    ax.text(x, y, texto, ha=ha, va="center", fontsize=size, color=color, weight=weight, bbox=caja, zorder=8)


# --- placa C
ax.add_patch(Rectangle((4, 38), 24, 36, fc="#5e3a6e", ec="#37474f", lw=1.3, zorder=2))
ax.text(12, 52, "C", ha="center", fontsize=20, weight="bold", color="white", zorder=3)
ax.text(12, 46.5, "medidor\n(COM5)", ha="center", va="center", fontsize=9, color="white", zorder=3)
for y, t in ((70, "3V3 · J1-1 (fila 42)"), (66, "3V3 · J1-2 (fila 43)"), (60, "5 · SDA"), (57, "6 · SCL"),
             (44, "G · J1-22")):
    ax.plot(28, y, "o", ms=6, color="#ffd54f", zorder=4)
    ax.text(26.5, y, t, ha="right", va="center", fontsize=7.5, color="white", zorder=4)

# --- línea central − (GND común)
ax.plot([4, 128], [6, 6], color=NEGRO, lw=5, zorder=1)
nota(66, 2.5, "línea central −  (GND común de la protoboard)", ha="center", size=9)
cable([(28, 44), (32, 44), (32, 6)], NEGRO, lw=2.5)

# --- INA219 de Soldered (bornera abajo, como en el montaje)
ax.add_patch(FancyBboxPatch((46, 42), 26, 26, boxstyle="round,pad=0.3,rounding_size=1.5", fc="#6b3fa0",
                            ec="#3d2260", lw=1.4, zorder=2))
ax.text(59, 60, "INA219\nSoldered", ha="center", va="center", fontsize=11, weight="bold", color="white", zorder=3)
ax.text(59, 53.5, "shunt R100 · 0x40", ha="center", va="center", fontsize=7.5, color="#e8dcf5", zorder=3)
ax.add_patch(Rectangle((50, 38.5), 18, 8, fc="#bdbdbd", ec="#616161", lw=1.1, zorder=3))
ax.plot([59, 59], [38.5, 46.5], color="#616161", lw=0.9, zorder=4)
for xb, t in ((54.5, "IN+"), (63.5, "IN−")):
    ax.add_patch(Circle((xb, 40.5), 1.3, fc="#757575", ec="#424242", lw=0.9, zorder=4))
    ax.text(xb, 44.4, t, ha="center", va="center", fontsize=9, weight="bold", color="#263238", zorder=5)
ax.add_patch(Rectangle((44.6, 56), 2.4, 6, fc="#fafafa", ec="#757575", lw=1, zorder=4))
for k, (y_c, col) in enumerate(((60, AZUL), (57, AMARILLO))):
    cable([(28, y_c), (44.6, 58.5 + (1 - k) * 1.5)], col, lw=2.2, z=3)
cable([(28, 70), (40, 70), (40, 61.5), (44.6, 61.5)], ROJO, lw=2.2, z=3)
cable([(44.6, 56.5), (36, 56.5), (36, 44), (32, 44)], NEGRO, lw=2.2, z=3)
nota(37, 75, "cable easyC: ya conectado\n(rojo 3V3, negro GND, azul SDA, amarillo SCL)", size=8, color="#5b6472")

# --- circuito de la carga
cable([(28, 66), (34, 66), (34, 30), (54.5, 30), (54.5, 39.2)], NARANJA, lw=3.2, z=5)   # 3V3 (J1-2) -> IN+
nota(36, 33.6, "cable 1:\n3V3 (fila 43) → IN+", color=NARANJA, size=8.5, weight="bold")
cable([(63.5, 39.2), (63.5, 22), (80, 22)], NARANJA, lw=3.2, z=5)                        # IN- -> fila X
nota(66, 19.5, "cable 2: IN− → fila X", color=NARANJA, size=8.5, weight="bold")
# filas X e Y de la protoboard, con el hueco entre ellas
for x, t in ((80, "fila X"), (92, "fila Y")):
    ax.add_patch(Rectangle((x - 1.2, 16), 2.4, 12, fc="#f4efe6", ec="#b9b2a5", lw=1, zorder=2))
    ax.text(x, 29.5, t, ha="center", fontsize=8, color="#555")
cable([(80, 18), (92, 18)], GRIS, lw=2.2, z=5, estilo="--")
nota(86, 14.5, "puente (paso 1)", ha="center", size=7.5, color="#616161")
# resistencia de 100 ohmios de la fila Y a la línea −
xs = [92, 97] + [97 + i * 1.2 for i in range(1, 9)] + [109, 114, 114]
ys = [22, 22] + [22 + (1.6 if i % 2 else -1.6) for i in range(1, 9)] + [22, 22, 6]
ax.plot(xs, ys, color="#5d4037", lw=2.4, zorder=5)
ax.plot([114], [6], "o", ms=6, color=NEGRO, zorder=6)
nota(103, 27, "resistencia 100 Ω\n(marrón-negro-marrón)", ha="center", size=8, color="#5d4037")

# --- polímetro
ax.add_patch(FancyBboxPatch((79, 44), 15, 15, boxstyle="round,pad=0.3,rounding_size=1.2", fc="#ffeb3b",
                            ec="#827717", lw=1.3, zorder=3))
ax.add_patch(Rectangle((81, 52), 11, 5, fc="#cfd8dc", ec="#455a64", lw=1, zorder=4))
ax.text(86.5, 54.5, "mA", ha="center", va="center", fontsize=10, weight="bold", zorder=5)
ax.text(86.5, 47.5, "polímetro\n(paso 2)", ha="center", va="center", fontsize=7.5, zorder=5)
cable([(82, 44), (80, 26)], ROJO, lw=1.8, z=6, estilo=":")
cable([(91, 44), (92, 26)], NEGRO, lw=1.8, z=6, estilo=":")
nota(79.5, 36.5, "roja (borna mA)", color=ROJO, size=7.5, ha="right")
nota(93.5, 36.5, "negra (COM)", color=NEGRO, size=7.5)

# --- pasos
pasos = ("PASOS\n\n"
         "0. Placa C conectada por UART (COM5),\n"
         "   LED verde; el monitor muestra MON\n"
         "   cada segundo.\n\n"
         "1. Tensión: con el puente puesto,\n"
         "   polímetro en V entre fila X y la\n"
         "   línea −. Espera ≈ 3,28 V.\n"
         "   Compara con V_mV de MON.\n\n"
         "2. Corriente: quita el puente y pon el\n"
         "   polímetro en mA entre fila X (roja)\n"
         "   y fila Y (negra). Espera ≈ 32 mA.\n"
         "   Compara con I_mA de MON.\n\n"
         "Vale si coincide en 1–2 %.\n"
         "Los módulos anteriores daban un 24 %\n"
         "menos.")
ax.text(101, 76, pasos, ha="left", va="top", fontsize=8.3, color="#263238", zorder=8,
        bbox=dict(boxstyle="round,pad=0.6", fc="#f5f5f5", ec="#bdbdbd"))

fig.savefig(CARPETA / "esquema_prueba_soldered.png", dpi=150, bbox_inches="tight")
print("esquema_prueba_soldered.png")
