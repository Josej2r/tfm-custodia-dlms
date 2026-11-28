"""Conexión DLMS/COSEM con el contador TFM (wrapper TCP, nombres lógicos).

Dos clientes, como el firmware:
- 16: público, sin autenticación ni cifrado (solo LDN, SAP, reloj e invocation counter).
- 4: head-end, HIGH_GMAC con Suite 0 (AES-128-GCM) o Suite 2 solo simétrica (AES-256-GCM),
  autenticado y cifrado, y acceso completo. La suite debe ser la del firmware (CONFIG_TFM_SUITE_*).

Uso:
    with Contador(cliente=4) as c:
        print(c.leer("reloj"))

Relación con el resto: habla con el firmware del contador (04_firmware) por TCP, puerto 4059;
toma las claves de claves.py según el contador (placa.py) y envuelve las claves nuevas con
envoltura.py. La usan la línea de comandos (cli.py), la interfaz, las pruebas de tests/, los
scripts medir_* y escenario* y el servicio de renovación de 05_custodia.
"""

import contextlib
import io
import time

from gurux_common import ReceiveParameters
from gurux_dlms import GXByteBuffer, GXDLMSClient, GXReplyData
from gurux_dlms.enums import Authentication, DataType, InterfaceType, Security
from gurux_dlms.internal._GXCommon import _GXCommon
from gurux_dlms.objects import GXDLMSSecuritySetup
from gurux_dlms.objects.enums import SecuritySuite
from gurux_dlms.objects.enums.GlobalKeyType import GlobalKeyType
from gurux_dlms.secure import GXDLMSSecureClient
from gurux_net import GXNet
from gurux_net.enums import NetworkType

from . import claves as claves_locales
from . import envoltura
from .objetos import buscar_objeto
from .placa import PLACA_ACTIVA, PLACAS, contador_de_ip

IP_CONTADOR = PLACAS[PLACA_ACTIVA]["ip"]     # 192.0.2.10 (contador 1) salvo que TFM_PLACA diga otro
PUERTO_DLMS = 4059
ESPERA_MS = 5000

# Data-Access-Result / Action-Result (IEC 62056-5-3:2023, p. 259).
RESULTADOS = {
    0: "success", 1: "hardware-fault", 2: "temporary-failure", 3: "read-write-denied",
    4: "object-undefined", 9: "object-class-inconsistent", 11: "object-unavailable",
    12: "type-unmatched", 13: "scope-of-access-violated", 14: "data-block-unavailable",
    250: "other-reason",
}


class ErrorAcceso(Exception):
    """El contador respondió con un resultado distinto de success."""

    def __init__(self, codigo, objeto, atributo):
        self.codigo = codigo
        self.nombre = RESULTADOS.get(codigo, "desconocido")
        super().__init__(f"{objeto}, atributo/método {atributo}: {codigo} {self.nombre}")


def _silencio():
    """gurux-dlms imprime «Encryption is applied.» en cada mensaje cifrado; se descarta."""
    return contextlib.redirect_stdout(io.StringIO())


