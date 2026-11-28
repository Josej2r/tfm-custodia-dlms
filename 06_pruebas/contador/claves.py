"""Claves locales del contador TFM (EK, AK y KEK): AES-128 en la Suite 0 y AES-256 en la Suite 2.

Las claves de la Suite 0 se guardan en `06_pruebas/claves/claves_local.json` y las de la
Suite 2 en `claves_local_s2.json`, ambos excluidos de Git, junto
con un histórico de las anteriores: hace falta para descifrar capturas antiguas. El
firmware recibe las mismas claves por el sdkconfig local (menú «Contador TFM»).

Modo custodia: tras repartir la KEK entre los custodios (05_custodia), el archivo de trabajo
deja de contener la KEK, como el head-end real (solo EK y AK). Se guarda aparte una copia
de laboratorio (kek_laboratorio.json) solo para recuperar la placa y depurar; no existiría
en producción.
"""

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from .placa import PLACA_ACTIVA

CARPETA = Path(__file__).resolve().parent.parent / "claves"
TAM_CLAVE = {0: 16, 2: 32}   # bytes de EK, AK y KEK en cada suite (la Suite 2 solo simétrica)
SYSTEM_TITLE_CLIENTE4 = "54464D0000000004"  # «TFM» + 00 00 00 00 04; igual que el Kconfig del firmware


def archivo_de(suite, contador="contador1"):
    """Archivo de claves de la suite y del contador: cada uno tiene el suyo, como en la NVS del firmware.

    El contador 1 conserva los nombres originales (claves_local.json y claves_local_s2.json); los
    demás usan claves_<contador>.json y claves_<contador>_s2.json en la misma carpeta.
    """
    if suite not in TAM_CLAVE:
        raise ValueError("el contador solo usa la Suite 0 y la Suite 2 (solo simétrica)")
    if contador in (None, "contador1"):
        return CARPETA / ("claves_local.json" if suite == 0 else "claves_local_s2.json")
    return CARPETA / f"claves_{contador}{'' if suite == 0 else '_s2'}.json"


def kek_laboratorio_de(contador="contador1", suite=0):
    """Copia de laboratorio de la KEK del contador y la suite (la del contador 1 en Suite 0 conserva su nombre)."""
    nombre = "kek_laboratorio" + ("" if contador in (None, "contador1") else f"_{contador}")
    return CARPETA / (nombre + ("" if suite == 0 else "_s2") + ".json")


# Archivos por defecto: los del contador activo (el 1, salvo que TFM_PLACA indique otro; ver placa.py).
ARCHIVO = archivo_de(0, PLACA_ACTIVA)
ARCHIVO_S2 = archivo_de(2, PLACA_ACTIVA)
KEK_LABORATORIO = kek_laboratorio_de(PLACA_ACTIVA)


def cargar(archivo=ARCHIVO):
    """Devuelve las claves vigentes como diccionario (ek, ak, kek y system_title en bytes; suite).

    En modo custodia, kek es None: la KEK solo existe repartida entre los custodios.
    """
    if not archivo.exists():
        raise FileNotFoundError(f"no hay claves locales: ejecutar «tfm.py claves generar» ({archivo})")
    vigentes = json.loads(archivo.read_text(encoding="utf-8"))["vigentes"]
    return {
        "ek": bytes.fromhex(vigentes["ek"]),
        "ak": bytes.fromhex(vigentes["ak"]),
        "kek": bytes.fromhex(vigentes["kek"]) if "kek" in vigentes else None,
        "system_title": bytes.fromhex(vigentes.get("system_title_cliente4", SYSTEM_TITLE_CLIENTE4)),
        "suite": vigentes.get("suite", 0),
    }


def generar(archivo=ARCHIVO, motivo="claves iniciales de fábrica", suite=0):
    """Genera claves aleatorias nuevas (secrets: CSPRNG del sistema) y archiva las anteriores."""
    tam = TAM_CLAVE[suite]
    datos = {"vigentes": None, "historico": []}
    if archivo.exists():
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        datos["historico"].append(datos["vigentes"])
    datos["vigentes"] = {
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "motivo": motivo,
        "suite": suite,
        "ek": secrets.token_hex(tam),
        "ak": secrets.token_hex(tam),
        "kek": secrets.token_hex(tam),
        "system_title_cliente4": SYSTEM_TITLE_CLIENTE4,
    }
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    return datos["vigentes"]


def modo_custodia(archivo=ARCHIVO):
    """True si la KEK ya no está en el archivo de trabajo (repartida entre los custodios)."""
    return "kek" not in json.loads(archivo.read_text(encoding="utf-8"))["vigentes"]


