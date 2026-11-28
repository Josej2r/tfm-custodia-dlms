"""Envoltura de claves AES (RFC 3394) del cliente: no necesita la placa."""

import pytest

from contador import envoltura

# RFC 3394, apdo. 4: (KEK, clave, clave envuelta).
VECTORES = {
    "4.1 KEK 128, clave 128": (
        "000102030405060708090A0B0C0D0E0F",
        "00112233445566778899AABBCCDDEEFF",
        "1FA68B0A8112B447AEF34BD8FB5A7B829D3E862371D2CFE5"),
    "4.3 KEK 256, clave 128": (
        "000102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F",
        "00112233445566778899AABBCCDDEEFF",
        "64E8C3F9CE0F5BA263E9777905818A2A93C8191E7D6E8AE7"),
    "4.6 KEK 256, clave 256": (
        "000102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F",
        "00112233445566778899AABBCCDDEEFF000102030405060708090A0B0C0D0E0F",
        "28C9F404C4B810F4CBCCB35CFB87F8263F5786E2D80ED326CBC7F0E71A99F43BFB988B9B7A02DD21"),
}


@pytest.mark.parametrize("kek,clave,envuelta", VECTORES.values(), ids=VECTORES.keys())
def test_vectores_rfc3394(kek, clave, envuelta):
    kek, clave, envuelta = bytes.fromhex(kek), bytes.fromhex(clave), bytes.fromhex(envuelta)
    assert envoltura.envolver(kek, clave) == envuelta
    assert envoltura.desenvolver(kek, envuelta) == clave


def test_envoltura_alterada_se_rechaza():
    kek, clave, envuelta = (bytes.fromhex(v) for v in VECTORES["4.6 KEK 256, clave 256"])
    alterada = envuelta[:-1] + bytes([envuelta[-1] ^ 1])
    with pytest.raises(ValueError):
        envoltura.desenvolver(kek, alterada)


def test_longitudes_no_admitidas():
    with pytest.raises(ValueError):
        envoltura.envolver(bytes(24), bytes(16))
    with pytest.raises(ValueError):
        envoltura.envolver(bytes(16), bytes(24))
