"""Plano del montaje real en la protoboard EIC-104-1 (colocación del 28/11/2026), visto desde el puesto de trabajo.

La protoboard está girada: los bornes quedan abajo y la fila 63 arriba. Colocación:
- placa C arriba a la izquierda, girada (USB hacia el borde de arriba): pin n en la fila 41 + n; su tira J1 mira
  a la línea central y queda libre la columna junto a ella;
- placa A arriba a la derecha, sin girar (USB hacia el centro de la placa): pin n en la fila 64 − n; su tira J1
  mira a la línea central y queda libre la columna junto a ella;
- placa B bajo C, en el bloque izquierdo, como A (USB hacia los bornes), solo con su USB; el cable easyC sube
  por el hueco central, a su lado, sin pasar sobre su antena;
- adaptador 2 bajo A (sobre espuma), con el macho en el UART de A; INA219 de Soldered debajo, en el bloque
  derecho, girado 90°: bornera hacia fuera (IN− arriba, IN+ abajo), pines sin soldar a la izquierda y el
  cable easyC en el conector de abajo; no va pinchado, se fija con masilla o velcro; adaptador 1 abajo, en el
  bloque derecho, con la hembra hacia los bornes.
Colocación del 28/11/2026, comprobada con la foto 01_memoria/figuras/foto_montaje_2026-11-28.jpg. Las placas
se separaron porque el mazo de cables de datos sobre la antena de B le hacía perder la Wi-Fi.
Pines: marca de la ráfaga GPIO7 de A (J1-7) → GPIO10 de C (J1-16), las dos en la fila 57 (cableado y
firmware del 25/11/2026); el cable easyC del INA219
(colores reales: negro GND, rojo VCC, azul SDA, amarillo SCL) va al 3V3 de C (J1-1), a GPIO5 (J1-5), a
GPIO6 (J1-6) y a la línea central −; masas de A y C también a la línea central −. Los extremos del cable
easyC son Dupont hembra: se pincha antes un pin macho en la protoboard.
Los cables de VBUS son Dupont macho-hembra cortados a medida y pelados en el extremo de la bornera. En el plano
los cables van por caminos rectos (solo tramos horizontales y verticales).

Genera esquema_protoboard_montaje.png en esta carpeta:
    .venv\\Scripts\\python 06_pruebas\\energia\\esquema_protoboard_montaje.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

CARPETA = Path(__file__).resolve().parent
# Cable easyC del INA219 con sus colores reales: negro GND, rojo VCC, azul SDA, amarillo SCL.
ROJO, NEGRO, AZUL, AMARILLO, NARANJA, MORADO, GRIS = ("#d32f2f", "#212121", "#1565c0", "#f9c000", "#ef6c00",
                                                      "#6a1b9a", "#8d8d8d")
VBUS = NARANJA                                       # cables de VBUS: Dupont cortado (color libre)
IZQ = list(range(3, 8)) + list(range(9, 14))        # bloque izquierdo, de fuera hacia el centro
DER = list(range(18, 23)) + list(range(24, 29))      # bloque derecho, del centro hacia fuera
CEN_MAS, CEN_MENOS = 15, 16
RAILS = (0, 1, CEN_MAS, CEN_MENOS, 30, 31)
FILAS = 63

fig, ax = plt.subplots(figsize=(13, 15.5))
ax.set_xlim(-12, 44)
ax.set_ylim(-9, FILAS + 10)
ax.set_aspect("equal")
ax.axis("off")

ax.add_patch(FancyBboxPatch((-1.6, 0.0), 34.2, FILAS + 1.4, boxstyle="round,pad=0.3,rounding_size=0.8",
                            fc="#f4efe6", ec="#9e9e9e", lw=1.2, zorder=0))
for x in RAILS:
    color = ROJO if x in (0, CEN_MAS, 30) else AZUL
    ax.plot([x, x], [0.6, FILAS + 0.4], color=color, lw=0.8, alpha=0.55, zorder=1)
for x in list(RAILS) + IZQ + DER:
    for f in range(1, FILAS + 1):
        ax.plot(x, f, "s", ms=2.2, color="#b9b2a5", zorder=2)
for f in range(5, FILAS + 1, 5):
    ax.text(2.0, f, str(f), ha="right", va="center", fontsize=6.5, color="#777")
    ax.text(17.0, f, str(f), ha="right", va="center", fontsize=6.5, color="#777")
ax.text(16, FILAS + 8.6, "Montaje en la protoboard EIC-104-1 (como lo ves: bornes abajo)", ha="center",
        fontsize=13, weight="bold")
ax.text(15.5, FILAS + 4.0, "línea central\n+   −", ha="center", fontsize=7.5, color="#555")
ax.text(7, -2.2, "bornes Va · Vb · GND", ha="center", fontsize=9, color="#555")


def placa(xs_pines, fila_sup, nombre, sub, color, usb_arriba=False):
    """ESP32-S3-DevKitC-1 con 22 pines por tira entre fila_sup − 21 y fila_sup."""
    x0, x1 = min(xs_pines) - 0.7, max(xs_pines) + 0.7
    ytop, ybot = fila_sup + 0.6, fila_sup - 21 - 0.6
    ax.add_patch(Rectangle((x0, ybot), x1 - x0, ytop - ybot, fc=color, ec="#37474f", lw=1.3, alpha=0.93, zorder=3))
    ax.text((x0 + x1) / 2, fila_sup - 7, nombre, ha="center", va="center", fontsize=14, weight="bold",
            color="white", zorder=6)
    ax.text((x0 + x1) / 2, fila_sup - 10.5, sub, ha="center", va="center", fontsize=8, color="white", zorder=6)
    for f in range(fila_sup - 21, fila_sup + 1):
        for x in xs_pines:
            ax.plot(x, f, "o", ms=3.2, color="#ffd54f", zorder=5)
    usb = {}
    pos = ((x0 + 1.4, "UART"), (x1 - 3.4, "USB")) if usb_arriba else ((x0 + 1.4, "USB"), (x1 - 3.4, "UART"))
    for xu, t in pos:
        yb = ytop if usb_arriba else ybot - 1.6
        ax.add_patch(Rectangle((xu, yb), 2.2, 1.6, fc="#cfd8dc", ec="#455a64", lw=1, zorder=4))
        ax.text(xu + 1.1, yb + (2.2 if usb_arriba else -0.6), t, ha="center", va="center", fontsize=6.5,
                color="#263238", zorder=6)
        usb[t] = (xu + 1.1, yb + (1.6 if usb_arriba else 0.0))
    return x0, x1, ybot, usb


def cable(puntos, color, lw=3.0, z=7):
    xs, ys = zip(*puntos)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=z)
    for px, py in (puntos[0], puntos[-1]):
        ax.plot(px, py, "o", ms=5.5, color=color, mec="white", mew=0.8, zorder=z + 1)


def rotulo(x, f, texto, ha="left", color="white", fondo="#00000066", size=7.5):
    ax.text(x, f, texto, ha=ha, va="center", fontsize=size, color=color, zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc=fondo, ec="none"))


def caja(x, y0, w, h, titulo, sub, color):
    ax.add_patch(FancyBboxPatch((x, y0), w, h, boxstyle="round,pad=0.2,rounding_size=0.5", fc=color,
                                ec="#5b6472", lw=1.2, alpha=0.97, zorder=6))
    ax.text(x + w / 2, y0 + h - 0.8, titulo, ha="center", va="top", fontsize=8.5, weight="bold", zorder=8)
    ax.text(x + w / 2, y0 + h - 2.2, sub, ha="center", va="top", fontsize=6.8, color="#5b6472", zorder=8)


def fila_c(n):
    return 41 + n          # C girada: pin 1 abajo


def fila_a(n):
    return 64 - n          # A sin girar: pin 1 arriba


# --- placas
xc_lib, xa_lib = IZQ[9], DER[0]                      # columnas libres, las dos junto a la línea central
c0, c1, c_bot, c_usb = placa((IZQ[0], IZQ[8]), 63, "C", "medidor (girada)\nJ1 hacia el centro", "#5e3a6e",
                             usb_arriba=True)
a0, a1, a_bot, a_usb = placa((DER[1], DER[9]), 63, "A", "contador 1 (medido)\nJ1 hacia el centro", "#2e4a6b")
b0, b1, b_bot, b_usb = placa((IZQ[0], IZQ[8]), 38, "B", "contador 2\nsolo USB", "#546e7a")   # bajo C, como A

# --- marca y masas, por la línea central
assert fila_c(16) == fila_a(7) == 57                                             # recto, en la fila 57
cable([(xc_lib, fila_c(16)), (xa_lib, fila_a(7))], MORADO)                       # GPIO7 A -> GPIO10 C
rotulo(15.5, fila_c(16) + 1.5, "marca: GPIO7 (A) → GPIO10 (C)", ha="center", color=MORADO, fondo="#ffffffdd",
       size=7)
cable([(xc_lib, fila_c(22)), (CEN_MENOS, fila_c(22))], NEGRO)                    # G de C (J1-22) -> −
cable([(xa_lib, fila_a(22)), (CEN_MENOS, fila_a(22))], NEGRO)                    # G de A (J1-22) -> −

for n, t in ((1, "3V3 · J1-1"), (5, "5 · J1-5"), (6, "6 · J1-6"), (16, "10 · J1-16"), (22, "G · J1-22")):
    rotulo(c1 - 0.4, fila_c(n), t, ha="right")
rotulo(a0 + 2.2, fila_a(7), "J1-7 · 7")
rotulo(a0 + 2.2, fila_a(22), "J1-22 · G")

# --- INA219 bajo C (cable easyC al llegar el módulo de Soldered)
def pin(x, yy, texto, ha="left", va="center", rot=0, fuera=False):
    """Nombre del pin de un módulo en el punto donde llega el cable."""
    ax.text(x, yy, texto, ha=ha, va=va, rotation=rot, fontsize=6.3, weight="bold", color="#263238", zorder=11,
            bbox=dict(boxstyle="round,pad=0.1", fc="white" if fuera else "#ffffffaa", ec="none"))


# Módulo de Soldered (≈ 23 × 28 mm) en el bloque derecho, entre los dos adaptadores, girado 90° como en la foto del
# 28/11/2026: bornera a la derecha, hacia fuera (IN− arriba, IN+ abajo), pines sin soldar a la izquierda y
# conectores easyC arriba y abajo; el cable easyC va en el de abajo.
M_X0, M_X1, M_Y0, M_Y1 = 18.0, 28.3, 15.5, 24.5
ax.add_patch(FancyBboxPatch((M_X0, M_Y0), M_X1 - M_X0, M_Y1 - M_Y0, boxstyle="round,pad=0.1,rounding_size=0.6",
                            fc="#6b3fa0", ec="#3d2260", lw=1.3, zorder=6))
ax.text(23.6, 21.0, "INA219\nSoldered", ha="center", va="center", fontsize=7, weight="bold", color="white", zorder=8)
ax.text(23.6, 18.9, "R100\n0x40", ha="center", va="center", fontsize=5.8, color="#e8dcf5", zorder=8)
ax.add_patch(Rectangle((25.6, 16.3), 2.7, 7.4, fc="#bdbdbd", ec="#616161", lw=1.0, zorder=7))
ax.plot([25.6, 28.3], [20.0, 20.0], color="#616161", lw=0.8, zorder=8)
IN_MAS, IN_MENOS = (28.3, 18.0), (28.3, 22.0)
for (xb, yb), t in ((IN_MAS, "IN+"), (IN_MENOS, "IN−")):
    ax.add_patch(plt.Circle((27.6, yb), 0.5, fc="#757575", ec="#424242", lw=0.8, zorder=8))
    ax.text(26.4, yb, t, ha="center", va="center", fontsize=6.0, weight="bold", color="#263238", rotation=90,
            zorder=9)
for k, t in enumerate(("SCL", "SDA", "VCC", "GND")):
    yp = 23.4 - k * 1.5
    ax.plot(18.8, yp, "o", ms=4.0, mfc="#e0c068", mec="#8a6d1f", zorder=8)
    ax.text(19.5, yp, t, ha="left", va="center", fontsize=5.0, color="white", zorder=8)
for ye in (M_Y1 - 0.6, M_Y0 - 0.6):
    ax.add_patch(Rectangle((17.9, ye), 1.6, 1.2, fc="#fafafa", ec="#757575", lw=0.9, zorder=8))

# Cable easyC: sale del conector de abajo, baja hasta el borde de los bornes, va a la izquierda y sube por el hueco
# central, junto a la placa B pero no sobre su antena, hasta C. Caminos rectos y sin cruces: el negro va directo a
# la línea central −; de los otros tres, el que sale más a la derecha baja más y sube por el carril más cercano a C.
for x_sal, y_baja, destino, col in (
        (18.2, None, None, NEGRO),                            # GND -> línea central −
        (18.5, 2.6, (14.25, fila_c(6)), AMARILLO),            # SCL -> GPIO6 (fila 47)
        (18.8, 2.0, (13.85, fila_c(5)), AZUL),                # SDA -> GPIO5 (fila 46)
        (19.1, 1.4, (13.45, fila_c(1)), ROJO)):               # VCC <- 3V3 de C (fila 42)
    if destino is None:
        tramo = [(x_sal, M_Y0 - 0.6), (x_sal, 14.3), (CEN_MENOS, 14.3)]
    else:
        carril, fila = destino
        tramo = [(x_sal, M_Y0 - 0.6), (x_sal, y_baja), (carril, y_baja), (carril, fila), (xc_lib, fila)]
    cable(tramo, col, lw=2.0, z=8)
ax.text(-11.5, 33.0, "INA219 (Soldered):\ncable easyC →\n negro GND: línea\n  central −\n rojo VCC: 3V3 de C\n"
        "  (fila 42)\n azul SDA: fila 46\n  (GPIO5)\n amarillo SCL: fila 47\n  (GPIO6)\nBaja por el hueco\ncentral, sin pasar\n"
        "sobre la antena de B.\nLos extremos son\nhembra: pinchar antes\nun pin macho.", fontsize=7.5, color="#37474f",
        va="center")

# --- adaptadores
ua, ya = a_usb["UART"]
caja(ua - 6.0, 30.5, 8.2, 6.0, "Adaptador 2", "sobre la espuma\nmacho → UART de A", "#fff3e0")
ax.plot([ua, ua], [ya, 36.5], color=GRIS, lw=6, zorder=5)
# adaptador 1 abajo, en el bloque derecho: hembra hacia los bornes (cable del ordenador), macho libre
A1_X0, A1_X1, A1_Y0, A1_Y1 = 19.4, 27.8, 3.0, 13.0
caja(A1_X0, A1_Y0, A1_X1 - A1_X0, A1_Y1 - A1_Y0, "", "", "#fff3e0")
ax.text(23.2, 8.6, "Adaptador 1", ha="center", va="center", fontsize=8.5, weight="bold", zorder=8)
ax.text(23.2, 6.5, "hembra ← ordenador\n(el macho queda libre)", ha="center", va="center", fontsize=6.8,
        color="#5b6472", zorder=8)
ax.annotate("", xy=(23.6, -6.0), xytext=(23.6, A1_Y0), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(24.4, -5.4, "USB → ordenador", fontsize=8, color="#555")
# GND entre adaptadores: cable negro recto, por encima del INA219
cable([(ua - 5.0, 30.5), (ua - 5.0, A1_Y1)], NEGRO, lw=1.8, z=10)
pin(ua - 5.0, 29.9, "GND", ha="center", va="top", rot=90, fuera=True)
pin(ua - 5.0, A1_Y1 - 0.4, "GND", ha="center", va="top", rot=90, fuera=True)
# D+, D− y A5: bajan por la derecha del adaptador 2 y del INA219 hasta el adaptador 1 (cruzan los dos cables de
# VBUS, como en el montaje). El de más a la izquierda arriba va por el carril interior.
for k, t in enumerate(("D+", "D−", "A5")):
    xs, xd = ua - 5.0 + (k + 1) * 2.1, 24.2 + k * 1.2
    y_alta, carril, y_baja = 27.6 + k * 0.5, 29.0 + k * 0.4, 15.0 - k * 0.5
    cable([(xs, 30.5), (xs, y_alta), (carril, y_alta), (carril, y_baja), (xd, y_baja), (xd, A1_Y1)], GRIS,
          lw=1.8, z=10)
    pin(xs, 29.9, t, ha="center", va="top", rot=90, fuera=True)
    pin(xd, A1_Y1 - 0.4, t, ha="center", va="top", rot=90, fuera=True)
# VBUS: los dos cables salen de la bornera hacia fuera y dan la vuelta por el borde derecho
cable([IN_MAS, (31.6, IN_MAS[1]), (31.6, 9.5), (A1_X1, 9.5)], VBUS, lw=2.6, z=9)            # adaptador 1 -> IN+
cable([IN_MENOS, (32.2, IN_MENOS[1]), (32.2, 33.5), (ua + 2.2, 33.5)], VBUS, lw=2.6, z=9)   # IN− -> adaptador 2
pin(ua + 1.9, 33.5, "VCC", ha="right")
pin(A1_X1 - 0.3, 9.5, "VCC", ha="right")
rotulo(35.5, 27.5, "IN− → VCC\nadapt. 2", ha="center", color=VBUS, fondo="#ffffffdd", size=7)
rotulo(35.5, 7.0, "VCC adapt. 1\n→ IN+", ha="center", color=VBUS, fondo="#ffffffdd", size=7)

# --- USB de C (arriba) y de B (abajo) al ordenador
uc, yc = c_usb["UART"]
ax.annotate("", xy=(uc, FILAS + 6.8), xytext=(uc, yc), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(uc + 0.8, FILAS + 6.0, "UART de C → ordenador", fontsize=8, color="#555")
ub, yb = b_usb["UART"]
ax.annotate("", xy=(ub, -6.0), xytext=(ub, yb), arrowprops=dict(arrowstyle="-|>", color=GRIS, lw=3))
ax.text(ub + 0.8, -5.4, "UART de B → ordenador", fontsize=8, color="#555")

# --- leyenda y notas
ley = [(MORADO, "marca de la ráfaga (GPIO7 de A → GPIO10 de C)"), (NEGRO, "GND (línea central −)"),
       (ROJO, "VCC del INA219 ← 3V3 de C (easyC)"), (AZUL, "SDA (GPIO5, easyC)"), (AMARILLO, "SCL (GPIO6, easyC)"),
       (VBUS, "VBUS de la placa A, a través del INA219"), (GRIS, "USB / datos entre adaptadores")]
for k, (col, t) in enumerate(ley):
    yy = 20.0 - k * 1.0
    ax.plot([33.2, 35.2], [yy, yy], color=col, lw=3)
    ax.text(35.7, yy, t, va="center", fontsize=7.5)
ax.text(-11.5, 60.0, "Filas: la 63 arriba y la 1\njunto a los bornes.\n"
        "C (girada): pin n en\nla fila 41 + n.\nA (sin girar): pin n en\nla fila 64 − n.\n\n"
        "En las dos placas queda\nlibre la columna junto a\nla línea central (J1).\n\n"
        "Comprobar en la placa\nqué línea es + y cuál −.", fontsize=7.5, color="#37474f", va="top")

fig.savefig(CARPETA / "esquema_protoboard_montaje.png", dpi=150, bbox_inches="tight")
print("esquema_protoboard_montaje.png")
