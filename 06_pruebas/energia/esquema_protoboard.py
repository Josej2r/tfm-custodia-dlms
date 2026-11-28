"""Plano de la protoboard EIC-104-1 con el montaje final de energía (propuesta del 19/11/2026).

Dos bloques de 63 filas (columnas A-J) y tres pares de líneas de alimentación continuas
(izquierda, centro y derecha). Placas con el USB hacia el borde inferior y el último pin en la fila 63:
- placa A en el bloque izquierdo, pines en las columnas A e I: J3 queda accesible por la columna J;
- placa C en el bloque derecho, pines en B y J: J1 queda accesible por la columna A;
- placa B arriba a la izquierda, girada (USB hacia arriba), sin cables.
Pines: A marca la ráfaga en GPIO21 (J3-18); C la recibe en GPIO12 (J1-18) y lee el INA219 por
GPIO13 (SDA, J1-19) y GPIO14 (SCL, J1-20). La línea central (−) es la masa común y la (+) lleva el 3V3 de C.

Genera esquema_protoboard.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_protoboard.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

CARPETA = Path(__file__).resolve().parent
ROJO, NEGRO, AZUL, VERDE, NARANJA, MORADO, GRIS = ("#c62828", "#212121", "#1565c0", "#2e7d32", "#ef6c00",
                                                   "#6a1b9a", "#8d8d8d")

# coordenadas: x en pasos de 0,1"; y = −fila
COL_IZQ = {c: x for c, x in zip("ABCDE", range(3, 8))} | {c: x for c, x in zip("FGHIJ", range(9, 14))}
COL_DER = {c: x for c, x in zip("ABCDE", range(18, 23))} | {c: x for c, x in zip("FGHIJ", range(24, 29))}
RAIL = {"izq+": 0, "izq−": 1, "cen+": 15, "cen−": 16, "der+": 30, "der−": 31}
FILAS = 63

fig, ax = plt.subplots(figsize=(13, 17))
ax.set_xlim(-6, 40)
ax.set_ylim(-FILAS - 31, 9)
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
ax.text(16, 7.6, "Protoboard EIC-104-1 · montaje final de la medida de energía", ha="center", fontsize=13,
        weight="bold")
ax.text(8, 3.4, "bloque izquierdo", ha="center", fontsize=9, color="#555")
ax.text(23, 3.4, "bloque derecho", ha="center", fontsize=9, color="#555")
ax.text(15.5, 3.4, "línea central", ha="center", fontsize=8, color="#555")


def placa(cols, col_izq, col_der, fila_ini, nombre, sub, color, usb_abajo=True):
    """ESP32-S3-DevKitC-1: 22 pines por lado entre fila_ini y fila_ini+21."""
    x0, x1 = cols[col_izq] - 0.7, cols[col_der] + 0.7
    y0, y1 = y(fila_ini - 1.2), y(fila_ini + 21 + 0.6)
    ax.add_patch(Rectangle((x0, y1), x1 - x0, y0 - y1, fc=color, ec="#37474f", lw=1.3, alpha=0.93, zorder=3))
    ax.text((x0 + x1) / 2, y(fila_ini + 7), nombre, ha="center", va="center", fontsize=14, weight="bold",
            color="white", zorder=6)
    ax.text((x0 + x1) / 2, y(fila_ini + 10), sub, ha="center", va="center", fontsize=8, color="white", zorder=6)
    for f in range(fila_ini, fila_ini + 22):
        for c in (col_izq, col_der):
            ax.plot(cols[c], y(f), "o", ms=3.2, color="#ffd54f", zorder=5)
    # conectores USB-C: «USB» (nativo, izquierda) y «UART» (derecha), en el extremo del USB
    yu = y1 - 1.6 if usb_abajo else y0
    xs = [(x0 + 1.4, "USB"), (x1 - 3.4, "UART")] if usb_abajo else [(x1 - 3.4, "USB"), (x0 + 1.4, "UART")]
    for xu, t in xs:
        ax.add_patch(Rectangle((xu, yu), 2.2, 1.6, fc="#cfd8dc", ec="#455a64", lw=1, zorder=4))
        ax.text(xu + 1.1, yu + (-0.6 if usb_abajo else 2.2), t, ha="center", va="center", fontsize=6.5,
                color="#263238", zorder=6)
    return x0, x1, y0, y1


def cable(puntos, color, lw=3.0, z=7):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=z)
    for px, py in (puntos[0], puntos[-1]):
        ax.plot(px, py, "o", ms=5.5, color=color, mec="white", mew=0.8, zorder=z + 1)


def etiqueta(x, f, texto, ha="left", color="#212121"):
    ax.text(x, y(f), texto, ha=ha, va="center", fontsize=7.5, color=color, zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))


# --- placas
placa(COL_IZQ, "A", "I", 3, "B", "contador 2 · solo USB\n(girada: USB arriba)", "#546e7a", usb_abajo=False)
ax0, ax1, _, ay1 = placa(COL_IZQ, "A", "I", 42, "A", "contador 1 (medido)\npines en A e I\nJ3 libre en col. J",
                         "#2e4a6b")
cx0, cx1, _, cy1 = placa(COL_DER, "B", "J", 42, "C", "medidor\npines en B y J\nJ1 libre en col. A", "#5e3a6e")

# --- cables en la protoboard
xJ, xA = COL_IZQ["J"], COL_DER["A"]
cable([(xJ, y(59)), (xA, y(59))], MORADO)                                   # marca: A GPIO21 -> C GPIO12
etiqueta(14.0, 57.6, "marca: GPIO21 (A, J3-18) → GPIO12 (C, J1-18)", ha="left", color=MORADO)
cable([(xJ, y(62)), (RAIL["cen−"], y(62))], NEGRO)                          # GND de A
cable([(xA, y(63)), (RAIL["cen−"], y(63))], NEGRO)                          # GND de C
cable([(xA, y(42)), (RAIL["cen+"], y(42))], NARANJA)                        # 3V3 de C a la línea +
etiqueta(19.6, 40.4, "3V3 de C (J1-1) → línea +", color=NARANJA)

# pines usados, rotulados
for f, t in ((59, "J3-18 · GPIO21"), (62, "J3-21 · G")):
    etiqueta(ax1 - 0.4, f, t, ha="right", color="white")
for f, t in ((42, "J1-1 · 3V3"), (59, "J1-18 · GPIO12"), (60, "J1-19 · GPIO13"), (61, "J1-20 · GPIO14"),
             (63, "J1-22 · G")):
    etiqueta(cx0 + 2.2, f, t, color="white")
for lab in ax.texts[-7:]:
    lab.get_bbox_patch().set_facecolor("#00000055")

# --- fuera de la protoboard: adaptadores USB-C e INA219
def caja(x, y0, w, h, titulo, sub, color):
    ax.add_patch(FancyBboxPatch((x, y0), w, h, boxstyle="round,pad=0.2,rounding_size=0.5", fc=color,
                                ec="#5b6472", lw=1.2, zorder=4))
    ax.text(x + w / 2, y0 + h - 0.9, titulo, ha="center", va="top", fontsize=9, weight="bold", zorder=6)
    ax.text(x + w / 2, y0 + h - 2.4, sub, ha="center", va="top", fontsize=7, color="#5b6472", zorder=6)


usb_a_x = ax1 - 3.4 + 1.1                                                   # «UART» de la placa A
caja(usb_a_x - 4.5, -FILAS - 9.5, 9, 5.5, "Adaptador 2", "macho → UART de A", "#fff3e0")
ax.plot([usb_a_x, usb_a_x], [ay1 - 1.6, -FILAS - 4.0], color=GRIS, lw=6, zorder=3)
caja(usb_a_x - 4.5, -FILAS - 19.5, 9, 5.5, "Adaptador 1", "hembra ← ordenador", "#fff3e0")
for k, (t, col) in enumerate((("GND", NEGRO), ("D+", GRIS), ("D−", GRIS), ("A5 (CC1)", GRIS))):
    xx = usb_a_x - 3.5 + k * 2.3
    cable([(xx, -FILAS - 9.5), (xx, -FILAS - 14.0)], col, lw=2.0)
    ax.text(xx + 0.25, -FILAS - 11.8, t, rotation=90, ha="left", va="center", fontsize=6.5, zorder=9)
ax.annotate("", xy=(usb_a_x, -FILAS - 25.5), xytext=(usb_a_x, -FILAS - 19.5),
            arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(usb_a_x + 0.8, -FILAS - 24.5, "USB → ordenador", fontsize=8, color="#555")

caja(18.0, -FILAS - 17.0, 9.5, 6.5, "INA219", "Soldered · IN+ / IN−", "#f1f8e9")
cable([(usb_a_x + 4.5, -FILAS - 17.0), (18.0, -FILAS - 15.0)], ROJO, lw=2.6)   # adaptador 1 VCC -> IN+
ax.text(14.2, -FILAS - 18.6, "VCC → IN+", fontsize=7.5, color=ROJO, zorder=9)
cable([(usb_a_x + 4.5, -FILAS - 7.0), (18.0, -FILAS - 12.0)], ROJO, lw=2.6)    # IN− -> adaptador 2 VCC
ax.text(16.9, -FILAS - 9.4, "IN− → VCC", fontsize=7.5, color=ROJO, zorder=9, ha="center", rotation=-38,
        bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.9))

# cable easyC del INA219 a la línea central y a C
xe = 20.0
cable([(xe, -FILAS - 10.5), (RAIL["cen+"], y(64.2)), (RAIL["cen+"], y(61.8))], NARANJA, lw=2.2)
cable([(xe + 0.8, -FILAS - 10.5), (RAIL["cen−"], y(64.8)), (RAIL["cen−"], y(60.8))], NEGRO, lw=2.2)
cable([(xe + 1.6, -FILAS - 10.5), (xA + 0.0, y(65.4)), (xA, y(60))], AZUL, lw=2.2)
cable([(xe + 2.4, -FILAS - 10.5), (xA + 1.0, y(66.0)), (xA + 1.0, y(63.6)), (xA, y(61))], VERDE, lw=2.2)
ax.text(28.5, -FILAS - 13.0, "cable easyC:\nVCC a la línea +,\nGND a la línea −,\nSDA a la fila 60\ny SCL a la 61 (col. A)",
        fontsize=7.5, color="#37474f", zorder=9, va="center")

# USB de C y de B al ordenador
usb_c_x = cx1 - 3.4 + 1.1
ax.annotate("", xy=(usb_c_x, -FILAS - 9.0), xytext=(usb_c_x, cy1 - 1.6),
            arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(usb_c_x + 0.8, -FILAS - 7.6, "UART de C\n→ ordenador", fontsize=8, color="#555")
usb_b_x = COL_IZQ["A"] - 0.7 + 1.4 + 1.1
ax.annotate("", xy=(usb_b_x, 6.2), xytext=(usb_b_x, y(0.8)), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(usb_b_x + 0.8, 5.4, "UART de B → ordenador", fontsize=8, color="#555")

# leyenda
ley = [(MORADO, "marca de la ráfaga (A → C)"), (NEGRO, "GND (línea central −)"),
       (NARANJA, "3V3 de C (línea central +)"), (AZUL, "SDA (GPIO13)"), (VERDE, "SCL (GPIO14)"),
       (ROJO, "VBUS de la placa A, a través del INA219"), (GRIS, "USB / datos entre adaptadores")]
for k, (col, t) in enumerate(ley):
    yy = -FILAS - 21.0 - k * 0.95
    ax.plot([27.5, 29.5], [yy, yy], color=col, lw=3)
    ax.text(30.0, yy, t, va="center", fontsize=7.5)
ax.text(-1.0, -FILAS - 28.0, "Un solo agujero libre por fila junto a cada ESP32:\nun cable por agujero.\n"
        "Comprobar los colores de la línea central\n(+ y −) en la propia placa.", fontsize=7.5, color="#37474f",
        va="top")

fig.savefig(CARPETA / "esquema_protoboard.png", dpi=150, bbox_inches="tight")
print("esquema_protoboard.png")
