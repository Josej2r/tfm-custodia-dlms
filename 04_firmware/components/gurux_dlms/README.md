# Componente `gurux_dlms`

Compila la librería GuruxDLMS.c (submódulo `external/GuruxDLMS.c`, versión 9.0.2608.1701, GPL v2) para ESP-IDF. Los archivos de la librería **no se modifican**; los cambios del TFM están en archivos propios de este componente:

| Archivo | Qué hace | Opción del menú «Contador TFM» |
|---|---|---|
| `aes_hsm_mbedtls.c` | Implementa el enganche `DLMS_USE_AES_HARDWARE_SECURITY_MODULE` de Gurux: cada bloque AES se cifra con mbedTLS, que usa el acelerador del ESP32-S3 | `CONFIG_TFM_AES_HARDWARE` |
| `ciphering_tfm.c` | Copia de `ciphering.c` con dos cambios. (1) El AES-GCM se delega en mbedTLS: cifrado y autenticación en una sola llamada en los modos con cifrado, y etiqueta GMAC con mbedTLS en el modo solo autenticación; al descifrar, la etiqueta se comprueba en tiempo constante. (2) `cip_decryptKey()` desenvuelve claves de 256 bits con una KEK de 256 bits (Suite 2): el original exigía una KEK de 16 B y fijaba la salida en 16 B. Solo admite envolturas de 24 o 40 B | `CONFIG_TFM_GCM_MBEDTLS` (requiere la anterior); la Suite 2 (`CONFIG_TFM_SUITE_2`) depende de ella |
| `ciphering_tfm.patch` | Diferencias exactas entre `ciphering_tfm.c` y el original | — |
| `generar_ciphering_tfm.py` | Regenera `ciphering_tfm.c` a partir del original (si se actualiza Gurux) | — |
| `server_tfm.c` | Copia de `server.c` con un cambio: `svr_handleReleaseRequest()` libera (`bb_clear`) el búfer temporal de la información de usuario cifrada del RLRE. El original no lo liberaba y cada liberación protegida (cliente 4) perdía unos 40 B de heap; localizado el 07/11/2026 con el trazador de heap de ESP-IDF | Siempre |
| `server_tfm.patch` | Diferencias exactas entre `server_tfm.c` y el original (5 líneas) | — |
| `generar_server_tfm.py` | Regenera `server_tfm.c` a partir del original (si se actualiza Gurux) | — |

## Medida (01/11/2026, placa ESP32-S3)

AES-GCM-128 de una carga de 256 B (1000 repeticiones, prueba de arranque `main/prueba_aes.c`):

| Configuración | µs por cifrado | Frente al original |
|---|---|---|
| Gurux original (AES y GHASH por software) | 3 514 | — |
| + AES de bloque por hardware (enganche de Gurux) | 3 065 | −13 % |
| + etiqueta GCM con mbedTLS | 779 | −78 % |
| + GCM completo con mbedTLS (configuración final) | 229 | −93 % (15 veces más rápido) |
| Referencia: `mbedtls_gcm_crypt_and_tag` directo | 154,5 | — |

El coste del original lo domina la multiplicación de GHASH, que Gurux hace bit a bit por software; el enganche oficial solo acelera el AES de bloque. La diferencia restante con mbedTLS directo es el trabajo propio de Gurux con el paquete (cabecera y desplazamiento de datos).

## Comprobaciones

- Desenvoltura de 256 bits (06/11/2026): el bucle de `cip_decryptKey()` corregido, reproducido en Python, devuelve las claves de los vectores de prueba 4.1 (KEK y clave de 128 bits) y 4.6 (KEK y clave de 256 bits) del RFC 3394 y rechaza una envoltura alterada.
- Suite 2 en la placa (06/11/2026): lectura con HIGH_GMAC y AES-GCM-256; `key_transfer` de EK y AK, rotación de la KEK de 256 bits y renovación posterior con la KEK nueva; claves conservadas tras un reinicio (NVS `tfm_claves_s2`); una envoltura con una KEK falsa se rechaza (`object-class-inconsistent`) sin cambiar las claves. El cliente de la Suite 0 queda rechazado con el firmware en Suite 2, y al revés. De vuelta a la Suite 0, las 36 pruebas de `06_pruebas/tests` pasan con sus claves renovadas.
- Dos detalles de Gurux que obliga la Suite 2, resueltos en `main/servidor_dlms.c`: (1) Gurux descifra el AARQ con la suite que ya tiene el servidor y solo copia después la recibida, así que la suite se fija al arrancar; (2) el Security setup se guarda en la flash con su suite, y tras cambiar de suite se cargaba la anterior, así que la configurada se impone después de cargar los objetos.
- Tamaño de las tramas igual con las dos suites (202 B de petición y 201 B de respuesta al leer la potencia): la etiqueta GCM sigue siendo de 12 B y el texto cifrado no crece con la clave.

- Etiquetas GMAC calculadas en la placa idénticas a las de PyCryptodome con datos fijos.
- Pruebas `06_pruebas/tests` correctas: autenticación HIGH_GMAC (solo autenticación), lecturas cifradas en los dos sentidos y `key_transfer` (desenvoltorio AES con el enganche). Renovación real con los custodios correcta.

**Limitación de ESP-IDF encontrada:** su GCM (`MBEDTLS_GCM_ALT`) devuelve `MBEDTLS_ERR_GCM_BAD_INPUT` (−20) si los punteros de entrada y salida son nulos aunque la longitud sea 0 (caso GMAC). `ciphering_tfm.c` pasa búferes válidos sin datos.
