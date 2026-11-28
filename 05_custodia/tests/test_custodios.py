"""Protocolo servicio ↔ custodios por HTTP, con 5 custodios locales (sin Docker ni placa)."""

import contextlib
import json
import os
import secrets
import time

import pytest

from custodia import custodio as mod_custodio
from custodia import protocolo
from custodia.cliente_custodio import ClienteCustodio, CustodioNoDisponible
from conftest import CONTADOR
from custodia.renovacion import Contador


class ContadorSimulado:
    """Sustituye a la sesión DLMS: comprueba que recibe la KEK correcta y registra las claves."""

    def __init__(self, kek_esperada):
        self.kek_esperada = bytearray(kek_esperada)
        self.recibidas = []

    @contextlib.contextmanager
    def sesion(self):
        yield self

    def key_transfer(self, nuevas, motivo="", envueltas=None):
        # AES key wrap es determinista: si se envolvió con la KEK que tiene el contador, coincide.
        if envueltas != Contador.envolver(nuevas, self.kek_esperada):
            raise RuntimeError("KEK incorrecta: el contador rechazaría el key wrap")
        self.recibidas.append(dict(nuevas))
        if "kek" in nuevas:
            self.kek_esperada = bytearray(nuevas["kek"])


def test_reparto_inicial_y_reconstruccion(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    obtenida, detalle = custodia.servicio.obtener_kek(CONTADOR)
    assert bytes(obtenida) == kek
    assert len(detalle["indices_usados"]) == 3
    # Cada custodio guarda una participación distinta, y ninguno la KEK.
    partes = {custodia.participaciones(f"c{n}")[CONTADOR]["vigente"]["parte"] for n in range(1, 6)}
    assert len(partes) == 5 and kek.hex() not in partes


def test_reparto_inicial_abortado_si_un_custodio_no_puede_guardar(custodia):
    """Si un custodio falla en el reparto, nadie se queda con participaciones ni hay registro."""
    kek = os.urandom(16)
    custodia.parar("c5")
    with pytest.raises(CustodioNoDisponible):
        custodia.servicio.reparto_inicial(CONTADOR, kek)
    assert CONTADOR not in custodia.servicio.registro()
    for n in range(1, 5):                          # los que la recibieron la descartaron
        try:
            datos = custodia.participaciones(f"c{n}").get(CONTADOR, {})
        except FileNotFoundError:
            datos = {}
        assert not datos.get("pendiente") and not datos.get("vigente")


def test_tolera_perder_2_custodios_pero_no_3(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.parar("c1", "c4")
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek
    custodia.parar("c2")
    with pytest.raises(RuntimeError):
        custodia.servicio.obtener_kek(CONTADOR)


@pytest.mark.parametrize("estrategia", ["secuencial", "paralela"])
def test_ambas_estrategias_reconstruyen(custodia, estrategia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    assert bytes(custodia.servicio.obtener_kek(CONTADOR, estrategia)[0]) == kek


def test_paralela_no_espera_a_los_custodios_caidos(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.parar("c1", "c2")
    inicio = time.perf_counter()
    obtenida, detalle = custodia.servicio.obtener_kek(CONTADOR, "paralela")
    paralela = time.perf_counter() - inicio
    inicio = time.perf_counter()
    custodia.servicio.obtener_kek(CONTADOR, "secuencial")
    secuencial = time.perf_counter() - inicio
    assert bytes(obtenida) == kek and set(detalle["fallos"]) <= {"c1", "c2"}
    assert paralela < secuencial


def test_paralela_detecta_custodio_comprometido(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.alterar("c3")
    obtenida, detalle = custodia.servicio.obtener_kek(CONTADOR, "paralela")
    assert bytes(obtenida) == kek and 3 not in detalle["indices_usados"]


def test_custodio_comprometido_detectado_y_aislado(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.alterar("c2")
    obtenida, detalle = custodia.servicio.obtener_kek(CONTADOR, "secuencial")
    assert bytes(obtenida) == kek
    assert detalle["sospechosos"] == [2]


def test_psk_erronea_no_obtiene_participaciones(custodia):
    custodia.servicio.reparto_inicial(CONTADOR, os.urandom(16))
    legitimo = custodia.servicio.clientes["c1"]
    impostor = ClienteCustodio("c1", legitimo.url, secrets.token_bytes(32))
    with pytest.raises(CustodioNoDisponible, match="403"):
        impostor.obtener(CONTADOR, 1)


def test_custodio_suplantado_detectado_por_el_servicio(custodia):
    """Un servidor que no conoce la PSK no puede producir una participación auténtica."""
    custodia.servicio.reparto_inicial(CONTADOR, os.urandom(16))
    cliente = custodia.servicio.clientes["c1"]
    cliente.k_cif = protocolo.derivar(secrets.token_bytes(32))[1]   # como si respondiera otro
    with pytest.raises(CustodioNoDisponible, match="no auténtica"):
        cliente.obtener(CONTADOR, 1)


def test_reto_de_un_solo_uso(custodia):
    custodia.servicio.reparto_inicial(CONTADOR, os.urandom(16))
    cliente = custodia.servicio.clientes["c1"]
    rc = bytes.fromhex(cliente._http("/reto")["rc"])
    rs = protocolo.reto()
    ctx = protocolo.contexto("obtener", "c1", CONTADOR, 1, rc, rs)
    cuerpo = {"operacion": "obtener", "contador": CONTADOR, "version": 1, "rc": rc.hex(), "rs": rs.hex(),
              "mac": protocolo.calcular_mac(cliente.k_aut, ctx).hex()}
    cliente._http("/operacion", cuerpo)                       # primera vez: aceptada
    with pytest.raises(CustodioNoDisponible, match="403"):     # repetición: rechazada
        cliente._http("/operacion", cuerpo)


def test_auditoria_registra_las_peticiones(custodia):
    custodia.servicio.reparto_inicial(CONTADOR, os.urandom(16))
    custodia.servicio.obtener_kek(CONTADOR)
    registro = (custodia.dir / "custodios" / "c1" / "auditoria.log").read_text().splitlines()
    assert any(" guardar " in l and l.endswith("OK") for l in registro)
    assert any(" obtener " in l and l.endswith("OK") for l in registro)


def test_renovar_ek_ak_sin_tocar_la_kek(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    contador = ContadorSimulado(kek)
    m = custodia.servicio.renovar(CONTADOR, sesion=contador.sesion, estrategia="secuencial")
    assert set(contador.recibidas[0]) == {"ek", "ak"}
    assert m["version_kek"] == 1 and m["ventana_exposicion_kek_ms"] >= 0
    assert m["mensajes"] == 3 * 4             # 3 custodios × (reto + petición), ida y vuelta


def test_suite2_kek_de_32_bytes_bajo_custodia(custodia):
    """La KEK de 32 B de la Suite 2 se custodia como «LDN-s2», junto a la de 16 B de la Suite 0."""
    from custodia.renovacion import id_custodia
    kek0, kek2 = os.urandom(16), os.urandom(32)
    id2 = id_custodia(CONTADOR, 2)
    custodia.servicio.reparto_inicial(CONTADOR, kek0)
    custodia.servicio.reparto_inicial(id2, kek2)
    assert len(bytes.fromhex(custodia.participaciones("c1")[id2]["vigente"]["parte"])) == 32
    # Renovación de EK y AK (32 B) y rotación de la KEK de 32 B con un contador simulado de la Suite 2.
    contador = ContadorSimulado(kek2)
    custodia.servicio.renovar(id2, sesion=contador.sesion, suite=2)
    assert all(len(v) == 32 for v in contador.recibidas[-1].values())
    custodia.servicio.renovar(id2, rotar_kek=True, sesion=contador.sesion, suite=2)
    assert len(contador.kek_esperada) == 32
    custodia.servicio.renovar_participaciones(id2)
    assert bytes(custodia.servicio.obtener_kek(id2)[0]) == bytes(contador.kek_esperada)
    # La KEK de la Suite 0 del mismo contador no se ha tocado.
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek0


def test_rotar_kek_actualiza_los_custodios(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    contador = ContadorSimulado(kek)
    m = custodia.servicio.renovar(CONTADOR, rotar_kek=True, sesion=contador.sesion)
    assert m["version_kek"] == 2
    kek_nueva = contador.kek_esperada
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == bytes(kek_nueva) != kek
    # Una segunda renovación funciona con la KEK nueva (la que tiene ahora el contador).
    custodia.servicio.renovar(CONTADOR, sesion=contador.sesion)


def test_rotacion_fallida_no_deja_participaciones_mezcladas(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    contador = ContadorSimulado(os.urandom(16))   # el contador rechaza la KEK: key_transfer falla
    with pytest.raises(RuntimeError):
        custodia.servicio.renovar(CONTADOR, rotar_kek=True, sesion=contador.sesion)
    assert all("pendiente" not in custodia.participaciones(f"c{n}")[CONTADOR] for n in range(1, 6))
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek    # sigue la versión 1


def test_rotacion_abortada_si_un_custodio_no_puede_guardar(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.parar("c5")
    contador = ContadorSimulado(kek)
    with pytest.raises(CustodioNoDisponible):
        custodia.servicio.renovar(CONTADOR, rotar_kek=True, sesion=contador.sesion)
    assert contador.recibidas == []                # el contador no llegó a cambiar la KEK
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek


def test_confirmacion_fallida_tras_el_key_transfer_no_desincroniza_el_registro(custodia, monkeypatch):
    """Caso real del 07/11/2026: un custodio no pudo escribir al confirmar y el registro quedaba en la v1."""
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    contador = ContadorSimulado(kek)

    def falla(*_args):
        raise CustodioNoDisponible("c5: sin respuesta (simulado)")
    monkeypatch.setattr(custodia.servicio.clientes["c5"], "confirmar", falla)
    m = custodia.servicio.renovar(CONTADOR, rotar_kek=True, sesion=contador.sesion)
    entrada = custodia.servicio.registro()[CONTADOR]
    assert m["version_kek"] == entrada["version"] == 2       # el registro sigue al contador
    assert entrada["sin_confirmar"] == ["c5"]
    assert custodia.participaciones("c5")[CONTADOR]["pendiente"]["version"] == 2
    # Con 4 de 5 confirmados se reconstruye la KEK nueva, y la siguiente renovación funciona.
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == bytes(contador.kek_esperada)
    custodia.servicio.renovar(CONTADOR, sesion=contador.sesion)


# ------------------------------------------------- renovación de participaciones (punto 4 del director)
def _partes(custodia):
    """Participaciones vigentes de los 5 custodios: [(índice, bytes)]."""
    return [(custodia.participaciones(f"c{n}")[CONTADOR]["vigente"]["indice"],
             bytes.fromhex(custodia.participaciones(f"c{n}")[CONTADOR]["vigente"]["parte"])) for n in range(1, 6)]


def test_renovar_participaciones_mantiene_la_kek_y_cambia_las_partes(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    antes = _partes(custodia)
    m = custodia.servicio.renovar_participaciones(CONTADOR)
    assert m["version_reparto"] == 2 and m["ventana_exposicion_kek_ms"] >= 0
    despues = _partes(custodia)
    assert all(a[1] != d[1] for a, d in zip(antes, despues))          # todas las partes cambian
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek   # la KEK no cambia
    # Los custodios ya no guardan las partes anteriores ni partes pendientes.
    assert all(set(custodia.participaciones(f"c{n}")[CONTADOR]) == {"vigente"} for n in range(1, 6))


def test_partes_de_repartos_distintos_no_reconstruyen_la_kek(custodia):
    from itertools import combinations
    from custodia import reparto
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    antiguas = _partes(custodia)
    custodia.servicio.renovar_participaciones(CONTADOR)
    nuevas = _partes(custodia)
    # Un adversario con 2 partes antiguas y 1 nueva (índices distintos) no obtiene la KEK.
    for viejas in combinations(antiguas, 2):
        usados = {i for i, _ in viejas}
        for nueva in (p for p in nuevas if p[0] not in usados):
            assert bytes(reparto.reconstruir([*viejas, nueva])) != kek


def test_renovar_participaciones_no_necesita_el_contador_y_tolera_2_caidos(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.servicio.renovar_participaciones(CONTADOR)
    # Tras la renovación, la custodia sigue tolerando la pérdida de 2 custodios.
    custodia.parar("c2", "c5")
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek


def test_renovacion_de_participaciones_abortada_si_un_custodio_falla(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.parar("c3")
    with pytest.raises(CustodioNoDisponible):
        custodia.servicio.renovar_participaciones(CONTADOR)
    # Nadie se queda con partes pendientes y la versión 1 sigue reconstruyendo la KEK.
    assert all("pendiente" not in custodia.participaciones(f"c{n}")[CONTADOR] for n in (1, 2, 4, 5))
    assert custodia.servicio.registro()[CONTADOR]["version"] == 1
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == kek


def test_rotar_kek_tras_renovar_participaciones(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    custodia.servicio.renovar_participaciones(CONTADOR)
    contador = ContadorSimulado(kek)
    m = custodia.servicio.renovar(CONTADOR, rotar_kek=True, sesion=contador.sesion)
    assert m["version_kek"] == 3
    assert bytes(custodia.servicio.obtener_kek(CONTADOR)[0]) == bytes(contador.kek_esperada) != kek


# ------------------------------------------------------- almacén cifrado de cada custodio (21/11/2026)
def test_participaciones_cifradas_en_disco(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    directorio = custodia.dir / "custodios" / "c1"
    assert not (directorio / "participaciones.json").exists()
    en_disco = (directorio / "participaciones.cif").read_bytes()
    parte = custodia.participaciones("c1")[CONTADOR]["vigente"]["parte"]
    # Ni la participación (en hex o en binario) ni el identificador del contador aparecen en el archivo.
    for buscado in (parte.encode(), bytes.fromhex(parte), CONTADOR.encode()):
        assert buscado not in en_disco


def test_almacen_no_abre_con_otra_clave_ni_en_otro_custodio(custodia):
    custodia.servicio.reparto_inicial(CONTADOR, os.urandom(16))
    directorio = custodia.dir / "custodios" / "c1"
    with pytest.raises(mod_custodio.ErrorCustodio):
        mod_custodio.Custodio("c1", directorio, secrets.token_bytes(32))
    # Con la clave correcta pero otro identificador (archivo copiado a otro custodio), tampoco.
    with pytest.raises(mod_custodio.ErrorCustodio):
        mod_custodio.Custodio("c2", directorio, custodia.custodio["c1"]._clave_almacen)


def test_almacen_alterado_se_detecta_y_la_renovacion_sigue(custodia):
    kek = os.urandom(16)
    custodia.servicio.reparto_inicial(CONTADOR, kek)
    archivo = custodia.dir / "custodios" / "c2" / "participaciones.cif"
    datos = bytearray(archivo.read_bytes())
    datos[20] ^= 0x01                                 # un bit cambiado en el texto cifrado
    archivo.write_bytes(bytes(datos))
    obtenida, detalle = custodia.servicio.obtener_kek(CONTADOR, "secuencial")
    assert bytes(obtenida) == kek and 2 not in detalle["indices_usados"]
    registro = (custodia.dir / "custodios" / "c2" / "auditoria.log").read_text().splitlines()
    assert any(" obtener " in l and "RECHAZADA(500" in l for l in registro)


def test_migracion_desde_participaciones_sin_cifrar(tmp_path):
    (tmp_path / "psk.key").write_text(secrets.token_hex(32))
    antiguo = {CONTADOR: {"vigente": {"version": 1, "indice": 1, "parte": secrets.token_hex(16)}}}
    (tmp_path / "participaciones.json").write_text(json.dumps(antiguo))
    clave = secrets.token_bytes(32)
    mod_custodio.Custodio("c1", tmp_path, clave)
    assert not (tmp_path / "participaciones.json").exists()
    assert mod_custodio.Custodio("c1", tmp_path, clave)._cargar() == antiguo
