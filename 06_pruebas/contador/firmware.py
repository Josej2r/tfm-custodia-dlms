r"""Configuración, compilación y grabación del firmware de cada contador desde Python (interfaz gráfica).

Solo toca las opciones del menú «Contador TFM» que no son secretas: nunca lee ni muestra las
claves ni la contraseña de la Wi-Fi. Antes de cambiar un sdkconfig guarda una copia en
06_pruebas/claves/ (fuera de Git, porque el sdkconfig contiene claves) y, al escribirlo, actualiza
su fecha de modificación: si se restaurara una copia con la fecha antigua, CMake no reconfiguraría
y se grabaría el binario anterior.

Cada contador tiene su sdkconfig (con sus claves de fábrica) y su carpeta de compilación:
el contador 1 usa los de siempre (04_firmware/sdkconfig y build/); el contador 2,
06_pruebas/claves/sdkconfig_contador2 y 04_firmware/build_c2/. La grabación busca el COM por el
número de serie USB de la placa, para no grabar nunca la equivocada.

La grabación es solo de la aplicación (idf.py app-flash): no borra la partición NVS, que guarda
las claves renovadas y los invocation counters (borrarla haría repetir vectores de inicialización).
"""

import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .placa import PLACAS, puerto_de

RAIZ = Path(__file__).resolve().parents[2]
FIRMWARE = RAIZ / "04_firmware"
COPIAS = RAIZ / "06_pruebas" / "claves"
PERFIL_IDF = Path(r"C:\Espressif\tools\Microsoft.v5.5.6.PowerShell_profile.ps1")
CONTADORES = {
    "contador1": {"sdkconfig": FIRMWARE / "sdkconfig", "build": FIRMWARE / "build"},
    "contador2": {"sdkconfig": COPIAS / "sdkconfig_contador2", "build": FIRMWARE / "build_c2"},
}
SDKCONFIG = CONTADORES["contador1"]["sdkconfig"]

# Opciones no secretas que se pueden consultar y cambiar: (nombre, tipo, descripción)
OPCIONES = [
    ("TFM_SUITE", "suite", "Security suite del cliente 4"),
    ("TFM_PILA_DLMS", "int", "Pila de la tarea del servidor DLMS (bytes)"),
    ("TFM_CURVA_PERIODO_S", "int", "Periodo de captura de la curva de carga (s)"),
    ("TFM_CURVA_FILAS", "int", "Filas máximas de la curva de carga"),
    ("TFM_IC_BLOQUE", "int", "Bloque de reserva de los invocation counters"),
    ("TFM_AES_HARDWARE", "bool", "AES de Gurux con el acelerador por hardware"),
    ("TFM_GCM_MBEDTLS", "bool", "Etiqueta GCM de Gurux calculada con mbedTLS (parche)"),
    ("TFM_E1", "bool", "Experimento E1 al arrancar (latencia de AES-GCM)"),
    ("TFM_E1_REPETICIONES", "int", "Repeticiones por variante de E1"),
    ("TFM_E2", "bool", "Experimento E2: heap y pila por el puerto serie"),
    ("TFM_ENERGIA", "bool", "Energía de E1: ráfagas marcadas en GPIO7 para el medidor"),
    ("TFM_ENERGIA_OPERACIONES", "int", "Cifrados por ráfaga de energía"),
    ("TFM_ENERGIA_RONDAS", "int", "Rondas de ráfagas de energía"),
    ("TFM_LED", "bool", "LED RGB de estado (desactivar al medir la energía)"),
]
SUITES = {0: "TFM_SUITE_0", 2: "TFM_SUITE_2"}


def _sdkconfig(contador):
    return CONTADORES[contador]["sdkconfig"]


def _valor(texto, nombre, tipo):
    if tipo == "suite":
        for suite, opcion in SUITES.items():
            if re.search(rf"^CONFIG_{opcion}=y$", texto, re.M):
                return suite
        return None
    if tipo == "bool":
        return bool(re.search(rf"^CONFIG_{nombre}=y$", texto, re.M))
    m = re.search(rf"^CONFIG_{nombre}=(\d+)$", texto, re.M)
    return int(m.group(1)) if m else None


def leer_config(contador="contador1"):
    """{opción: valor} de las opciones de OPCIONES según el sdkconfig del contador."""
    texto = _sdkconfig(contador).read_text(encoding="utf-8")
    return {nombre: _valor(texto, nombre, tipo) for nombre, tipo, _ in OPCIONES}


def _poner(texto, nombre, linea_nueva):
    """Sustituye la línea de la opción (activa o «is not set»); si no existe, la añade al menú."""
    patron = rf"^(CONFIG_{nombre}=.*|# CONFIG_{nombre} is not set)$"
    if re.search(patron, texto, re.M):
        return re.sub(patron, linea_nueva, texto, count=1, flags=re.M)
    ancla = re.search(r"^# CONFIG_TFM_E1 is not set$|^CONFIG_TFM_E1=y$", texto, re.M)
    pos = ancla.end() if ancla else len(texto)
    return texto[:pos] + "\n" + linea_nueva + texto[pos:]