def pasar_a_modo_custodia(archivo=ARCHIVO, laboratorio=KEK_LABORATORIO):
    """Quita todas las KEK (vigente e histórico) del archivo de trabajo y las guarda en la copia de laboratorio.

    Devuelve la KEK vigente, que el llamante reparte entre los custodios.
    """
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    if "kek" not in datos["vigentes"]:
        raise RuntimeError("ya está en modo custodia")
    historico = [{"fecha": j.get("fecha"), "kek": j.pop("kek")} for j in datos["historico"] if "kek" in j]
    kek = datos["vigentes"].pop("kek")
    actualizar_kek_laboratorio(bytes.fromhex(kek), "reparto inicial entre los custodios", laboratorio, historico)
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    return bytes.fromhex(kek)


def kek_laboratorio(laboratorio=KEK_LABORATORIO):
    """KEK vigente de la copia de laboratorio (None si no existe). Solo para depurar en el laboratorio."""
    if not laboratorio.exists():
        return None
    return bytes.fromhex(json.loads(laboratorio.read_text(encoding="utf-8"))["vigente"]["kek"])


def actualizar_kek_laboratorio(kek, motivo, laboratorio=KEK_LABORATORIO, historico_inicial=None):
    """Mantiene al día la copia de laboratorio cuando se rota la KEK."""
    datos = {"aviso": "Copia de LABORATORIO de la KEK, fuera de Git. No existiría en producción: "
                      "la KEK solo vive repartida entre los custodios (05_custodia).",
             "vigente": None, "historico": historico_inicial or []}
    if laboratorio.exists():
        datos = json.loads(laboratorio.read_text(encoding="utf-8"))
        datos["historico"].append(datos["vigente"])
    datos["vigente"] = {"fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "motivo": motivo, "kek": bytes(kek).hex()}
    laboratorio.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def nuevas_aleatorias(tipos=("ek", "ak"), suite=0):
    """Claves nuevas del tamaño de la suite (secrets: CSPRNG del sistema) para los tipos indicados."""
    return {tipo: secrets.token_bytes(TAM_CLAVE[suite]) for tipo in tipos}


def guardar_pendientes(nuevas, archivo=ARCHIVO):
    """Anota las claves que se van a transferir ANTES de enviarlas.

    Si la respuesta del contador se pierde, puede que las haya aplicado sin que el
    cliente lo sepa: así no se pierden. Se confirman o se descartan después.
    """
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    custodia = "kek" not in datos["vigentes"]
    datos["pendientes"] = {
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # En modo custodia la KEK nueva no se escribe aquí: queda pendiente en los custodios.
        **{tipo: clave.hex() for tipo, clave in nuevas.items() if not (custodia and tipo == "kek")},
    }
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def confirmar_pendientes(motivo="key_transfer", archivo=ARCHIVO):
    """El contador aceptó la transferencia: las pendientes pasan a vigentes y las anteriores al histórico."""
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    pendientes = datos.pop("pendientes")
    datos["historico"].append(datos["vigentes"])
    vigentes = dict(datos["vigentes"])
    tipos = ("ek", "ak") if "kek" not in vigentes else ("ek", "ak", "kek")
    vigentes.update({tipo: pendientes[tipo] for tipo in tipos if tipo in pendientes})
    vigentes["fecha"] = pendientes["fecha"]
    vigentes["motivo"] = motivo
    datos["vigentes"] = vigentes
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def descartar_pendientes(archivo=ARCHIVO):
    """El contador rechazó la transferencia: se olvidan las claves pendientes."""
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos.pop("pendientes", None)
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def lineas_sdkconfig(archivo=ARCHIVO):
    """Líneas del sdkconfig del firmware con las claves vigentes (las de la Suite 2 llevan _256)."""
    claves = cargar(archivo)
    sufijo = "_256" if claves["suite"] == 2 else ""
    return [
        f'CONFIG_TFM_CLAVE_EK{sufijo}="{claves["ek"].hex().upper()}"',
        f'CONFIG_TFM_CLAVE_AK{sufijo}="{claves["ak"].hex().upper()}"',
        f'CONFIG_TFM_CLAVE_KEK{sufijo}="{claves["kek"].hex().upper()}"',
        f'CONFIG_TFM_CLIENTE4_SYSTEM_TITLE="{claves["system_title"].hex().upper()}"',
    ]


def huella(clave):
    """4 primeros bytes del SHA-256 de la clave, como los muestra el firmware al arrancar."""
    import hashlib
    return hashlib.sha256(clave).hexdigest()[:8]
