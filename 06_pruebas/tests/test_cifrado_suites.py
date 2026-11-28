"""AES-GCM de gurux-dlms (cliente) con la Suite 0 y la Suite 2: no necesita la placa.

Comprueba que el cliente cifra una APDU igual que el AES-GCM de referencia de PyCryptodome, con
IV = system title || invocation counter y como datos autenticados el byte de control de seguridad
y la AK (dlms-greenbook8.3, pp. 175-176). Con la Suite 2 la clave es de 256 bits.
"""

import contextlib
import io
import secrets

import pytest
from Crypto.Cipher import AES
from gurux_dlms.AesGcmParameter import AesGcmParameter
from gurux_dlms.GXDLMSChippering import GXDLMSChippering
from gurux_dlms.enums import Security
from gurux_dlms.objects.enums import SecuritySuite

from contador import claves

SYSTEM_TITLE = bytes.fromhex("54464D0000000004")


@pytest.mark.parametrize("suite", (0, 2))
def test_gcm_de_gurux_igual_que_la_referencia(suite):
    tam = claves.TAM_CLAVE[suite]
    ek, ak, mensaje, ic = secrets.token_bytes(tam), secrets.token_bytes(tam), secrets.token_bytes(200), 12345
    p = AesGcmParameter(0x30, SYSTEM_TITLE, ek, ak)
    p.security = Security.AUTHENTICATION_ENCRYPTION
    p.securitySuite = SecuritySuite(suite)
    p.invocationCounter = ic
    with contextlib.redirect_stdout(io.StringIO()):
        apdu = bytes(GXDLMSChippering.encryptAesGcm(p, mensaje))
    control = 0x30 | suite
    referencia = AES.new(ek, AES.MODE_GCM, nonce=SYSTEM_TITLE + ic.to_bytes(4, "big"), mac_len=12)
    referencia.update(bytes([control]) + ak)
    cifrado, etiqueta = referencia.encrypt_and_digest(mensaje)
    # gurux-dlms antepone la etiqueta de la APDU y su longitud A-XDR (0x30 0x81 n).
    assert apdu[3:] == bytes([control]) + ic.to_bytes(4, "big") + cifrado + etiqueta
