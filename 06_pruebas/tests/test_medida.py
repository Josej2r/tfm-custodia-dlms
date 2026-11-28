"""Pruebas de la medida simulada y de la curva de carga (necesitan la placa).

La curva captura una fila por periodo (CONFIG_TFM_CURVA_PERIODO_S); algunas pruebas
necesitan al menos 3 filas, es decir, que el contador lleve unos minutos en marcha.
"""

import time
from datetime import timedelta

import pytest

from contador import Contador, ErrorAcceso

READ_WRITE_DENIED = 3


def _necesita_filas(n, motivo):
    """Salta la prueba si la curva tiene menos de n filas.

    Se comprueba al ejecutar la prueba y no al cargar el archivo: otra prueba puede reiniciar la placa
    (y vaciar la curva) a mitad de la tanda, y sin placa conectada el archivo debe poder cargarse igual.
    """
    with Contador(4) as c:
        if c.leer("curva", 7) < n:
            pytest.skip(motivo)


def test_energia_y_potencia_coherentes():
    with Contador(4) as c:
        energia_1 = c.leer("energia")
        potencia = c.leer("potencia")
        energia_2 = c.leer("energia")
    assert 100 <= potencia <= 4000           # perfil doméstico simulado, en W
    assert energia_2 >= energia_1            # la energía A+ solo crece


def test_configuracion_de_la_curva():
    with Contador(4) as c:
        assert c.leer("curva", 4) > 0                        # periodo de captura (s)
        assert c.leer("curva", 8) >= c.leer("curva", 7)      # filas en uso <= máximo


def test_filas_de_la_curva_ordenadas_y_con_tres_columnas():
    _necesita_filas(1, "la curva todavía no tiene filas (esperar un periodo)")
    with Contador(4) as c:
        filas = c.leer_perfil()
    assert all(len(f) == 3 for f in filas)
    fechas = [f[0].value for f in filas]
    assert fechas == sorted(fechas)
    energias = [f[1] for f in filas]
    assert energias == sorted(energias)       # la energía acumulada no decrece


def test_acceso_selectivo_por_entrada():
    _necesita_filas(3, "hacen falta al menos 3 filas en la curva")
    with Contador(4) as c:
        todas = c.leer_perfil()
        dos = c.leer_perfil(primera=2, cuantas=2)
    assert len(dos) == 2
    assert [f[0].value for f in dos] == [f[0].value for f in todas[1:3]]


def test_acceso_selectivo_por_rango():
    _necesita_filas(3, "hacen falta al menos 3 filas en la curva")
    with Contador(4) as c:
        todas = c.leer_perfil()
        desde = todas[1][0].value - timedelta(seconds=1)
        hasta = todas[-1][0].value + timedelta(seconds=1)
        rango = c.leer_perfil(desde=desde, hasta=hasta)
    assert [f[0].value for f in rango] == [f[0].value for f in todas[1:]]


def test_registro_de_eventos_con_el_arranque():
    # El firmware registra el arranque cuando ya tiene la hora por SNTP: justo después de grabar o
    # reiniciar la placa, el evento puede tardar unos segundos en aparecer.
    for _ in range(15):
        with Contador(4) as c:
            eventos = c.leer_perfil("eventos")
        if any(f[1] == 1 for f in eventos):    # 1 = encendido (power up)
            break
        time.sleep(2)
    assert any(f[1] == 1 for f in eventos)


def test_publico_no_lee_la_curva_ni_la_energia():
    with Contador(16) as c:
        for objeto in ("curva", "energia"):
            with pytest.raises(ErrorAcceso) as error:
                c.leer(objeto)
            assert error.value.codigo == READ_WRITE_DENIED
