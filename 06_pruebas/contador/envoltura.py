"""Envoltura de claves AES (RFC 3394), la que usa key_transfer en las suites 0, 1 y 2.

gurux-dlms solo envuelve con una KEK de 16 B (GXDLMSSecureClient.encrypt lanza ValueError con
otra longitud), y la Suite 2 envuelve claves de 256 bits con una KEK de 256 bits
(iec62056-6-2, p. 107). Por eso se implementa aquí sobre el AES de PyCryptodome; los vectores
del RFC 3394 están en tests/test_envoltura.py.

Relación con el resto: la usa conexion.py (Contador.envolver) para preparar el parámetro de
key_transfer, también desde el servicio de renovación de 05_custodia; el contador desenvuelve
con la copia parcheada de Gurux (04_firmware/components/gurux_dlms/ciphering_tfm.c).
"""

from Crypto.Cipher import AES

IV_ENVOLTURA = bytes([0xA6] * 8)   # valor inicial por defecto del RFC 3394 (apdo. 2.2.3.1)


def envolver(kek, clave):
    """Envuelve una clave de 16 o 32 B con una KEK de 16 o 32 B; devuelve 8 B más que la clave."""
    if len(kek) not in (16, 32) or len(clave) not in (16, 32):
        raise ValueError("la KEK y la clave deben tener 16 o 32 B")
    aes = AES.new(bytes(kek), AES.MODE_ECB)
    n = len(clave) // 8
    a = IV_ENVOLTURA
    r = [clave[8 * i:8 * i + 8] for i in range(n)]
    for j in range(6):
        for i in range(n):
            b = aes.encrypt(a + r[i])
            t = n * j + i + 1
            a = (int.from_bytes(b[:8], "big") ^ t).to_bytes(8, "big")
            r[i] = b[8:]
    return a + b"".join(r)


def desenvolver(kek, envuelta):
    """Inverso de envolver(); lanza ValueError si la comprobación de integridad falla."""
    if len(kek) not in (16, 32) or len(envuelta) not in (24, 40):
        raise ValueError("la KEK debe tener 16 o 32 B y la envoltura 24 o 40 B")
    aes = AES.new(bytes(kek), AES.MODE_ECB)
    n = len(envuelta) // 8 - 1
    a = envuelta[:8]
    r = [envuelta[8 * (i + 1):8 * (i + 2)] for i in range(n)]
    for j in range(5, -1, -1):
        for i in range(n - 1, -1, -1):
            t = n * j + i + 1
            b = aes.decrypt((int.from_bytes(a, "big") ^ t).to_bytes(8, "big") + r[i])
            a, r[i] = b[:8], b[8:]
    if a != IV_ENVOLTURA:
        raise ValueError("envoltura alterada o KEK incorrecta")
    return b"".join(r)
