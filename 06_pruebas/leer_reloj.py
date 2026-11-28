r"""Prueba mínima del contador: lee el reloj con el cliente público y, si hay claves, con el cliente 4.

Sirve para comprobar que el entorno Python y el contador funcionan antes de empezar
una sesión de trabajo o de medidas. Las demás operaciones están en tfm.py.

Uso (con el entorno del proyecto):
    .venv\Scripts\python 06_pruebas\leer_reloj.py
"""

from contador import Contador
from contador import claves

with Contador(16) as c:
    print("Cliente 16 (público, sin cifrar):", c.leer("reloj"))
if claves.ARCHIVO.exists():
    with Contador(4) as c:
        print("Cliente 4 (Suite 0, HIGH_GMAC):  ", c.leer("reloj"))
else:
    print("Sin claves locales: no se prueba el cliente 4 («tfm.py claves generar»).")
