"""Genera server_tfm.c: copia de server.c de GuruxDLMS.c con la pérdida de memoria del RLRE corregida.

En svr_handleReleaseRequest, Gurux cifra la información de usuario de la respuesta de liberación
(RLRE) en un búfer temporal («tmp») que copia en la respuesta y no libera. Con la liberación
protegida del cliente 4 se perdían unos 40 B de heap por sesión (localizado con el trazador de
heap de ESP-IDF el 07/11/2026: apdu_getUserInformation -> cip_encrypt -> bb_insert). El parche
añade bb_clear(&tmp) antes de salir.

Uso (desde la raíz del repositorio):
    python 04_firmware/components/gurux_dlms/generar_server_tfm.py
    git diff --no-index 04_firmware/external/GuruxDLMS.c/development/src/server.c ^
        04_firmware/components/gurux_dlms/server_tfm.c > 04_firmware/components/gurux_dlms/server_tfm.patch
Volver a ejecutarlo si se actualiza el submódulo de Gurux y comprobar después las pruebas.
"""
from pathlib import Path

raiz = Path(__file__).resolve().parents[2]   # 04_firmware
original = (raiz / "external/GuruxDLMS.c/development/src/server.c").read_text(encoding="utf-8")

inicio = original.index("int svr_handleReleaseRequest(")
fin = original.index("\n}\n", inicio)               # final de la función
cuerpo = original[inicio:fin]
cola = "\n    return 0;"
assert cuerpo.endswith(cola), "la función ya no termina como en la versión 9.0.2608.1701: revisar el parche"
parche = ("\n#ifndef DLMS_IGNORE_MALLOC"
          "\n    //TFM: se libera el búfer de la información de usuario del RLRE (antes se perdía en cada"
          "\n    //liberación protegida, unos 40 B de heap por sesión cifrada)."
          "\n    bb_clear(&tmp);"
          "\n#endif //DLMS_IGNORE_MALLOC" + cola)
CABECERA = ("/*\n"
            " * TFM: copia de server.c de GuruxDLMS.c 9.0.2608.1701, generada por generar_server_tfm.py.\n"
            " * Único cambio: libera el búfer del RLRE protegido en svr_handleReleaseRequest (marcado «//TFM»).\n"
            " * La compila components/gurux_dlms/CMakeLists.txt en lugar de la original; la usa el servidor\n"
            " * DLMS del contador (main/servidor_dlms.c). Licencia GNU GPL v2, como el original de Gurux.\n"
            " */\n")
nuevo = CABECERA + original[:inicio] + cuerpo[:-len(cola)] + parche + original[fin:]
destino = Path(__file__).resolve().parent / "server_tfm.c"
destino.write_text(nuevo, encoding="utf-8", newline="\n")
print(f"Generado {destino.name} ({len(nuevo.splitlines())} líneas)")
