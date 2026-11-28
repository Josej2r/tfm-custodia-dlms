"""Corrección del reparto Shamir y del valor de comprobación (sin red).

Que K − 1 participaciones no revelan nada es una propiedad matemática de Shamir: aquí se
valida la implementación (feedback del director, 22/10/2026), no la propiedad. Cada prueba se
hace con la KEK de 16 B (Suite 0) y con la de 32 B (Suite 2, repartida en dos bloques de 16 B).
"""

import os
from itertools import combinations

import pytest

from custodia import reparto

CONTADOR = "TFM0000000000001"
TAMANOS = pytest.mark.parametrize("tam", [16, 32], ids=["suite0-16B", "suite2-32B"])


@TAMANOS
def test_cualquier_combinacion_de_3_de_5_reconstruye(tam):
    kek = os.urandom(tam)
    partes = reparto.repartir(kek, 3, 5)
    assert all(len(p) == tam for _, p in partes)
    assert all(bytes(reparto.reconstruir(c)) == kek for c in combinations(partes, 3))


@TAMANOS
def test_2_de_5_no_reconstruyen(tam):
    kek = os.urandom(tam)
    partes = reparto.repartir(kek, 3, 5)
    assert all(bytes(reparto.reconstruir(c)) != kek for c in combinations(partes, 2))


@TAMANOS
def test_participaciones_distintas_en_cada_reparto(tam):
    """Los coeficientes del polinomio son aleatorios: dos repartos de la misma KEK no coinciden."""
    kek = os.urandom(tam)
    assert reparto.repartir(kek, 3, 5) != reparto.repartir(kek, 3, 5)


@TAMANOS
def test_valor_de_comprobacion_detecta_y_aisla_una_participacion_falsa(tam):
    kek = os.urandom(tam)
    vc = reparto.valor_comprobacion(kek, CONTADOR, 1)
    partes = reparto.repartir(kek, 3, 5)
    partes[1] = (partes[1][0], os.urandom(tam))           # custodio 2 entrega una participación falsa
    obtenida, usados, sospechosos = reparto.reconstruir_verificada(partes[:4], 3, vc, CONTADOR, 1)
    assert bytes(obtenida) == kek
    assert sospechosos == [partes[1][0]]
    assert partes[1][0] not in usados


@TAMANOS
def test_sin_combinacion_valida_falla(tam):
    kek = os.urandom(tam)
    vc = reparto.valor_comprobacion(kek, CONTADOR, 1)
    partes = reparto.repartir(os.urandom(tam), 3, 5)      # participaciones de otra KEK
    with pytest.raises(ValueError):
        reparto.reconstruir_verificada(partes, 3, vc, CONTADOR, 1)


@TAMANOS
def test_borrar_sobrescribe_la_kek(tam):
    kek = reparto.reconstruir(reparto.repartir(os.urandom(tam), 3, 5)[:3])
    reparto.borrar(kek)
    assert kek == bytearray(tam)


def test_kek_de_32_bytes_es_dos_repartos_independientes():
    """Cada bloque de 16 B tiene su propio polinomio: las mitades de una participación no se repiten."""
    kek = os.urandom(32)
    partes = reparto.repartir(kek, 3, 5)
    assert all(p[:16] != p[16:] for _, p in partes)
    # Cada mitad se reconstruye por separado con las mitades correspondientes.
    assert bytes(reparto.reconstruir([(i, p[:16]) for i, p in partes[:3]])) == kek[:16]
    assert bytes(reparto.reconstruir([(i, p[16:]) for i, p in partes[2:]])) == kek[16:]


@pytest.mark.parametrize("tam", [8, 24, 48])
def test_otros_tamanos_se_rechazan(tam):
    with pytest.raises(ValueError):
        reparto.repartir(os.urandom(tam), 3, 5)


def test_participaciones_de_longitudes_distintas_se_rechazan():
    partes = reparto.repartir(os.urandom(32), 3, 5)
    partes[0] = (partes[0][0], partes[0][1][:16])
    with pytest.raises(ValueError):
        reparto.reconstruir(partes[:3])
