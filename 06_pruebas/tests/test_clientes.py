"""Pruebas de los clientes y permisos del contador (necesitan la placa conectada a la red).

Comprueban las decisiones de 04_firmware/notas_tecnicas/2026-10-31_clientes_y_system_title.md:
cliente público con lista reducida y solo lectura, cliente 4 con Suite 0 y acceso completo,
y los códigos de error acordados.

Uso: .venv\\Scripts\\python -m pytest 06_pruebas\\tests -v
"""

import os

import pytest
from gurux_dlms import GXDLMSExceptionResponse

from contador import Contador, ErrorAcceso
from contador import claves as claves_locales
from contador import placa

OBJETOS_PUBLICOS = {"0.0.40.0.0.255", "0.0.40.0.1.255", "0.0.42.0.0.255",
                    "0.0.41.0.0.255", "0.0.43.1.0.255", "0.0.1.0.0.255"}
READ_WRITE_DENIED = 3
OBJECT_UNDEFINED = 4


# ------------------------------------------------------------- cliente público
def test_publico_ve_solo_su_lista():
    with Contador(16) as c:
        assert {ln for _, ln in c.objetos_visibles()} == OBJETOS_PUBLICOS


@pytest.mark.parametrize("objeto", ["ldn", "sap", "ic", "reloj"])
def test_publico_lee_sus_objetos(objeto):
    with Contador(16) as c:
        assert c.leer(objeto) is not None


@pytest.mark.parametrize("objeto", ["potencia", "curva", "eventos", "asociacion-headend", "security-setup"])
def test_publico_no_lee_el_resto(objeto):
    with Contador(16) as c:
        with pytest.raises(ErrorAcceso) as error:
            c.leer(objeto)
        assert error.value.codigo == READ_WRITE_DENIED


def test_atributo_inexistente_es_object_undefined():
    with Contador(16) as c:
        codigo, _ = c.leer_bruto("reloj", 20)
        assert codigo == OBJECT_UNDEFINED


# ----------------------------------------------------- cliente 4 (Suite 0)
def test_headend_lee_datos_de_consumo_cifrados():
    with Contador(4) as c:
        assert c.leer("potencia") is not None
        assert c.leer("reloj") is not None


def test_headend_ve_todos_los_objetos():
    with Contador(4) as c:
        visibles = {ln for _, ln in c.objetos_visibles()}
    assert OBJETOS_PUBLICOS - {"0.0.40.0.1.255"} <= visibles
    assert {"1.0.99.1.0.255", "1.1.21.25.0.255", "0.0.43.0.2.255", "0.0.96.3.10.255"} <= visibles


def test_invocation_counter_avanza_con_cada_sesion():
    with Contador(16) as c:
        antes = c.leer("ic")
    with Contador(4) as c:
        c.leer("reloj")
    with Contador(16) as c:
        assert c.leer("ic") > antes


def _claves_alteradas(**cambios):
    claves = claves_locales.cargar()
    claves.update(cambios)
    return claves


@pytest.mark.parametrize("cambio", [
    {"ek": os.urandom(16)},
    {"ak": os.urandom(16)},
    {"system_title": bytes.fromhex("54464D0000000099")},
], ids=["EK errónea", "AK errónea", "system title ajeno"])
def test_headend_rechazado_sin_las_credenciales_correctas(cambio):
    # El contador no puede descifrar ni autenticar la petición: exception-response
    # service-not-allowed / deciphering-error («Ciphering failed» en gurux-dlms).
    c = Contador(4, claves=_claves_alteradas(**cambio))
    with pytest.raises(GXDLMSExceptionResponse, match="Ciphering failed"):
        c.conectar()
    if c.medio is not None:
        c.medio.close()


# ------------------------------------------- invocation counters persistentes
def test_ic_del_contador_avanza_entre_sesiones():
    with Contador(4) as c:
        c.leer("reloj")
        antes = c.ic_servidor()
    with Contador(4) as c:
        c.leer("reloj")
        assert c.ic_servidor() > antes


@pytest.mark.reinicio
def test_ic_no_retrocede_tras_reinicio():
    """Ningún invocation counter se repite tras un reinicio (unicidad del IV y antirrepetición)."""
    with Contador(4) as c:
        c.leer("reloj")
        ic_contador = c.ic_servidor()
        ic_cliente = c.dlms.settings.cipher.invocationCounter
    placa.reiniciar()
    with Contador(16) as p:
        assert p.leer("ic") > ic_cliente
    with Contador(4) as c:
        c.leer("reloj")
        assert c.ic_servidor() > ic_contador
    # Un mensaje con un invocation counter ya usado se rechaza.
    c = Contador(4)
    with pytest.raises(GXDLMSExceptionResponse, match="Invocation counter is invalid"):
        c.conectar(ic_cliente=ic_cliente)
    if c.medio is not None:
        c.medio.close()
