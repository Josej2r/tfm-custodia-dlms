"""Reparto de la KEK con Shamir K-de-N y verificación con un valor de comprobación.

PyCryptodome reparte secretos de 16 B (Shamir en GF(2^128)). La KEK de la Suite 0 tiene 16 B y
se reparte directamente. La de la Suite 2 tiene 32 B: se divide en dos bloques de 16 B y cada uno
se reparte con un polinomio propio; la participación de cada custodio es la concatenación de sus
dos participaciones, con el mismo índice. Con K − 1 participaciones no se obtiene información de
ningún bloque, así que tampoco de la KEK: la seguridad del esquema no cambia y sigue sin depender
de ningún problema computacional (shamir1979).

PyCryptodome no detecta participaciones alteradas: la reconstrucción se verifica con
vc = HMAC-SHA-256(KEK, "TFM-VC" ‖ contador ‖ versión), y si no coincide se prueban otras
combinaciones de K participaciones.

Relación con el resto: no usa la red. Lo usan el servicio de renovación (renovacion.py) para
repartir, reconstruir y borrar la KEK, y los scripts medir_e4.py y escenario11_cadena_claves.py.
"""

import hmac
from itertools import combinations

from Crypto.Hash import HMAC, SHA256
from Crypto.Protocol.SecretSharing import Shamir

BLOQUE = 16                     # bytes que reparte cada Shamir de PyCryptodome
TAMANOS_KEK = (16, 32)          # Suite 0 (AES-128) y Suite 2 (AES-256)


def repartir(kek, k, n):
    """Divide la KEK (16 o 32 B) en n participaciones [(índice, bytes)]; bastan k para reconstruirla."""
    if len(kek) not in TAMANOS_KEK:
        raise ValueError("la KEK debe tener 16 B (Suite 0) o 32 B (Suite 2)")
    if not 2 <= k <= n:
        raise ValueError("debe cumplirse 2 ≤ K ≤ N")
    kek = bytes(kek)
    bloques = [Shamir.split(k, n, kek[i:i + BLOQUE]) for i in range(0, len(kek), BLOQUE)]
    # Shamir.split devuelve las participaciones en el orden de los índices 1..n en cada bloque.
    return [(bloques[0][j][0], b"".join(b[j][1] for b in bloques)) for j in range(n)]


def valor_comprobacion(kek, contador, version):
    """Valor público que permite comprobar una KEK reconstruida sin revelarla."""
    return HMAC.new(bytes(kek), b"TFM-VC" + contador.encode() + version.to_bytes(4, "big"), SHA256).digest()


def reconstruir(participaciones):
    """KEK a partir de K participaciones, en un bytearray para poder sobrescribirla después."""
    participaciones = list(participaciones)
    largo = len(participaciones[0][1])
    if largo % BLOQUE or any(len(p) != largo for _, p in participaciones):
        raise ValueError("participaciones de longitudes distintas o no múltiplo de 16 B")
    kek = bytearray()
    for i in range(0, largo, BLOQUE):
        kek += Shamir.combine([(indice, bytes(parte[i:i + BLOQUE])) for indice, parte in participaciones])
    return kek


def borrar(kek):
    """Sobrescribe la KEK en memoria (no garantiza que no queden copias internas: ver README)."""
    for i in range(len(kek)):
        kek[i] = 0


def reconstruir_verificada(participaciones, k, vc, contador, version):
    """Reconstruye y verifica la KEK probando combinaciones de k participaciones.

    Devuelve (kek, índices usados, índices sospechosos). Un índice es sospechoso si no
    aparece en ninguna combinación válida (su participación es falsa o está dañada).
    Lanza ValueError si ninguna combinación produce la KEK correcta.
    """
    validas = []
    resultado = None
    for combinacion in combinations(participaciones, k):
        kek = reconstruir(combinacion)
        if hmac.compare_digest(valor_comprobacion(kek, contador, version), vc):
            validas.append({i for i, _ in combinacion})
            if resultado is None:
                resultado = (kek, sorted(i for i, _ in combinacion))
                continue                  # se conserva; las demás copias válidas se borran
        borrar(kek)
    if resultado is None:
        raise ValueError("ninguna combinación de participaciones reconstruye la KEK correcta")
    usados = set().union(*validas)
    sospechosos = sorted(i for i, _ in participaciones if i not in usados)
    return resultado[0], resultado[1], sospechosos
