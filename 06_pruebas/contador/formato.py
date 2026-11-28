"""Texto legible de los valores COSEM que devuelve gurux-dlms (para la interfaz y la línea de comandos).

Si se conoce la clase y el atributo, los valores enumerados se acompañan de su significado
(clases de interfaz COSEM, IEC 62056-6-2 / Blue Book). Solo para mostrarlos: la memoria cita la norma.
"""

from gurux_dlms.enums import Conformance

# (clase COSEM, atributo) -> {valor: significado}
SIGNIFICADOS = {
    (15, 8): {0: "no asociado", 1: "asociación pendiente", 2: "asociado"},
    (64, 2): {0: "sin protección", 1: "todo autenticado", 2: "todo cifrado", 3: "todo autenticado y cifrado"},
    (64, 3): {0: "Suite 0 (AES-GCM-128)", 1: "Suite 1 (AES-GCM-128 + ECDH/ECDSA P-256)",
              2: "Suite 2 (AES-GCM-256 + ECDH/ECDSA P-384)"},
    (8, 9): {0: "sin definir", 1: "cristal interno", 2: "frecuencia de red 50 Hz", 3: "frecuencia de red 60 Hz",
             4: "GPS", 5: "radio"},
    (7, 5): {1: "FIFO", 2: "LIFO", 3: "mayor", 4: "menor", 5: "más cercano a cero", 6: "más lejano a cero"},
    (70, 2): {True: "relé cerrado (suministro conectado)", False: "relé abierto (suministro desconectado)"},
    (70, 3): {0: "desconectado", 1: "conectado", 2: "preparado para reconexión"},
}
CONTEXTOS = {1: "LN sin cifrado", 2: "SN sin cifrado", 3: "LN con cifrado", 4: "SN con cifrado"}
MECANISMOS = {0: "sin autenticación", 1: "LLS (contraseña)", 2: "HLS", 3: "HLS MD5", 4: "HLS SHA-1",
              5: "HLS GMAC", 6: "HLS SHA-256", 7: "HLS ECDSA"}
UNIDADES = {27: "W", 28: "VA", 29: "var", 30: "Wh", 31: "VAh", 32: "varh", 33: "A", 35: "V", 44: "Hz"}
SERVICIOS = [("GET", Conformance.GET), ("SET", Conformance.SET), ("ACTION", Conformance.ACTION),
             ("bloques en GET", Conformance.BLOCK_TRANSFER_WITH_GET_OR_READ),
             ("bloques en SET", Conformance.BLOCK_TRANSFER_WITH_SET_OR_WRITE),
             ("bloques en ACTION", Conformance.BLOCK_TRANSFER_WITH_ACTION),
             ("acceso selectivo", Conformance.SELECTIVE_ACCESS),
             ("varias referencias", Conformance.MULTIPLE_REFERENCES)]


def _obis(octetos):
    return ".".join(str(b) for b in octetos)


def _del_catalogo(ln):
    """« · nombre: descripción» del catálogo del contador para ese OBIS, o "" si no está."""
    from .objetos import OBJETOS
    for o in OBJETOS:
        if o.ln == ln:
            return f" · {o.nombre}: {o.descripcion}"
    return ""


def _es_lista_de_objetos(valor):
    """object_list sin interpretar: [[clase, versión, LN (6 B), derechos de acceso], ...]."""
    return (isinstance(valor, list) and valor and all(isinstance(e, list) and len(e) == 4 for e in valor)
            and all(isinstance(e[2], (bytes, bytearray)) and len(e[2]) == 6 for e in valor))


def _especial(valor, clase, atributo):
    """Atributos con una representación propia; None si no aplica."""
    nombre = type(valor).__name__
    if nombre == "GXApplicationContextName":
        return f"{CONTEXTOS.get(valor.contextId, '?')} ({valor.contextId})"
    if nombre == "GXAuthenticationMechanismName":
        return f"{MECANISMOS.get(int(valor.mechanismId), '?')} ({int(valor.mechanismId)})"
    if nombre == "GXxDLMSContextType":
        conformidad = int(valor.conformance)
        servicios = ", ".join(n for n, bit in SERVICIOS if conformidad & int(bit))
        return (f"servicios: {servicios} · PDU máxima {valor.maxReceivePduSize}/{valor.maxSendPduSize} B "
                f"· DLMS versión {valor.dlmsVersionNumber}")
    if (clase, atributo) == (15, 3) and isinstance(valor, list) and len(valor) == 2:
        return f"cliente {valor[0]} · servidor {valor[1]}"
    if (clase, atributo) == (3, 3) and isinstance(valor, list) and len(valor) == 2:
        escala, unidad = valor
        return f"escala ×{escala:g} · unidad {UNIDADES.get(int(unidad), '?')} ({int(unidad)})"
    tabla = SIGNIFICADOS.get((clase, atributo))
    if tabla is not None:
        clave = valor if isinstance(valor, bool) else int(valor) if str(valor).lstrip("-").isdigit() else valor
        if clave in tabla:
            return f"{tabla[clave]} ({int(valor) if not isinstance(valor, bool) else valor})"
    return None


def describir(valor, clase=None, atributo=None):
    """Devuelve un texto, o una lista de textos si el valor es una colección."""
    especial = _especial(valor, clase, atributo)
    if especial is not None:
        return especial
    if _es_lista_de_objetos(valor):
        return [f"clase {e[0]} (versión {e[1]}) · {_obis(e[2])}{_del_catalogo(_obis(e[2]))}" for e in valor]
    if isinstance(valor, (bytes, bytearray)):
        texto = bytes(valor)
        if texto and all(32 <= b < 127 for b in texto):
            return texto.decode("ascii")
        return texto.hex(" ") or "(vacío)"
    if isinstance(valor, tuple) and len(valor) == 2 and hasattr(valor[1], "attributeIndex"):
        objeto, captura = valor          # objeto capturado por un Profile generic
        return f"{describir(objeto)} · atributo {captura.attributeIndex}"
    if hasattr(valor, "logicalName") and hasattr(valor, "objectType"):
        return f"{type(valor).__name__.replace('GXDLMS', '')} {valor.logicalName}{_del_catalogo(valor.logicalName)}"
    if isinstance(valor, (list, tuple)):
        if not valor:
            return "(lista vacía)"
        elementos = [describir(v) for v in valor]
        return [", ".join(e) if isinstance(e, list) else e for e in elementos]
    if valor is None:
        return "(sin valor)"
    return str(valor)


def como_texto(valor, clase=None, atributo=None):
    """Una sola cadena (líneas separadas) para la línea de comandos."""
    descripcion = describir(valor, clase, atributo)
    return "\n".join(descripcion) if isinstance(descripcion, list) else descripcion
