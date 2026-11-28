"""Catálogo de los objetos COSEM del contador TFM, con un nombre corto para usarlos.

Refleja los objetos que crea `04_firmware/main/servidor_dlms.c`. El campo `publico`
indica si el cliente 16 puede verlos (lista PUBLIC_OBJECTS del firmware).
"""

from dataclasses import dataclass

from gurux_dlms.enums import ObjectType


@dataclass(frozen=True)
class ObjetoCosem:
    nombre: str
    clase: ObjectType
    ln: str
    descripcion: str
    publico: bool = False


OBJETOS = [
    ObjetoCosem("asociacion", ObjectType.ASSOCIATION_LOGICAL_NAME, "0.0.40.0.0.255", "Asociación actual (lista de objetos visibles)", True),
    ObjetoCosem("asociacion-publica", ObjectType.ASSOCIATION_LOGICAL_NAME, "0.0.40.0.1.255", "Association LN del cliente 16", True),
    ObjetoCosem("asociacion-headend", ObjectType.ASSOCIATION_LOGICAL_NAME, "0.0.40.0.4.255", "Association LN del cliente 4"),
    ObjetoCosem("security-setup", ObjectType.SECURITY_SETUP, "0.0.43.0.2.255", "Security setup de la Suite 0 (key_transfer)"),
    ObjetoCosem("ldn", ObjectType.DATA, "0.0.42.0.0.255", "Logical Device Name", True),
    ObjetoCosem("sap", ObjectType.SAP_ASSIGNMENT, "0.0.41.0.0.255", "SAP assignment", True),
    ObjetoCosem("ic", ObjectType.DATA, "0.0.43.1.0.255", "Invocation counter que espera el contador del cliente 4", True),
    ObjetoCosem("reloj", ObjectType.CLOCK, "0.0.1.0.0.255", "Reloj (UTC, sincronizado por NTP)", True),
    ObjetoCosem("unix", ObjectType.DATA, "0.0.1.1.0.255", "Hora Unix"),
    ObjetoCosem("potencia", ObjectType.REGISTER, "1.1.21.25.0.255", "Potencia activa L1 en W (dato de consumo)"),
    ObjetoCosem("energia", ObjectType.REGISTER, "1.0.1.8.0.255", "Energía activa importada A+ en Wh (dato de consumo)"),
    ObjetoCosem("curva", ObjectType.PROFILE_GENERIC, "1.0.99.1.0.255", "Curva de carga: reloj, energía A+ y potencia"),
    ObjetoCosem("eventos", ObjectType.PROFILE_GENERIC, "1.0.99.98.0.255", "Registro de eventos"),
    ObjetoCosem("codigo-evento", ObjectType.DATA, "0.0.96.11.0.255", "Código del último evento"),
    ObjetoCosem("desconexion", ObjectType.DISCONNECT_CONTROL, "0.0.96.3.10.255", "Control del relé (desconexión remota)"),
    # Objetos heredados del ejemplo de Gurux (servidor_dlms.c): el banco de pruebas no los usa.
    ObjetoCosem("push", ObjectType.PUSH_SETUP, "0.0.25.9.0.255", "Configuración del envío push (heredado del ejemplo de Gurux)"),
    ObjetoCosem("script-reset", ObjectType.SCRIPT_TABLE, "0.0.10.0.0.255", "Tabla de scripts: reinicio global del contador"),
    ObjetoCosem("script-desconexion", ObjectType.SCRIPT_TABLE, "0.0.10.0.106.255", "Tabla de scripts: desconexión y reconexión del relé"),
    ObjetoCosem("script-modo-prueba", ObjectType.SCRIPT_TABLE, "0.0.10.0.101.255", "Tabla de scripts: activar el modo de prueba"),
    ObjetoCosem("script-modo-normal", ObjectType.SCRIPT_TABLE, "0.0.10.0.102.255", "Tabla de scripts: volver al modo normal"),
    ObjetoCosem("plan-desconexion-1", ObjectType.ACTION_SCHEDULE, "0.0.15.0.1.255", "Planificador que ejecuta el script 1 de la tabla de desconexión"),
    ObjetoCosem("plan-desconexion-2", ObjectType.ACTION_SCHEDULE, "0.0.15.0.3.255", "Planificador que ejecuta el script 2 de la tabla de desconexión"),
    ObjetoCosem("hdlc", ObjectType.IEC_HDLC_SETUP, "0.0.22.0.0.255", "Configuración HDLC (puerto serie; sin uso: el banco usa TCP)"),
]


def buscar_objeto(nombre):
    """Devuelve el objeto del catálogo por su nombre corto o por su OBIS."""
    for objeto in OBJETOS:
        if nombre in (objeto.nombre, objeto.ln):
            return objeto
    raise KeyError(f"objeto desconocido: {nombre} (disponibles: {', '.join(o.nombre for o in OBJETOS)})")
