"""Plano de la protoboard EIC-104-1 con C y A arriba y sus J1 enfrentadas (propuesta del 19/11/2026).

- Placa C (medidor) arriba en el bloque izquierdo, girada (USB hacia arriba), pines en las columnas A e I:
  su J1 queda accesible por la columna J, junto a la línea central. Fila de su pin n: 25 − n.
- Placa A (contador medido) arriba en el bloque derecho, sin girar (USB hacia abajo), pines en B y J:
  su J1 queda accesible por la columna A, junto a la línea central. Fila de su pin m: 2 + m.
- Marca de la ráfaga en la misma fila (21): GPIO13 de A (J1-19) → GPIO4 de C (J1-4).
- INA219 apoyado bajo C, con el cable easyC corto a C: VCC al 3V3 (J1-1), SDA a GPIO5 (J1-5), SCL a GPIO6 (J1-6).
- Adaptadores USB-C apoyados bajo A: el adaptador 2 va enchufado en el UART de A.
- Placa B abajo a la izquierda, solo USB. Masa común en la línea central (−).

Genera esquema_protoboard_c_arriba.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_protoboard_c_arriba.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, VERDE, NARANJA, MORADO, GRIS = ("#c62828", "#212121", "#1565c0", "#2e7d32", "#ef6c00",
                                                   "#6a1b9a", "#8d8d8d")
COL_IZQ = {c: x for c, x in zip("ABCDE", range(3, 8))} | {c: x for c, x in zip("FGHIJ", range(9, 14))}
COL_DER = {c: x for c, x in zip("ABCDE", range(18, 23))} | {c: x for c, x in zip("FGHIJ", range(24, 29))}
RAIL = {"izq+": 0, "izq−": 1, "cen+": 15, "cen−": 16, "der+": 30, "der−": 31}
FILAS = 63

fig, ax = plt.subplots(figsize=(13, 15.5))
ax.set_xlim(-12, 42)
ax.set_ylim(-FILAS - 16, 12)
ax.set_aspect("equal")
ax.axis("off")


def y(fila):
    return -fila


# --- protoboard
ax.add_patch(FancyBboxPatch((-1.6, -FILAS - 1.2), 34.2, FILAS + 1.9, boxstyle="round,pad=0.3,rounding_size=0.8",
                            fc="#f4efe6", ec="#9e9e9e", lw=1.2, zorder=0))
for nombre, x in RAIL.items():
    color = ROJO if nombre.endswith("+") else AZUL
    ax.plot([x, x], [y(0.6), y(FILAS + 0.4)], color=color, lw=0.8, alpha=0.55, zorder=1)
    for f in range(1, FILAS + 1):
        ax.plot(x, y(f), "s", ms=2.2, color="#b9b2a5", zorder=2)
    ax.text(x, y(-0.4), nombre[-1], ha="center", va="bottom", fontsize=9, color=color, weight="bold")
for cols in (COL_IZQ, COL_DER):
    for c, x in cols.items():
        ax.text(x, y(-0.4), c, ha="center", va="bottom", fontsize=7.5, color="#555")
        for f in range(1, FILAS + 1):
            ax.plot(x, y(f), "s", ms=2.2, color="#b9b2a5", zorder=2)
for f in range(5, FILAS + 1, 5):
    ax.text(2.0, y(f), str(f), ha="right", va="center", fontsize=6.5, color="#777")
    ax.text(17.0, y(f), str(f), ha="right", va="center", fontsize=6.5, color="#777")
ax.text(16, 10.6, "Protoboard EIC-104-1 · C y A arriba, con sus J1 enfrentadas", ha="center", fontsize=13,
        weight="bold")
ax.text(8, 2.4, "bloque izquierdo", ha="center", fontsize=8.5, color="#555")
ax.text(23, 2.4, "bloque derecho", ha="center", fontsize=8.5, color="#555")


def placa(cols, col_izq, col_der, fila_ini, nombre, sub, color, usb_abajo=True):
    """ESP32-S3-DevKitC-1: 22 pines por lado entre fila_ini y fila_ini+21."""
    x0, x1 = cols[col_izq] - 0.7, cols[col_der] + 0.7
    y0, y1 = y(fila_ini - 1.2), y(fila_ini + 21 + 0.6)
    ax.add_patch(Rectangle((x0, y1), x1 - x0, y0 - y1, fc=color, ec="#37474f", lw=1.3, alpha=0.93, zorder=3))
    ax.text((x0 + x1) / 2, y(fila_ini + 8), nombre, ha="center", va="center", fontsize=14, weight="bold",
            color="white", zorder=6)
    ax.text((x0 + x1) / 2, y(fila_ini + 11.5), sub, ha="center", va="center", fontsize=8, color="white", zorder=6)
    for f in range(fila_ini, fila_ini + 22):
        for c in (col_izq, col_der):
            ax.plot(cols[c], y(f), "o", ms=3.2, color="#ffd54f", zorder=5)
    yu = y1 - 1.6 if usb_abajo else y0
    xs = [(x0 + 1.4, "USB"), (x1 - 3.4, "UART")] if usb_abajo else [(x1 - 3.4, "USB"), (x0 + 1.4, "UART")]
    for xu, t in xs:
        ax.add_patch(Rectangle((xu, yu), 2.2, 1.6, fc="#cfd8dc", ec="#455a64", lw=1, zorder=4))
        ax.text(xu + 1.1, yu + (-0.6 if usb_abajo else 2.2), t, ha="center", va="center", fontsize=6.5,
                color="#263238", zorder=6)
    return x0, x1, y0, y1, {t: xu for xu, t in xs}


def cable(puntos, color, lw=3.0, z=7):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=z)
    for px, py in (puntos[0], puntos[-1]):
        ax.plot(px, py, "o", ms=5.5, color=color, mec="white", mew=0.8, zorder=z + 1)


def rotulo(x, f, texto, ha="left", color="white", fondo="#00000066", size=7.5):
    ax.text(x, y(f), texto, ha=ha, va="center", fontsize=size, color=color, zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc=fondo, ec="none"))


def caja(x, y0, w, h, titulo, sub, color):
    ax.add_patch(FancyBboxPatch((x, y0), w, h, boxstyle="round,pad=0.2,rounding_size=0.5", fc=color,
                                ec="#5b6472", lw=1.2, alpha=0.97, zorder=6))
    ax.text(x + w / 2, y0 + h - 0.8, titulo, ha="center", va="top", fontsize=8.5, weight="bold", zorder=8)
    ax.text(x + w / 2, y0 + h - 2.2, sub, ha="center", va="top", fontsize=6.8, color="#5b6472", zorder=8)


# --- placas (fila del pin n de C girada: 25 − n; fila del pin m de A: 2 + m)
cx0, cx1, cy0, _, cusb = placa(COL_IZQ, "A", "I", 3, "C", "medidor (girada)\npines en A e I\nJ1 libre en col. J",
                               "#5e3a6e", usb_abajo=False)
ax0, ax1, _, ay1, ausb = placa(COL_DER, "B", "J", 3, "A", "contador 1 (medido)\npines en B y J\nJ1 libre en col. A",
                               "#2e4a6b")
_, bx1, _, by1, busb = placa(COL_IZQ, "A", "I", 42, "B", "contador 2\nsolo USB", "#546e7a")
xJ, xA = COL_IZQ["J"], COL_DER["A"]

# --- cables entre placas, junto a la línea central
cable([(xJ, y(21)), (xA, y(21))], MORADO)                                 # marca: A GPIO13 -> C GPIO4
rotulo(15.5, 22.55, "marca: GPIO13 (A) → GPIO4 (C)", ha="center", color=MORADO, fondo="#ffffffdd", size=7)
cable([(xJ, y(3)), (RAIL["cen−"], y(3))], NEGRO)                          # G de C (J1-22)
cable([(xA, y(24)), (RAIL["cen−"], y(24))], NEGRO)                        # G de A (J1-22)

rotulo(cx1 - 0.4, 24, "J1-1 · 3V3", ha="right")
rotulo(cx1 - 0.4, 21, "J1-4 · GPIO4", ha="right")
rotulo(cx1 - 0.4, 20, "J1-5 · GPIO5", ha="right")
rotulo(cx1 - 0.4, 19, "J1-6 · GPIO6", ha="right")
rotulo(cx1 - 0.4, 3, "J1-22 · G", ha="right")
rotulo(ax0 + 2.2, 21, "J1-19 · GPIO13")
rotulo(ax0 + 2.2, 24, "J1-22 · G")

# --- INA219 apoyado bajo C, con el cable easyC a C
caja(3.0, y(38.0), 9.0, 9.5, "INA219", "Soldered\nIN+ / IN−", "#f1f8e9")
cable([(11.5, y(28.5)), (xJ, y(24))], NARANJA, lw=2.2, z=8)               # VCC -> 3V3 de C
cable([(10.5, y(28.5)), (xJ - 0.05, y(20))], AZUL, lw=2.2, z=8)           # SDA -> GPIO5
cable([(9.5, y(28.5)), (xJ - 0.1, y(19))], VERDE, lw=2.2, z=8)            # SCL -> GPIO6
cable([(12.0, y(33.0)), (RAIL["cen−"], y(33))], NEGRO, lw=2.2, z=8)       # GND del INA -> línea central −
ax.text(-11.5, y(33.0), "cable easyC:\nVCC al 3V3 de C\n(fila 24), SDA a la\nfila 20, SCL a la 19\n(col. J), GND a la\n"
        "línea central −", fontsize=7.5, color="#37474f", va="center")

# --- adaptadores apoyados bajo A
ua = ausb["UART"] + 1.1
caja(ua - 5.6, y(32.4), 8.2, 5.4, "Adaptador 2", "macho → UART de A", "#fff3e0")
ax.plot([ua, ua], [ay1 - 1.6, y(27.0)], color=GRIS, lw=6, zorder=5)
caja(ua - 5.6, y(40.8), 8.2, 5.4, "Adaptador 1", "hembra ← ordenador", "#fff3e0")
for k, (t, col) in enumerate((("GND", NEGRO), ("D+", GRIS), ("D−", GRIS), ("A5", GRIS))):
    xx = ua - 4.6 + k * 2.1
    cable([(xx, y(32.6)), (xx, y(35.2))], col, lw=1.8, z=9)
    ax.text(xx + 0.2, y(33.9), t, rotation=90, ha="left", va="center", fontsize=6, zorder=10)
ax.annotate("", xy=(41.0, y(38.1)), xytext=(ua + 2.7, y(38.1)),
            arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3), zorder=9)
ax.text(34.0, y(39.6), "USB → ordenador", fontsize=8, color="#555")
cable([(ua - 5.6, y(29.5)), (12.0, y(30.5))], ROJO, lw=2.6, z=9)          # IN− -> VCC del adaptador 2
cable([(ua - 5.6, y(38.0)), (12.0, y(36.0))], ROJO, lw=2.6, z=9)          # VCC del adaptador 1 -> IN+
rotulo(17.4, 28.2, "IN− → VCC adapt. 2", ha="center", color=ROJO, fondo="#ffffffdd", size=7)
rotulo(17.4, 38.9, "VCC adapt. 1 → IN+", ha="center", color=ROJO, fondo="#ffffffdd", size=7)

# --- USB al ordenador: C por arriba, B por abajo
uc = cusb["UART"] + 1.1
ax.annotate("", xy=(uc, 8.6), xytext=(uc, cy0 + 1.6), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(uc + 0.8, 7.6, "UART de C → ordenador", fontsize=8, color="#555")
ub = busb["UART"] + 1.1
ax.annotate("", xy=(ub, -FILAS - 7.5), xytext=(ub, by1 - 1.6), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(ub + 0.8, -FILAS - 6.6, "UART de B → ordenador", fontsize=8, color="#555")
ax.text(25.0, y(52.0), "(libre)", ha="center", fontsize=9, color="#999")

# leyenda y notas
ley = [(MORADO, "marca de la ráfaga (A → C)"), (NEGRO, "GND (línea central −)"),
       (NARANJA, "3V3 de C al INA219"), (AZUL, "SDA (GPIO5)"), (VERDE, "SCL (GPIO6)"),
       (ROJO, "VBUS de la placa A, a través del INA219"), (GRIS, "USB / datos entre adaptadores")]
for k, (col, t) in enumerate(ley):
    yy = -FILAS - 10.0 - k * 0.95
    ax.plot([24.5, 26.5], [yy, yy], color=col, lw=3)
    ax.text(27.0, yy, t, va="center", fontsize=7.5)
ax.text(-8.0, -FILAS - 10.0, "Adaptadores e INA219 apoyados sobre la\nprotoboard con velcro o cinta de espuma.\n"
        "Un solo agujero libre por fila junto a\ncada ESP32: un cable por agujero.\n"
        "Comprobar en la placa qué línea central\nes + y cuál −.", fontsize=7.5, color="#37474f", va="top")

fig.savefig(CARPETA / "esquema_protoboard_c_arriba.png", dpi=150, bbox_inches="tight")
print("esquema_protoboard_c_arriba.png")