class Contador:
    """Sesión con el contador: asociación, lecturas, acciones y liberación."""

    def __init__(self, cliente=16, ip=IP_CONTADOR, puerto=PUERTO_DLMS, claves=None, suite=0):
        if cliente not in (16, 4):
            raise ValueError("el contador solo define los clientes 16 (público) y 4 (head-end)")
        self.cliente_sap = cliente
        self.ip = ip
        self.puerto = puerto
        self.claves = claves
        self.suite = suite
        self.nombre = contador_de_ip(ip)          # contador1, contador2...: elige el archivo de claves
        self._archivo = claves_locales.archivo_de(suite, self.nombre)
        self.medio = None
        # Contadores para las medidas: bytes de las tramas wrapper y tiempo de ida y vuelta.
        self.bytes_enviados = 0
        self.bytes_recibidos = 0
        self.ultima_duracion_s = 0.0
        self.ultima_trama = b""          # última trama wrapper recibida, sin interpretar
        # Las claves del archivo local se actualizan tras un key_transfer; las pasadas a mano, no.
        self._archivo_local = cliente == 4 and claves is None
        if cliente == 4:
            self.claves = claves or claves_locales.cargar(self._archivo)
            # GXDLMSSecureClient es el cliente de Gurux con cifrado (GXDLMSClient no lo inicializa).
            self.dlms = GXDLMSSecureClient(True, 4, 1, Authentication.HIGH_GMAC, None, InterfaceType.WRAPPER)
            cifrado = self.dlms.settings.cipher
            cifrado.security = Security.AUTHENTICATION_ENCRYPTION
            self.dlms.securitySuite = SecuritySuite(suite)
            cifrado.systemTitle = bytearray(self.claves["system_title"])
            cifrado.blockCipherKey = bytearray(self.claves["ek"])
            cifrado.authenticationKey = bytearray(self.claves["ak"])
            if self.claves["kek"] is not None:
                self.dlms.settings.kek = bytearray(self.claves["kek"])
            # Con la política «autenticado y cifrado» el contador rechaza la liberación sin proteger
            # (service-not-allowed): el RLRQ debe llevar la información de usuario cifrada.
            self.dlms.useProtectedRelease = True
        else:
            self.dlms = GXDLMSClient(True, 16, 1, Authentication.NONE, None, InterfaceType.WRAPPER)

    # ------------------------------------------------------------------ sesión
    def __enter__(self):
        self.conectar()
        return self

    def __exit__(self, *_):
        self.liberar()

    def conectar(self, ic_cliente=None):
        """Abre el socket y establece la asociación (con HIGH_GMAC si es el cliente 4).

        ic_cliente fuerza el invocation counter del cliente 4 (pruebas de repetición).
        """
        if self.cliente_sap == 4 and ic_cliente is not None:
            self.dlms.settings.cipher.invocationCounter = ic_cliente
        elif self.cliente_sap == 4:
            # El contador exige un invocation counter mayor o igual que el que espera;
            # ese valor se lee antes con el cliente público (objeto 0.0.43.1.0.255).
            with Contador(16, self.ip, self.puerto) as publico:
                self.dlms.settings.cipher.invocationCounter = publico.leer("ic")
        self.medio = GXNet(NetworkType.TCP, self.ip, self.puerto)
        self.medio.open()
        try:
            with _silencio():
                aarq = self.dlms.aarqRequest()
            aare = self.enviar(aarq)
            with _silencio():
                self.dlms.parseAareResponse(aare.data)
            if self.dlms.getIsAuthenticationRequired():
                with _silencio():
                    peticion = self.dlms.getApplicationAssociationRequest()
                respuesta = self.enviar(peticion)
                with _silencio():
                    self.dlms.parseApplicationAssociationResponse(respuesta.data)
        except Exception:
            self.medio.close()
            self.medio = None
            raise

    def liberar(self):
        """Libera la asociación y cierra el socket."""
        if self.medio is None:
            return
        try:
            with _silencio():
                peticion = self.dlms.releaseRequest()
            self.enviar(peticion)
        finally:
            self.medio.close()
            self.medio = None

    # -------------------------------------------------------------- transporte
    def enviar(self, datos):
        """Envía una o varias tramas y devuelve la respuesta completa, pidiendo los bloques que falten."""
        respuesta = GXReplyData()
        tramas = list(datos) if isinstance(datos, list) else [datos]
        inicio = time.perf_counter()
        while tramas:
            trama = tramas.pop(0)
            p = ReceiveParameters()
            p.eop = None                      # el wrapper TCP no usa marca de fin de trama
            p.waitTime = ESPERA_MS
            recibido = GXByteBuffer()
            with self.medio.getSynchronous():
                self.medio.send(trama, None)
                self.bytes_enviados += len(trama)
                while not self._datos_completos(recibido, respuesta):
                    # Bytes que faltan para completar la trama wrapper (cabecera + APDU).
                    p.count = max(1, self.dlms.getFrameSize(recibido))
                    if not self.medio.receive(p):
                        raise TimeoutError("el contador no responde")
                    self.bytes_recibidos += len(p.reply)
                    recibido.set(p.reply)
                    p.reply = None
            self.ultima_trama = bytes(recibido.array())
            # Respuesta dividida en bloques (mayor que la PDU negociada): pedir el siguiente.
            if not tramas and respuesta.isMoreData():
                with _silencio():
                    tramas.append(self.dlms.receiverReady(respuesta))
        self.ultima_duracion_s = time.perf_counter() - inicio
        return respuesta

    def _datos_completos(self, recibido, respuesta):
        with _silencio():
            return self.dlms.getData(recibido, respuesta, GXReplyData())

    def _peticion(self, generar, *args):
        with _silencio():
            return generar(*args)

    def ic_servidor(self):
        """Invocation counter de la última respuesta cifrada del contador (None si no iba cifrada).

        Trama wrapper (8 B) + APDU cifrada: etiqueta glo-/ded- (1 B), longitud A-XDR,
        byte de control de seguridad y el invocation counter (4 B, en claro).
        """
        apdu = self.ultima_trama[8:]
        if len(apdu) < 7 or apdu[0] in (0x61, 0x63):  # AARE y RLRE llevan el IC dentro de user-information
            return None
        pos = 2 if apdu[1] < 0x80 else 2 + (apdu[1] & 0x7F)
        return int.from_bytes(apdu[pos + 1:pos + 5], "big")

    # --------------------------------------------------------------- servicios
    def _objeto(self, nombre):
        definicion = buscar_objeto(nombre)
        objeto = GXDLMSClient.createObject(definicion.clase)
        objeto.logicalName = definicion.ln
        return objeto

    def leer(self, nombre, atributo=2):
        """Lee un atributo y lo devuelve interpretado; lanza ErrorAcceso si el contador lo rechaza."""
        objeto = self._objeto(nombre)
        respuesta = self.enviar(self._peticion(self.dlms.read, objeto, atributo))
        if respuesta.error:
            raise ErrorAcceso(respuesta.error, objeto.logicalName, atributo)
        try:
            return self.dlms.updateValue(objeto, atributo, respuesta.value)
        except Exception:  # noqa: BLE001
            # gurux-dlms no sabe interpretar algunos valores (p. ej. la lista de objetos de una
            # asociación que no es la actual): se devuelven los datos decodificados sin interpretar.
            return respuesta.value

    def leer_bruto(self, nombre, atributo=2):
        """Lee un atributo y devuelve (código de resultado, bytes A-XDR) sin interpretarlo."""
        objeto = self._objeto(nombre)
        respuesta = self.enviar(self._peticion(self.dlms.read, objeto, atributo))
        return respuesta.error, bytes(respuesta.data.array())

    def leer_perfil(self, nombre="curva", desde=None, hasta=None, primera=None, cuantas=None):
        """Filas de un Profile generic: completo, por rango de fechas o por entradas (acceso selectivo).

        desde/hasta: datetime (selector 1, por rango). primera/cuantas: índice desde 1 y número de
        filas (selector 2, por entrada). Sin argumentos se lee el buffer completo. Devuelve una lista
        de filas [fecha, energía Wh, potencia W] para la curva de carga.
        """
        perfil = self._objeto(nombre)
        # Las columnas (capture_objects) hacen falta para interpretar las filas.
        respuesta = self.enviar(self._peticion(self.dlms.read, perfil, 3))
        if respuesta.error:
            raise ErrorAcceso(respuesta.error, perfil.logicalName, 3)
        self.dlms.updateValue(perfil, 3, respuesta.value)
        if desde is not None:
            peticion = self._peticion(self.dlms.readRowsByRange, perfil, desde, hasta)
        elif primera is not None:
            peticion = self._peticion(self.dlms.readRowsByEntry, perfil, primera, cuantas)
        else:
            peticion = self._peticion(self.dlms.read, perfil, 2)
        respuesta = self.enviar(peticion)
        if respuesta.error:
            raise ErrorAcceso(respuesta.error, perfil.logicalName, 2)
        with _silencio():
            self.dlms.updateValue(perfil, 2, respuesta.value)
        return [list(fila) for fila in perfil.buffer]

    def objetos_visibles(self):
        """Lista de objetos de la asociación actual: [(clase, ln), ...]."""
        asociacion = self._objeto("asociacion")
        respuesta = self.enviar(self._peticion(self.dlms.read, asociacion, 2))
        if respuesta.error:
            raise ErrorAcceso(respuesta.error, asociacion.logicalName, 2)
        self.dlms.updateValue(asociacion, 2, respuesta.value)
        return [(o.objectType, o.logicalName) for o in asociacion.objectList]

    @staticmethod
    def envolver(nuevas, kek):
        """Envuelve las claves nuevas con la KEK (AES key wrap) sin contactar con el contador.

        Devuelve el parámetro del método key_transfer: array de estructuras {tipo, clave envuelta}.
        Es un cálculo local: tras llamarla se puede borrar la KEK antes de abrir la sesión DLMS,
        lo que reduce su ventana de exposición a este cálculo.
        La KEK va la última: el contador desenvuelve cada clave con la KEK vigente en ese
        momento, y si la nueva KEK llegara antes, las siguientes no se desenvolverían bien.
        """
        tipos = {"ek": GlobalKeyType.UNICAST_ENCRYPTION, "ak": GlobalKeyType.AUTHENTICATION, "kek": GlobalKeyType.KEK}
        orden = [t for t in ("ek", "ak", "kek") if t in nuevas]
        bb = GXByteBuffer()
        bb.setUInt8(DataType.ARRAY)
        bb.setUInt8(len(orden))
        for t in orden:
            bb.setUInt8(DataType.STRUCTURE)
            bb.setUInt8(2)
            _GXCommon.setData(None, bb, DataType.ENUM, tipos[t])
            # Envoltura propia (RFC 3394): la de gurux-dlms no admite una KEK de 32 B (Suite 2).
            _GXCommon.setData(None, bb, DataType.OCTET_STRING, envoltura.envolver(bytes(kek), bytes(nuevas[t])))
        return bytes(bb.array())

    def key_transfer(self, nuevas, motivo="key_transfer", kek=None, envueltas=None):
        """Transfiere claves nuevas al contador envueltas con la KEK vigente (método 2 de Security setup).

        nuevas: {"ek", "ak", "kek"}, cualquier subconjunto, de 16 B (Suite 0) o 32 B (Suite 2).
        kek: KEK vigente con la que envolver. En modo custodia el archivo local no la tiene
        y hay que pasarla (reconstruida por el servicio de renovación).
        envueltas: parámetro ya preparado con envolver(); así la KEK ni siquiera llega aquí.
        Las claves se anotan como pendientes antes de enviarlas y se confirman en el archivo
        local solo si el contador responde success. Tras el cambio, la sesión sigue con las
        claves nuevas, porque el contador las aplica justo después de responder.
        """
        if self.cliente_sap != 4:
            raise ValueError("key_transfer solo es posible con el cliente 4")
        if envueltas is None:
            kek_vigente = kek if kek is not None else self.claves.get("kek")
            if kek_vigente is None:
                raise ValueError("sin KEK: en modo custodia la reconstruye el servicio de renovación (05_custodia)")
            envueltas = self.envolver(nuevas, kek_vigente)
        orden = [t for t in ("ek", "ak", "kek") if t in nuevas]
        if self._archivo_local:
            claves_locales.guardar_pendientes(nuevas, self._archivo)
        objeto = GXDLMSSecuritySetup(buscar_objeto("security-setup").ln)
        with _silencio():
            peticion = self.dlms.method(objeto, 2, envueltas, DataType.ARRAY)
        respuesta = self.enviar(peticion)
        if respuesta.error:
            if self._archivo_local:
                claves_locales.descartar_pendientes(self._archivo)
            raise ErrorAcceso(respuesta.error, objeto.logicalName, 2)
        if self._archivo_local:
            claves_locales.confirmar_pendientes(motivo, self._archivo)
        # El contador ya usa las claves nuevas: el resto de la sesión (incluida la liberación) también.
        cifrado = self.dlms.settings.cipher
        if "ek" in nuevas:
            cifrado.blockCipherKey = bytearray(nuevas["ek"])
        if "ak" in nuevas:
            cifrado.authenticationKey = bytearray(nuevas["ak"])
        self.claves = {**self.claves, **{t: bytes(nuevas[t]) for t in orden if t != "kek"}}
        if "kek" in nuevas and self.claves.get("kek") is not None:
            self.claves["kek"] = bytes(nuevas["kek"])

    def accion(self, nombre, metodo, datos=0, tipo=DataType.INT8):
        """Invoca un método COSEM; lanza ErrorAcceso si el contador lo rechaza."""
        objeto = self._objeto(nombre)
        respuesta = self.enviar(self._peticion(self.dlms.method, objeto, metodo, datos, tipo))
        if respuesta.error:
            raise ErrorAcceso(respuesta.error, objeto.logicalName, metodo)
        return respuesta.value
