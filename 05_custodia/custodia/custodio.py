"""Custodio: guarda una participación de la KEK de cada contador y solo la entrega autenticada.

Directorio de cada custodio:
    psk.key               clave pre-compartida con el servicio de renovación (hex, 32 B)
    participaciones.cif   {contador: {"vigente": {...}, "pendiente": {...}}} cifrado con AES-256-GCM
    auditoria.log         una línea por petición (hora UTC, operación, contador, versión, resultado)

La clave del almacén (32 B) no está en ese directorio: se pasa al crear el Custodio. En local se
lee de datos/claves_almacen/<id>.key y en Docker de un secreto montado aparte del volumen de datos,
así que una copia del directorio (volumen, copia de seguridad) no revela las participaciones. En
producción esa clave estaría en un HSM o un TPM. Si el directorio tiene aún un participaciones.json
del formato anterior, se cifra al arrancar y se borra el archivo sin cifrar.

La lógica está en Custodio.atender() (sin red, para las pruebas); servir() la expone por HTTP.

Relación con el resto: recibe las peticiones del servicio de renovación (cliente_custodio.py)
con el protocolo de protocolo.py. Lo arranca tfm_custodia.py, en local («custodios») o en un
contenedor por custodio (docker/ y docker-compose.yml). No habla nunca con el contador.
"""

import json
import secrets
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import protocolo

CADUCIDAD_RETO_S = 30
MAX_OBTENER_POR_MINUTO = 60       # límite de peticiones de participaciones (mitigación, ver README)
ETIQUETA_ALMACEN = b"TFM-ALMACEN-v1"


class ErrorCustodio(Exception):
    def __init__(self, codigo_http, mensaje):
        super().__init__(mensaje)
        self.codigo_http = codigo_http


def nueva_clave_almacen(ruta):
    """Crea la clave del almacén de un custodio (hex, 32 B). No sobrescribe una existente."""
    ruta = Path(ruta)
    if ruta.exists():
        raise FileExistsError(f"{ruta} ya existe: sin ella no se pueden leer las participaciones")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(secrets.token_hex(32))


def leer_clave_almacen(ruta):
    clave = bytes.fromhex(Path(ruta).read_text().strip())
    if len(clave) != 32:
        raise ValueError(f"{ruta}: la clave del almacén debe tener 32 B")
    return clave


