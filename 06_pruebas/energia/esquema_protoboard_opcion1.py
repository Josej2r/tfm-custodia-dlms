"""Plano de la protoboard EIC-104-1, opción 1: todo encima de la protoboard (propuesta del 19/11/2026).

Placa A arriba a la izquierda con el USB hacia el hueco central: el adaptador 2 se enchufa en su UART y
los dos adaptadores quedan apoyados (con velcro) en ese hueco. Placa B abajo a la izquierda, solo USB.
Placa C abajo a la derecha y el INA219 apoyado encima de ella, con el cable easyC corto.
Pines: A marca la ráfaga en GPIO21 (J3-18) y su masa va por J3-21; C recibe la marca en GPIO4 (J1-4) y
lee el INA219 por GPIO5 (SDA, J1-5) y GPIO6 (SCL, J1-6). Masa común: línea central (−), unida con un puente
a la línea derecha (−), a la que va el GND del INA219. El VCC del INA219 va directo al 3V3 de C (J1-1).

Genera esquema_protoboard_opcion1.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_protoboard_opcion1.py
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
ax.set_xlim(-9, 41)
ax.set_ylim(-FILAS - 16, 9)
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
ax.text(16, 7.6, "Protoboard EIC-104-1 · opción 1: todo encima de la protoboard", ha="center", fontsize=13,
        weight="bold")
ax.text(8, 3.4, "bloque izquierdo", ha="center", fontsize=9, color="#555")
ax.text(23, 3.4, "bloque derecho", ha="center", fontsize=9, color="#555")
ax.text(15.5, 3.4, "línea central", ha="center", fontsize=8, color="#555")
ax.text(30.5, 3.4, "línea derecha", ha="center", fontsize=8, color="#555")


def placa(cols, col_izq, col_der, fila_ini, nombre, sub, color):
    """ESP32-S3-DevKitC-1 con el USB hacia abajo: 22 pines por lado entre fila_ini y fila_ini+21."""
    x0, x1 = cols[col_izq] - 0.7, cols[col_der] + 0.7
    y0, y1 = y(fila_ini - 1.2), y(fila_ini + 21 + 0.6)
    ax.add_patch(Rectangle((x0, y1), x1 - x0, y0 - y1, fc=color, ec="#37474f", lw=1.3, alpha=0.93, zorder=3))
    ax.text((x0 + x1) / 2, y(fila_ini + 6), nombre, ha="center", va="center", fontsize=14, weight="bold",
            color="white", zorder=6)
    ax.text((x0 + x1) / 2, y(fila_ini + 9.5), sub, ha="center", va="center", fontsize=8, color="white", zorder=6)
    for f in range(fila_ini, fila_ini + 22):
        for c in (col_izq, col_der):
            ax.plot(cols[c], y(f), "o", ms=3.2, color="#ffd54f", zorder=5)
    yu = y1 - 1.6
    for xu, t in ((x0 + 1.4, "USB"), (x1 - 3.4, "UART")):
        ax.add_patch(Rectangle((xu, yu), 2.2, 1.6, fc="#cfd8dc", ec="#455a64", lw=1, zorder=4))
        ax.text(xu + 1.1, yu - 0.6, t, ha="center", va="center", fontsize=6.5, color="#263238", zorder=6)
    return x0, x1, y0, y1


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


# --- placas
ax0, ax1, _, ay1 = placa(COL_IZQ, "A", "I", 1, "A", "contador 1 (medido)\npines en A e I\nJ3 libre en col. J",
                         "#2e4a6b")
_, bx1, _, by1 = placa(COL_IZQ, "A", "I", 42, "B", "contador 2\nsolo USB", "#546e7a")
cx0, cx1, _, cy1 = placa(COL_DER, "B", "J", 42, "C", "medidor\npines en B y J\nJ1 libre en col. A", "#5e3a6e")

xJ, xA = COL_IZQ["J"], COL_DER["A"]

# --- adaptadores, apoyados en el hueco central del bloque izquierdo
usb_a = ax1 - 3.4 + 1.1
caja(usb_a - 4.3, y(30.6), 8.2, 5.4, "Adaptador 2", "macho → UART de A", "#fff3e0")
ax.plot([usb_a, usb_a], [ay1 - 1.6, y(25.2)], color=GRIS, lw=6, zorder=5)
caja(usb_a - 4.3, y(39.0), 8.2, 5.4, "Adaptador 1", "hembra ← ordenador", "#fff3e0")
for k, (t, col) in enumerate((("GND", NEGRO), ("D+", GRIS), ("D−", GRIS), ("A5", GRIS))):
    xx = usb_a - 3.3 + k * 2.1
    cable([(xx, y(30.8)), (xx, y(33.4))], col, lw=1.8, z=9)
    ax.text(xx + 0.2, y(32.1), t, rotation=90, ha="left", va="center", fontsize=6, zorder=10)
ax.annotate("", xy=(-7.0, y(36.3)), xytext=(usb_a - 4.4, y(36.3)),
            arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3), zorder=9)
ax.text(-7.0, y(37.6), "USB → ordenador", fontsize=8, color="#555")

# --- INA219, apoyado encima de C
caja(19.0, y(38.0), 9.0, 9.5, "INA219", "Soldered\nIN+ / IN−", "#f1f8e9")
cable([(usb_a + 4.0, y(36.5)), (19.0, y(36.0))], ROJO, lw=2.6, z=9)      # adaptador 1 VCC -> IN+
cable([(usb_a + 4.0, y(28.0)), (19.0, y(31.0))], ROJO, lw=2.6, z=9)      # IN- -> adaptador 2 VCC
rotulo(23.5, 26.6, "IN− → VCC del adaptador 2", ha="center", color=ROJO, fondo="#ffffffdd", size=7)
rotulo(usb_a - 0.2, 40.2, "VCC del adaptador 1 → IN+", ha="center", color=ROJO, fondo="#ffffffdd", size=7)

# --- cables en la protoboard
cable([(xJ, y(18)), (xA, y(45))], MORADO)                                 # marca A -> C
rotulo(14.2, 16.6, "marca: GPIO21 (A, J3-18) → GPIO4 (C, J1-4)", ha="left", color=MORADO, fondo="#ffffffdd")
cable([(xJ, y(21)), (RAIL["cen−"], y(21))], NEGRO)                        # GND de A
cable([(xA, y(63)), (RAIL["cen−"], y(63))], NEGRO)                        # GND de C
cable([(RAIL["cen−"], y(1)), (RAIL["der−"], y(1))], NEGRO, lw=2.4)        # puente línea central − a línea derecha −
rotulo(23.5, 2.2, "puente: línea central − ↔ línea derecha −", ha="center", color=NEGRO, fondo="#ffffffdd", size=7)

# cable easyC: VCC al 3V3 de C, SDA y SCL a C, GND a la línea derecha −
cable([(20.0, y(38.0)), (xA, y(42))], NARANJA, lw=2.2, z=8)
cable([(21.0, y(38.0)), (xA, y(46))], AZUL, lw=2.2, z=8)
cable([(22.0, y(38.0)), (xA, y(47))], VERDE, lw=2.2, z=8)
cable([(28.0, y(34.0)), (RAIL["der−"], y(34))], NEGRO, lw=2.2, z=8)
ax.text(33.0, y(36.5), "cable easyC:\nVCC al 3V3 de C (fila 42),\nSDA a la fila 46,\nSCL a la 47 (col. A),\n"
        "GND a la línea derecha −", fontsize=7.5, color="#37474f", va="center", zorder=9)

# pines usados, rotulados
rotulo(ax1 - 0.4, 18, "J3-18 · GPIO21", ha="right")
rotulo(ax1 - 0.4, 21, "J3-21 · G", ha="right")
for f, t in ((42, "J1-1 · 3V3"), (45, "J1-4 · GPIO4"), (46, "J1-5 · GPIO5"), (47, "J1-6 · GPIO6"),
             (63, "J1-22 · G")):
    rotulo(cx0 + 2.2, f, t)

# USB de B y de C al ordenador
for xu, yb, t in ((bx1 - 3.4 + 1.1, by1, "UART de B → ordenador"), (cx1 - 3.4 + 1.1, cy1, "UART de C → ordenador")):
    ax.annotate("", xy=(xu, -FILAS - 7.5), xytext=(xu, yb - 1.6), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
    ax.text(xu + 0.8, -FILAS - 6.6, t, fontsize=8, color="#555")

# leyenda y notas
ley = [(MORADO, "marca de la ráfaga (A → C)"), (NEGRO, "GND (líneas − central y derecha)"),
       (NARANJA, "3V3 de C al INA219"), (AZUL, "SDA (GPIO5)"), (VERDE, "SCL (GPIO6)"),
       (ROJO, "VBUS de la placa A, a través del INA219"), (GRIS, "USB / datos entre adaptadores")]
for k, (col, t) in enumerate(ley):
    yy = -FILAS - 10.0 - k * 0.95
    ax.plot([24.5, 26.5], [yy, yy], color=col, lw=3)
    ax.text(27.0, yy, t, va="center", fontsize=7.5)
ax.text(-8.0, -FILAS - 10.0, "Adaptadores e INA219 apoyados sobre la\nprotoboard con velcro o cinta de espuma.\n"
        "Un solo agujero libre por fila junto a\ncada ESP32: un cable por agujero.\n"
        "Comprobar en la placa qué línea central\nes + y cuál −.", fontsize=7.5, color="#37474f", va="top")

fig.savefig(CARPETA / "esquema_protoboard_opcion1.png", dpi=150, bbox_inches="tight")
print("esquema_protoboard_opcion1.png")