def escribir_config(cambios, contador="contador1"):
    """Aplica {opción: valor} al sdkconfig del contador. Devuelve la ruta de la copia de seguridad previa."""
    ruta = _sdkconfig(contador)
    tipos = {nombre: tipo for nombre, tipo, _ in OPCIONES}
    texto = ruta.read_text(encoding="utf-8")
    for nombre, valor in cambios.items():
        tipo = tipos[nombre]
        if tipo == "suite":
            for suite, opcion in SUITES.items():
                texto = _poner(texto, opcion, f"CONFIG_{opcion}=y" if suite == valor else f"# CONFIG_{opcion} is not set")
        elif tipo == "bool":
            texto = _poner(texto, nombre, f"CONFIG_{nombre}=y" if valor else f"# CONFIG_{nombre} is not set")
        else:
            texto = _poner(texto, nombre, f"CONFIG_{nombre}={int(valor)}")
    copia = COPIAS / f"sdkconfig_{contador}_{datetime.now():%Y-%m-%d_%H%M%S}.bak"
    shutil.copy2(ruta, copia)
    ruta.write_text(texto, encoding="utf-8", newline="\n")
    os.utime(ruta, None)          # fecha actual: CMake detecta el cambio y reconfigura
    return copia


def config_compilada(contador="contador1"):
    """Suite y opciones de la última compilación del contador (<build>/config/sdkconfig.h), o {} si no hay."""
    cabecera = CONTADORES[contador]["build"] / "config" / "sdkconfig.h"
    if not cabecera.exists():
        return {}
    texto = cabecera.read_text(encoding="utf-8")
    datos = {"fecha": datetime.fromtimestamp(cabecera.stat().st_mtime)}
    for nombre, tipo, _ in OPCIONES:
        if tipo == "suite":
            datos[nombre] = next((s for s, o in SUITES.items() if f"#define CONFIG_{o} 1" in texto), None)
        elif tipo == "bool":
            datos[nombre] = f"#define CONFIG_{nombre} 1" in texto
        else:
            m = re.search(rf"#define CONFIG_{nombre} (\d+)", texto)
            datos[nombre] = int(m.group(1)) if m else None
    return datos


def compilar_y_grabar(contador="contador1", grabar=True):
    """Compila y, si se pide, graba solo la aplicación en la placa del contador.

    Generador de líneas de salida; la última es «rc=N». El COM se busca por el número de serie
    de la placa: si no está conectada, no se graba.
    """
    if not PERFIL_IDF.exists():
        yield f"No se encuentra el entorno de ESP-IDF ({PERFIL_IDF})."
        yield "rc=1"
        return
    rutas = CONTADORES[contador]
    opciones = f"-C '{FIRMWARE}'"
    if contador != "contador1":
        opciones += f" -B '{rutas['build']}' -D SDKCONFIG='{rutas['sdkconfig']}'"
    orden = f". '{PERFIL_IDF}' *> $null; idf.py {opciones} build"
    if grabar:
        try:
            puerto = puerto_de(contador)
        except LookupError as ex:
            yield str(ex)
            yield "rc=1"
            return
        yield f"Placa de {contador}: {puerto} (número de serie {PLACAS[contador]['serie']})"
        orden += f"; if ($LASTEXITCODE -eq 0) {{ idf.py {opciones} -p {puerto} app-flash }}"
    orden += "; exit $LASTEXITCODE"
    # idf.py se niega a trabajar si hereda las variables de MSYS (p. ej., lanzado desde Git Bash)
    # y aun así termina con código 0: se quitan y, por si acaso, ese aviso cuenta como error.
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("MSYSTEM", "MINGW"))}
    proceso = subprocess.Popen(["powershell", "-NoProfile", "-Command", orden], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=entorno)
    rechazado = False
    for linea in proceso.stdout:
        rechazado |= "MSys/Mingw is no longer supported" in linea
        yield linea.rstrip()
    rc = proceso.wait()
    yield f"rc={rc if not rechazado else rc or 1}"


def detectar_suite(ip=None, puerto=None):
    """Suite del firmware en ejecución (0 o 2), probando la asociación del cliente 4; None si no responde.

    Un AARQ cifrado con la suite equivocada lo rechaza el contador («Ciphering failed») sin
    cambiar su estado, así que basta con probar las dos.
    """
    from .conexion import IP_CONTADOR, PUERTO_DLMS, Contador
    for suite in (0, 2):
        try:
            with Contador(4, ip or IP_CONTADOR, puerto or PUERTO_DLMS, suite=suite) as c:
                c.leer("reloj")
            return suite
        except Exception:  # noqa: BLE001  (suite equivocada o contador sin red)
            time.sleep(0.2)
    return None