class Custodio:
    def __init__(self, identificador, directorio, clave_almacen):
        self.id = identificador
        self.dir = Path(directorio)
        psk = bytes.fromhex((self.dir / "psk.key").read_text().strip())
        self.k_aut, self.k_cif = protocolo.derivar(psk)
        self._retos = {}
        self._obtener_recientes = []
        self._cerrojo = threading.Lock()
        self._clave_almacen = clave_almacen
        # El dato autenticado liga el archivo al custodio: el de otro no se acepta aunque compartan clave.
        self._aad = ETIQUETA_ALMACEN + b"|" + self.id.encode()
        self._archivo = self.dir / "participaciones.cif"
        sin_cifrar = self.dir / "participaciones.json"            # formato anterior al 21/11/2026
        if not self._archivo.exists():
            datos = json.loads(sin_cifrar.read_text(encoding="utf-8")) if sin_cifrar.exists() else {}
            self._guardar(datos)
        sin_cifrar.unlink(missing_ok=True)
        self._cargar()                       # falla al arrancar si la clave no es la del almacén

    # ------------------------------------------------------------ almacenamiento
    def _cargar(self):
        try:
            claro = protocolo.descifrar(self._clave_almacen, self._archivo.read_bytes(), self._aad)
        except ValueError as ex:
            raise ErrorCustodio(500, "almacén de participaciones alterado o clave del almacén errónea") from ex
        return json.loads(claro)

    def _guardar(self, datos):
        temporal = self._archivo.with_suffix(".tmp")
        claro = json.dumps(datos).encode()
        temporal.write_bytes(protocolo.cifrar(self._clave_almacen, claro, self._aad))
        # Escritura atómica. En Windows, el reemplazo falla con «Acceso denegado» si otro proceso
        # (antivirus, indexador, sincronización) tiene abierto el archivo un instante: se reintenta.
        for intento in range(20):
            try:
                temporal.replace(self._archivo)
                return
            except PermissionError:
                if intento == 19:
                    raise
                time.sleep(0.05)

    def _auditar(self, operacion, contador, version, resultado, origen):
        hora = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        with open(self.dir / "auditoria.log", "a", encoding="utf-8") as f:
            f.write(f"{hora} {origen} {operacion} {contador} v{version} {resultado}\n")

    # ---------------------------------------------------------------- protocolo
    def nuevo_reto(self):
        rc = protocolo.reto()
        with self._cerrojo:
            ahora = time.monotonic()
            self._retos = {r: t for r, t in self._retos.items() if t > ahora}
            self._retos[rc] = ahora + CADUCIDAD_RETO_S
        return {"custodio": self.id, "rc": rc.hex()}

    def _consumir_reto(self, rc):
        with self._cerrojo:
            caducidad = self._retos.pop(rc, None)     # un solo uso
        if caducidad is None or caducidad < time.monotonic():
            raise ErrorCustodio(403, "reto desconocido, usado o caducado")

    def _limitar(self):
        ahora = time.monotonic()
        self._obtener_recientes = [t for t in self._obtener_recientes if t > ahora - 60]
        if len(self._obtener_recientes) >= MAX_OBTENER_POR_MINUTO:
            raise ErrorCustodio(429, "demasiadas peticiones de participaciones")
        self._obtener_recientes.append(ahora)

    def atender(self, peticion, origen="local"):
        """Procesa una petición autenticada; devuelve el diccionario de respuesta o lanza ErrorCustodio."""
        operacion = peticion.get("operacion")
        contador = peticion.get("contador", "")
        version = int(peticion.get("version", 0))
        try:
            rc, rs = bytes.fromhex(peticion["rc"]), bytes.fromhex(peticion["rs"])
            mac = bytes.fromhex(peticion["mac"])
            datos = bytes.fromhex(peticion.get("datos", ""))
            ctx = protocolo.contexto(operacion, self.id, contador, version, rc, rs)
        except (KeyError, ValueError) as ex:
            self._auditar(operacion, contador, version, "PETICION_MAL_FORMADA", origen)
            raise ErrorCustodio(400, f"petición mal formada: {ex}") from ex
        try:
            self._consumir_reto(rc)
            if not protocolo.mac_valido(self.k_aut, ctx, mac, datos):
                raise ErrorCustodio(403, "MAC no válido")
            with self._cerrojo:
                respuesta = getattr(self, f"_op_{operacion}")(contador, version, ctx, datos)
        except ErrorCustodio as ex:
            self._auditar(operacion, contador, version, f"RECHAZADA({ex.codigo_http}: {ex})", origen)
            raise
        self._auditar(operacion, contador, version, "OK", origen)
        return respuesta

    def _acuse(self, ctx):
        return {"acuse": protocolo.calcular_mac(self.k_aut, ctx, b"ok").hex()}

    def _op_obtener(self, contador, version, ctx, _datos):
        self._limitar()
        vigente = self._cargar().get(contador, {}).get("vigente")
        if vigente is None:
            raise ErrorCustodio(404, "sin participación para ese contador")
        if vigente["version"] != version:
            raise ErrorCustodio(409, f"versión vigente {vigente['version']}, pedida {version}")
        claro = bytes([vigente["indice"]]) + bytes.fromhex(vigente["parte"])
        return {"cifrado": protocolo.cifrar(self.k_cif, claro, ctx).hex()}

    def _op_guardar(self, contador, version, ctx, datos):
        try:
            claro = protocolo.descifrar(self.k_cif, datos, ctx)
        except ValueError as ex:
            raise ErrorCustodio(403, "participación no auténtica") from ex
        todo = self._cargar()
        entrada = todo.setdefault(contador, {})
        vigente = entrada.get("vigente")
        if vigente is not None and version <= vigente["version"]:
            raise ErrorCustodio(409, f"la versión {version} no es posterior a la vigente {vigente['version']}")
        entrada["pendiente"] = {"version": version, "indice": claro[0], "parte": claro[1:].hex()}
        self._guardar(todo)
        return self._acuse(ctx)

    def _op_confirmar(self, contador, version, ctx, _datos):
        todo = self._cargar()
        entrada = todo.get(contador, {})
        pendiente = entrada.get("pendiente")
        if pendiente is None or pendiente["version"] != version:
            raise ErrorCustodio(409, "no hay participación pendiente de esa versión")
        entrada["vigente"] = entrada.pop("pendiente")   # la participación anterior se sobrescribe
        self._guardar(todo)
        return self._acuse(ctx)

    def _op_descartar(self, contador, version, ctx, _datos):
        todo = self._cargar()
        entrada = todo.get(contador, {})
        if entrada.get("pendiente", {}).get("version") == version:
            del entrada["pendiente"]
            self._guardar(todo)
        return self._acuse(ctx)


# ------------------------------------------------------------------- servidor
def servir(custodio, puerto, anfitrion="0.0.0.0"):
    """Crea el servidor HTTP del custodio (llamar a serve_forever() o arrancar en un hilo)."""

    class Manejador(BaseHTTPRequestHandler):
        def _responder(self, codigo, cuerpo):
            datos = json.dumps(cuerpo).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def do_GET(self):
            if self.path == "/reto":
                self._responder(200, custodio.nuevo_reto())
            elif self.path == "/salud":
                self._responder(200, {"custodio": custodio.id, "estado": "ok"})
            else:
                self._responder(404, {"error": "ruta desconocida"})

        def do_POST(self):
            if self.path != "/operacion":
                self._responder(404, {"error": "ruta desconocida"})
                return
            try:
                longitud = int(self.headers.get("Content-Length", 0))
                peticion = json.loads(self.rfile.read(longitud))
                self._responder(200, custodio.atender(peticion, self.client_address[0]))
            except ErrorCustodio as ex:
                self._responder(ex.codigo_http, {"error": str(ex)})
            except (ValueError, json.JSONDecodeError) as ex:
                self._responder(400, {"error": str(ex)})

        def log_message(self, *_):
            pass                              # el registro propio es auditoria.log

    return ThreadingHTTPServer((anfitrion, puerto), Manejador)


def arrancar_en_hilo(custodio, puerto, anfitrion="127.0.0.1"):
    servidor = servir(custodio, puerto, anfitrion)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor
