"""Protocolo simétrico entre el servicio de renovación y cada custodio.

De la clave pre-compartida (PSK, 32 B) se derivan con HKDF-SHA-256 dos subclaves:
k_aut para los MAC de las peticiones (HMAC-SHA-256) y k_cif para cifrar las
participaciones (AES-256-GCM). No hay clave pública en ningún punto.

Relación con el resto: lo comparten los dos extremos del canal, el custodio (custodio.py) y el
cliente del servicio de renovación (cliente_custodio.py).
"""

import hmac
import os

from Crypto.Cipher import AES
from Crypto.Hash import HMAC, SHA256
from Crypto.Protocol.KDF import HKDF

ETIQUETA = b"TFM-CUSTODIA-v1"
OPERACIONES = ("obtener", "guardar", "confirmar", "descartar")


def derivar(psk):
    """(k_aut, k_cif) a partir de la PSK de un custodio."""
    k_aut = HKDF(psk, 32, salt=ETIQUETA, hashmod=SHA256, context=b"autenticacion")
    k_cif = HKDF(psk, 32, salt=ETIQUETA, hashmod=SHA256, context=b"cifrado")
    return k_aut, k_cif


def contexto(operacion, custodio, contador, version, rc, rs):
    """Datos que liga cada mensaje: operación, custodio, contador, versión y los dos retos."""
    if operacion not in OPERACIONES:
        raise ValueError(f"operación desconocida: {operacion}")
    return b"|".join([ETIQUETA, operacion.encode(), custodio.encode(), contador.encode(),
                      version.to_bytes(4, "big"), rc, rs])


def calcular_mac(k_aut, ctx, datos=b""):
    return HMAC.new(k_aut, ctx + datos, SHA256).digest()


def mac_valido(k_aut, ctx, mac, datos=b""):
    return hmac.compare_digest(calcular_mac(k_aut, ctx, datos), mac)


def cifrar(k_cif, claro, ctx):
    """nonce (12 B) ‖ texto cifrado ‖ etiqueta (16 B), con el contexto como dato autenticado."""
    nonce = os.urandom(12)
    c = AES.new(k_cif, AES.MODE_GCM, nonce=nonce)
    c.update(ctx)
    cifrado, etiqueta = c.encrypt_and_digest(claro)
    return nonce + cifrado + etiqueta


def descifrar(k_cif, mensaje, ctx):
    """Lanza ValueError si el mensaje no es auténtico para ese contexto."""
    nonce, cifrado, etiqueta = mensaje[:12], mensaje[12:-16], mensaje[-16:]
    c = AES.new(k_cif, AES.MODE_GCM, nonce=nonce)
    c.update(ctx)
    return c.decrypt_and_verify(cifrado, etiqueta)


def reto():
    return os.urandom(16)
