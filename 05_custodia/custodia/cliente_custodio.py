"""Lado del servicio de renovación del protocolo con un custodio (HTTP + protocolo simétrico).

Relación con el resto: habla por HTTP con cada custodio (custodio.py, servir) y cifra y
autentica los mensajes con protocolo.py. Lo usa el servicio de renovación (renovacion.py),
que tiene un cliente por custodio.
"""

import json
import urllib.error
import urllib.request

from . import protocolo

ESPERA_S = 3


class CustodioNoDisponible(Exception):
    """El custodio no responde, rechaza la petición o su respuesta no es auténtica."""


class ClienteCustodio:
    def __init__(self, identificador, url, psk):
        self.id = identificador
        self.url = url.rstrip("/")
        self.k_aut, self.k_cif = protocolo.derivar(psk)
        # Coste de comunicación con este custodio (P3): mensajes HTTP y bytes de cuerpo.
        self.mensajes = 0
        self.bytes = 0

    def _http(self, ruta, cuerpo=None):
        datos = None if cuerpo is None else json.dumps(cuerpo).encode()
        peticion = urllib.request.Request(self.url + ruta, data=datos,
                                          headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(peticion, timeout=ESPERA_S) as r:
                respuesta = r.read()
        except urllib.error.HTTPError as ex:
            detalle = ex.read().decode(errors="replace")
            raise CustodioNoDisponible(f"{self.id}: HTTP {ex.code} {detalle}") from ex
        except (urllib.error.URLError, TimeoutError, ConnectionError) as ex:
            raise CustodioNoDisponible(f"{self.id}: sin respuesta ({ex})") from ex
        self.mensajes += 2
        self.bytes += len(datos or b"") + len(respuesta)
        return json.loads(respuesta)

    def _peticion(self, operacion, contador, version, datos=b""):
        """Reto del custodio + petición autenticada. Devuelve (respuesta, contexto)."""
        reto = self._http("/reto")
        if reto.get("custodio") != self.id:
            raise CustodioNoDisponible(f"{self.id}: responde otro custodio ({reto.get('custodio')})")
        rc, rs = bytes.fromhex(reto["rc"]), protocolo.reto()
        ctx = protocolo.contexto(operacion, self.id, contador, version, rc, rs)
        cuerpo = {"operacion": operacion, "contador": contador, "version": version, "rc": rc.hex(),
                  "rs": rs.hex(), "datos": datos.hex(), "mac": protocolo.calcular_mac(self.k_aut, ctx, datos).hex()}
        return self._http("/operacion", cuerpo), ctx

    def _comprobar_acuse(self, respuesta, ctx):
        if not protocolo.mac_valido(self.k_aut, ctx, bytes.fromhex(respuesta.get("acuse", "")), b"ok"):
            raise CustodioNoDisponible(f"{self.id}: acuse no auténtico")

    def obtener(self, contador, version):
        """(índice, participación de 16 B) del contador, verificando que viene del custodio legítimo."""
        respuesta, ctx = self._peticion("obtener", contador, version)
        try:
            claro = protocolo.descifrar(self.k_cif, bytes.fromhex(respuesta["cifrado"]), ctx)
        except (KeyError, ValueError) as ex:
            raise CustodioNoDisponible(f"{self.id}: participación no auténtica") from ex
        return claro[0], claro[1:]

    def guardar(self, contador, version, indice, parte):
        """Entrega una participación nueva, que el custodio guarda como pendiente."""
        reto = self._http("/reto")
        if reto.get("custodio") != self.id:
            raise CustodioNoDisponible(f"{self.id}: responde otro custodio ({reto.get('custodio')})")
        rc, rs = bytes.fromhex(reto["rc"]), protocolo.reto()
        ctx = protocolo.contexto("guardar", self.id, contador, version, rc, rs)
        cifrado = protocolo.cifrar(self.k_cif, bytes([indice]) + bytes(parte), ctx)
        cuerpo = {"operacion": "guardar", "contador": contador, "version": version, "rc": rc.hex(),
                  "rs": rs.hex(), "datos": cifrado.hex(),
                  "mac": protocolo.calcular_mac(self.k_aut, ctx, cifrado).hex()}
        self._comprobar_acuse(self._http("/operacion", cuerpo), ctx)

    def confirmar(self, contador, version):
        respuesta, ctx = self._peticion("confirmar", contador, version)
        self._comprobar_acuse(respuesta, ctx)

    def descartar(self, contador, version):
        respuesta, ctx = self._peticion("descartar", contador, version)
        self._comprobar_acuse(respuesta, ctx)
