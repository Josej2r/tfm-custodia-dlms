"""Librería de pruebas del contador TFM (cliente DLMS/COSEM sobre gurux-dlms).

Reúne en un solo sitio la conexión con el contador (cliente público 16 o head-end 4
con HIGH_GMAC y Suite 0), las lecturas y acciones, y la gestión de las claves locales.
La usan la línea de comandos (`06_pruebas/tfm.py`), las pruebas de pytest y, más
adelante, las medidas y la interfaz gráfica.
"""

from .conexion import Contador, ErrorAcceso, IP_CONTADOR, PUERTO_DLMS
from .objetos import OBJETOS, buscar_objeto

__all__ = ["Contador", "ErrorAcceso", "IP_CONTADOR", "PUERTO_DLMS", "OBJETOS", "buscar_objeto"]
