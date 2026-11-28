"""Pruebas de la custodia: N custodios HTTP locales en un directorio temporal (sin Docker ni placa)."""

import json
import secrets
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from custodia import custodio as mod_custodio  # noqa: E402
from custodia.renovacion import ServicioRenovacion  # noqa: E402

CONTADOR = "TFM0000000000001"


def pytest_configure(config):
    config.addinivalue_line("markers", "placa: usa la placa real (192.0.2.10)")


@pytest.fixture
def custodia(tmp_path):
    """Crea 5 custodios en puertos libres y un servicio de renovación que los usa."""
    (tmp_path / "servicio" / "psk").mkdir(parents=True)
    servidores, custodios, lista = {}, {}, []
    for n in range(1, 6):
        cid, psk = f"c{n}", secrets.token_hex(32)
        directorio = tmp_path / "custodios" / cid
        directorio.mkdir(parents=True)
        (directorio / "psk.key").write_text(psk)
        (tmp_path / "servicio" / "psk" / f"{cid}.key").write_text(psk)
        custodios[cid] = mod_custodio.Custodio(cid, directorio, secrets.token_bytes(32))
        servidor = mod_custodio.arrancar_en_hilo(custodios[cid], 0)
        servidores[cid] = servidor
        lista.append({"id": cid, "url": f"http://127.0.0.1:{servidor.server_address[1]}"})
    (tmp_path / "servicio" / "custodios.json").write_text(json.dumps(lista))

    class Entorno:
        dir = tmp_path
        custodio = custodios
        servicio = ServicioRenovacion(tmp_path)

        @staticmethod
        def parar(*ids):
            for cid in ids:
                servidores[cid].shutdown()
                servidores[cid].server_close()

        @staticmethod
        def participaciones(cid):
            """Contenido descifrado del almacén del custodio."""
            return custodios[cid]._cargar()

        @staticmethod
        def alterar(cid):
            """Simula un custodio comprometido (conoce la clave de su almacén): cambia su participación vigente."""
            datos = custodios[cid]._cargar()
            datos[CONTADOR]["vigente"]["parte"] = secrets.token_hex(16)
            custodios[cid]._guardar(datos)

    yield Entorno
    for cid, servidor in servidores.items():
        try:
            servidor.shutdown()
            servidor.server_close()
        except Exception:  # noqa: BLE001  (ya parado en la prueba)
            pass
