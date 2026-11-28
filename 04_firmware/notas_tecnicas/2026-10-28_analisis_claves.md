# Análisis técnico: renovación de claves y custodia (28/10/2026)

Análisis previo al diseño (fase 1) de tres riesgos técnicos de la propuesta. Material directo para el cap. 4 (diseño y limitaciones). Pendiente de confirmar en la placa lo marcado con ⏳.

## 1. Recepción de claves envueltas en el contador (Gurux DLMS.c 9.0.2608.1701)

La propuesta depende de que el servicio de renovación envíe claves nuevas envueltas con la KEK mediante el método `key_transfer` de *Security setup* (`iec62056-6-2`, p. 109; `iec62056-5-3`, p. 95).

**Código revisado:** `invoke_SecuritySetup()` en `external/GuruxDLMS.c/development/src/gxinvoke.c` (líneas ≈ 785–937) y `cip_decryptKey()` en `src/ciphering.c` (líneas ≈ 892–965).

| Aspecto | Resultado |
|---|---|
| Método `key_transfer` (método 2 de la clase 64) | Implementado en el servidor; solo se compila si **no** se define `DLMS_IGNORE_HIGH_GMAC` (nuestro firmware no la define) |
| Algoritmo | AES *key wrap* RFC 3394 (IV `A6A6A6A6A6A6A6A6`), como exige la norma |
| Tipos de clave aceptados | GUEK (0), GBEK (1), GAK (2) y **KEK (3)**: el servicio de renovación puede rotar también la clave maestra |
| **Suite 0 (KEK y claves de 128 bits)** | **Admitida** |
| **Suite 2 (KEK y claves de 256 bits)** | **No admitida sin modificar la librería** (ver abajo) |
| Persistencia de la KEK nueva | Se perdía al reiniciar; **resuelto el 31/10/2026** con NVS (ver `2026-10-31_clientes_y_system_title.md`, sección 7) |

**Limitación de la Suite 2.** `cip_decryptKey()` acepta al principio KEK de 16 o 32 bytes, pero la comprobación siguiente devuelve error si `bb_size(kek) != 16`, y la salida se fija a 16 bytes (`output->size = 16`). En la rama sin `malloc`, los buffers son de 24 bytes, que solo caben una clave envuelta de 128 bits. En la práctica, Gurux solo desenvuelve claves de 128 bits con KEK de 128 bits, aunque la norma prevé AES-256 *key wrap* en la Suite 2 (`iec62056-6-2`, p. 107). Corregirlo exige generalizar el bucle de RFC 3394 a n bloques y ampliar los buffers: pocas líneas, pero es un cambio en la librería que habría que documentar. **Refuerza la Suite 0 como caso principal.**

**Persistencia.** Tras un `key_transfer`, `svr_postAction()` llama a `saveSettings()`, que serializa los objetos COSEM. La KEK no es atributo de ningún objeto (vive en `settings.base.kek`, apuntando al array estático `KEK` de `main/servidor_dlms.c`) y no se ha encontrado código que la serialice. ⏳ Comprobar en la placa: si tras reiniciar vuelve a `3131…31`, guardar la KEK en la NVS.

**Prueba pendiente en la placa (⏳):** con la Suite 0 y el cliente Python de Gurux, envolver una GUEK nueva con la KEK, enviarla con `key_transfer`, comprobar que el contador la usa, reiniciar y comprobar si sigue. Repetir con `key_id` = 3 (KEK).

## 2. Shamir en PyCryptodome

Prueba con PyCryptodome 4.2.0 (instalado solo en una carpeta temporal, 28/10/2026):

| Prueba | Resultado |
|---|---|
| Secreto de 16 bytes, 3 de 5 | Se reconstruye correctamente |
| Secreto de 32 bytes | `ValueError: The encoded value must be an integer or a 16 byte string` |
| 2 de 5 participaciones | No reconstruye el secreto (correcto) |
| **1 participación alterada** | **Devuelve otro secreto, sin error** |
| Tipo devuelto por `Shamir.combine()` | `bytes` (inmutable) |

**Consecuencias para el diseño:**
- KEK de 128 bits (Suite 0): se reparte directamente. KEK de 256 bits: repartir dos mitades de 16 bytes con el mismo esquema K-de-N, u otra implementación.
- **Las participaciones no se autentican.** Un custodio comprometido puede entregar una participación falsa y el servicio reconstruiría una KEK equivocada sin detectarlo. El contador rechazaría la clave envuelta (la RFC 3394 comprueba la integridad), así que **no se pierde confidencialidad, sino disponibilidad**: escenario adicional para P4.
- **Mitigación:** guardar junto a la configuración un valor de comprobación de la KEK (por ejemplo, HMAC o *key check value*) y verificarlo antes de usar la clave reconstruida; si falla, probar otra combinación de K custodios para identificar la participación falsa.

## 3. Borrado de la KEK en Python

- `Shamir.combine()` devuelve `bytes` inmutables; los cálculos intermedios usan enteros de Python (también inmutables) y el objeto AES guarda su propia copia de la clave. **No se puede garantizar el borrado en memoria** desde Python (`mitre-cwe226`; definición de destrucción en `nist-sp800-57p2`, p. 9).
- **Diseño propuesto:** el servicio de renovación se ejecuta como **proceso de vida corta** (arranca, reúne K participaciones, reconstruye, envuelve, termina), en un contenedor sin *swap* ni volcados de memoria, usando `bytearray` y sobrescritura donde sea posible.
- **Métrica:** medir la **ventana de exposición** (tiempo que la KEK existe en memoria). Responde a la petición del director: dónde y durante cuánto tiempo se reconstruye la clave.
- **Limitación declarada:** durante esa ventana, el compromiso del nodo que reconstruye expone la KEK (escenario de P4).
