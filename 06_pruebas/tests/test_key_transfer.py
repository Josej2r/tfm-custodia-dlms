"""Pruebas de key_transfer (método 2 de Security setup) con la Suite 0 (necesitan la placa).

Cada ejecución renueva de verdad las claves del contador; el archivo local
06_pruebas/claves/claves_local.json se actualiza y guarda las anteriores en el histórico.
Ver 04_firmware/notas_tecnicas/2026-10-31_clientes_y_system_title.md, sección 7.
"""

import json
import os

import pytest
from gurux_dlms import GXByteBuffer, GXDLMSExceptionResponse
from gurux_dlms.enums import DataType
from gurux_dlms.internal._GXCommon import _GXCommon
from gurux_dlms.objects import GXDLMSSecuritySetup
from gurux_dlms.secure import GXDLMSSecureClient

from contador import Contador, claves, placa
from contador.conexion import _silencio

OBJECT_CLASS_INCONSISTENT = 9
GUEK, GBEK, GAK, KEK = 0, 1, 2, 3


def _kek():
    """KEK vigente: del archivo de trabajo o, en modo custodia, de la copia de laboratorio."""
    return claves.cargar()["kek"] or claves.kek_laboratorio()


def _transferencia_a_mano(c, elementos):
    """Envía key_transfer con cada clave envuelta con la KEK que se indique: [(tipo, clave, kek)]."""
    bb = GXByteBuffer()
    bb.setUInt8(DataType.ARRAY)
    bb.setUInt8(len(elementos))
    for tipo, clave, kek in elementos:
        bb.setUInt8(DataType.STRUCTURE)
        bb.setUInt8(2)
        _GXCommon.setData(None, bb, DataType.ENUM, tipo)
        _GXCommon.setData(None, bb, DataType.OCTET_STRING, GXDLMSSecureClient.encrypt(kek, clave))
    with _silencio():
        peticion = c.dlms.method(GXDLMSSecuritySetup("0.0.43.0.2.255"), 2, bb.array(), DataType.ARRAY)
    return c.enviar(peticion).error


def _sigue_con_las_claves_locales():
    with Contador(4) as c:
        return c.leer("potencia") is not None


def test_renovar_ek_y_ak():
    anteriores = claves.cargar()
    with Contador(4) as c:
        c.key_transfer(claves.nuevas_aleatorias(("ek", "ak")), motivo="pytest EK+AK", kek=_kek())
        assert c.leer("potencia") is not None          # misma sesión, ya con las claves nuevas
    assert _sigue_con_las_claves_locales()
    # Las claves anteriores dejan de servir.
    c = Contador(4, claves=anteriores)
    with pytest.raises(GXDLMSExceptionResponse, match="Ciphering failed"):
        c.conectar()
    if c.medio is not None:
        c.medio.close()


@pytest.mark.skipif(claves.modo_custodia(), reason="en modo custodia la KEK la rota el servicio de renovación "
                    "(05_custodia/tests); rotarla aquí dejaría desfasados a los custodios")
def test_rotar_kek_y_usarla():
    with Contador(4) as c:
        c.key_transfer({"kek": os.urandom(16)}, motivo="pytest KEK")
    # Una EK envuelta con la KEK nueva solo se acepta si la KEK nueva está activa.
    with Contador(4) as c:
        c.key_transfer({"ek": os.urandom(16)}, motivo="pytest EK tras KEK")
    assert _sigue_con_las_claves_locales()


@pytest.mark.parametrize("caso", ["KEK errónea", "GBEK", "fallo a medias"])
def test_transferencias_rechazadas_no_cambian_las_claves(caso):
    kek = bytes(_kek())
    elementos = {
        "KEK errónea": [(GUEK, os.urandom(16), os.urandom(16))],
        "GBEK": [(GBEK, os.urandom(16), kek)],
        "fallo a medias": [(GUEK, os.urandom(16), kek), (GAK, os.urandom(16), os.urandom(16))],
    }[caso]
    with Contador(4) as c:
        assert _transferencia_a_mano(c, elementos) == OBJECT_CLASS_INCONSISTENT
    assert _sigue_con_las_claves_locales()


def test_publico_no_puede_hacer_key_transfer():
    with Contador(16) as c:
        with pytest.raises(GXDLMSExceptionResponse):
            _transferencia_a_mano(c, [(GUEK, os.urandom(16), os.urandom(16))])


@pytest.mark.reinicio
def test_claves_renovadas_sobreviven_al_reinicio():
    with Contador(4) as c:
        c.key_transfer(claves.nuevas_aleatorias(("ek", "ak")), motivo="pytest reinicio", kek=_kek())
    placa.reiniciar()
    assert _sigue_con_las_claves_locales()
    assert "pendientes" not in json.loads(claves.ARCHIVO.read_text(encoding="utf-8"))
