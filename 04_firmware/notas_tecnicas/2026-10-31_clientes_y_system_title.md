# Clientes, permisos y system title del contador (31/10/2026)

Decisiones de diseño de la Suite 0 tomadas el 31/10/2026. Material para el cap. 4 (diseño del contador) y para P4 (escenarios de compromiso). Borrador de redacción en `01_memoria/borradores/04_desarrollo_borrador.md`.

## 1. System title e identidad de la placa (implementado)

**Norma.** IEC 62056-5-3:2023, apdo. 4.1.3.4, p. 43 (`[@iec62056-5-3, p. 43]`): el *system title* identifica de forma única cada entidad DLMS/COSEM, tiene 8 octetos y debe ser único; los 3 primeros octetos «deberían» contener el identificador de fabricante de tres letras (administrado por la FLAG Association con la DLMS UA), que coincide con los 3 primeros octetos del Logical Device Name; los 5 restantes garantizan la unicidad. Una nota propone derivarlos del número de fabricación (hasta 0xFFFFFFFFFF). Las especificaciones de proyecto pueden fijar otra estructura.

**Implementación** (`calcular_identidad()` en `main/servidor_dlms.c`):

| Elemento | Valor en la placa | Origen |
|---|---|---|
| Identificador de fabricante | `TFM` (54 46 4D) | Prefijo de laboratorio, **no registrado** en la FLAG Association |
| 5 octetos de unicidad | `72 A1 D6 3B D8` | 5 últimos bytes de la MAC Wi-Fi (`02:00:00:00:00:0a`), grabada en eFuse |
| System title | `54 46 4D 72 A1 D6 3B D8` | Se anuncia en *Security setup* y es el que usa el cifrado |
| Logical Device Name | `TFM0492341443544` | `TFM` + los mismos 40 bits en decimal (13 dígitos) |

Comprobado en la placa (31/10/2026) leyendo LDN y *Security setup* con el cliente público, también tras reiniciar.

**Fallos del ejemplo de Gurux corregidos:**
- El *system title* anunciado en *Security setup* era `GRX` + `00` + número de serie 123456 en *little-endian*, y el **cifrado usaba otro distinto** (`ABCDEFGH`, valor por defecto de la librería). Ninguno era único por placa: dos contadores con el mismo firmware generaban el mismo IV.
- El serializador de Gurux numera los *system titles* de *Security setup* con 4 = servidor y 5 = cliente (no la numeración COSEM). Al arrancar con la flash vacía, la carga fallaba a medias, vaciaba el título y lo guardaba vacío. Ahora la identidad no se serializa: se recalcula en cada arranque.

**Por qué este diseño:**
- La unicidad del *system title* es lo que garantiza que el **campo fijo del IV** de GCM no se repita entre dispositivos que compartieran clave (`[@nist-sp800-38d, p. 20]`); la repetición del IV compromete el modo (`[@nist-sp800-38d, p. 2]`). La otra mitad de la garantía es el *invocation counter*, que se persistirá en NVS (paso 4).
- La MAC es única por chip (asignada por Espressif dentro de sus OUI) y está grabada en eFuse: no cambia al regrabar el firmware ni al borrar la flash. Se descartan los 3 bytes de OUI salvo dos, porque solo caben 5.
- Seguir la estructura de la norma (prefijo + número) mantiene la coherencia LDN ↔ *system title* que la norma pide.

**Implicaciones (para la memoria):**
1. **Prefijo no registrado.** `TFM` sirve solo en laboratorio. En un despliegue real debe usarse el identificador asignado por la FLAG Association; si `TFM` se asignara a un fabricante real, podría coincidir con sus equipos. No afecta a la seguridad del prototipo, pero sí a la interoperabilidad.
2. **El system title no es secreto.** Viaja en claro en el AARQ/AARE y en cada APDU cifrada; derivarlo de la MAC no revela nada que no se transmita ya. Sí permite **asociar el tráfico cifrado a un contador concreto** (metadatos), igual que el LDN: la confidencialidad protege el contenido, no la identidad del emisor.
3. **Unicidad limitada.** Los 5 bytes contienen 2 bytes de OUI y 3 de NIC; la unicidad depende de que Espressif no repita direcciones, y no hay garantía entre fabricantes distintos. En producción, el fabricante asigna un número propio y lo graba en fábrica.
4. **Dependencia del hardware.** Si se cambia el módulo, cambia la identidad y el *head-end* y los custodios deben actualizar sus registros (las participaciones de la KEK se indexan por contador).
5. **El system title por sí solo no basta.** Si se restaurara una copia antigua del *invocation counter* con la misma clave, el IV se repetiría aunque el *system title* sea único. Relevante para P2 (restauración de claves y contadores tras una renovación).

## 2. Modelo de clientes (implementado)

**Norma.** IEC 62056-5-3:2023, tabla 1, p. 43: SAP de cliente 0x01 = proceso de gestión de cliente/CIASE, 0x10 = cliente público, 0x02–0x0F = libres para asignación. Por tanto el cliente 4 es conforme con la norma sin necesidad de citar ningún perfil de operador. Los derechos de acceso por atributo y método se modelan en la *Association LN* (IEC 62056-6-2: citar con página al redactar).

| SAP | Asociación (LN) | Autenticación | Seguridad | Función |
|---|---|---|---|---|
| 16 (0x10) | 0.0.40.0.1.255 | Ninguna | Ninguna (APDU en claro) | Cliente público: identificación del contador y lectura del IC antes de abrir la asociación cifrada |
| 4 (0x04) | 0.0.40.0.4.255 | HIGH_GMAC | Suite 0, autenticado y cifrado obligatorio | *Head-end*: lectura de datos y `key_transfer` (opción A) |

Se eliminan los clientes 17 (LOW, contraseña «Gurux») y 18 (HIGH), su *Security setup* 0.0.43.0.1.255, y el cliente 1 pasa a 4.

**Opción A frente a B.** El autor elige A (el *head-end* hace también `key_transfer`) por compatibilidad: los concentradores y sistemas de lectura existentes trabajan con un conjunto fijo de clientes, y un cliente nuevo solo para renovación obligaría a modificarlos. En la memoria se recomienda B (cliente dedicado al servicio de renovación) como mejora de seguridad. ⏳ Buscar fuente pública que respalde que los perfiles de cliente están fijados (p. ej. `prime-plus2022`); si no la hay, redactarlo como hipótesis de compatibilidad, sin datos de operador.

**Matiz importante para P4.** Que el cliente 4 tenga permiso para `key_transfer` **no basta** para cambiar las claves: el método solo acepta claves envueltas con la KEK vigente (AES *key wrap*, que verifica la integridad: `[@nist-sp800-38f, pp. 1–2]`). Un *head-end* comprometido que no tenga la KEK no puede rotar las claves; la barrera criptográfica es la custodia Shamir, y el permiso de método es una defensa en profundidad. Lo que sí obtiene el *head-end* comprometido son las claves globales y, por tanto, los datos que lea mientras dure el compromiso (fuera del alcance: datos ya descifrados en el back-office). Con la opción B se ganaría: (a) separación de funciones auditable (las renovaciones solo aparecen en la asociación del servicio de renovación); (b) aunque se filtrara la KEK, el *head-end* no podría invocar el método sin las claves del cliente de renovación.

## 3. Matriz de permisos (implementada)

Criterio: **mínimo privilegio para el cliente público**. Ese cliente no cifra, así que **todo lo que pueda leer viaja en claro** con independencia de cómo se custodien las claves: no debe ver ningún dato de consumo ni nada que permita inferir hábitos (consumo, curva de carga, eventos). **Decisión del autor (31/10/2026):** el cliente 4 es el «todopoderoso» del contador; conserva los permisos completos del ejemplo de Gurux para autenticación alta (lectura, las escrituras que define cada clase y todos los métodos, incluidos `key_transfer` y la desconexión remota). La tabla siguiente era la propuesta inicial, más restrictiva para el cliente 4; se mantiene como referencia de lo que **necesita** cada función.

L = lectura (GET) · E = escritura (SET) · M*n* = método *n* (ACTION) · — = sin acceso (el objeto no aparece en su lista de objetos)

| Objeto | LN | Público (16) | Head-end (4) | Motivo |
|---|---|---|---|---|
| Association LN pública | 0.0.40.0.1.255 | L | L | Lista de objetos de la asociación propia |
| Association LN head-end | 0.0.40.0.4.255 | — | L, M1 | M1 = `reply_to_HLS_authentication`, imprescindible para HIGH_GMAC; sin M2 (`change_HLS_secret`, no aplica a GMAC) |
| Security setup | 0.0.43.0.2.255 | — | L, **M2** | **M2 = `key_transfer`**, el método central del TFM. Sin M1 (`security_activate`): la política ya es la máxima. Sin E del *system title* del cliente |
| Invocation counter | 0.0.43.1.0.255 | L | L | El cliente lo necesita antes de la asociación cifrada; no es dato personal |
| Logical Device Name | 0.0.42.0.0.255 | L | L | Identificación |
| SAP assignment | 0.0.41.0.0.255 | L | L | Direccionamiento de dispositivos lógicos; misma información que el LDN |
| Clock | 0.0.1.0.0.255 | L | L | El público puede leerlo (decisión del autor): la hora no es dato personal |
| Unix time | 0.0.1.1.0.255 | — | L | |
| Potencia activa L1 (*Register*) | 1.1.21.25.0.255 | — | L | **Dato de consumo**. Sin M1 (`reset`) |
| Curva de carga (*Profile generic*) | 1.0.99.1.0.255 | — | L | **Dato de consumo** (reloj + potencia). Sin M1/M2 (`reset`, `capture`) |
| Registro de eventos (*Profile generic*) | 1.0.99.98.0.255 | — | L | Los eventos (cortes, aperturas) revelan hábitos |
| Código de evento | 0.0.96.11.0.255 | — | L | Ídem |
| Disconnect control | 0.0.96.3.10.255 | — | L, M1, M2 | `remote_disconnect`/`remote_reconnect`: función real del *head-end*. Ilustra en P4 que su compromiso afecta a la **disponibilidad**, que la custodia no cubre |
| Script tables (reset global, desconexión, modo prueba/normal) | 0.0.10.0.{0,106,101,102}.255 | — | L | Sin M1 (`execute`): el reset global borra datos; la desconexión se hace por *Disconnect control* |
| Action schedules de desconexión | 0.0.15.0.{1,3}.255 | — | L | |
| Push setup | 0.0.25.9.0.255 | — | L | No se usa (servicio HDLC del ejemplo) |
| IEC HDLC setup | 0.0.22.0.0.255 | — | L | No se usa sobre TCP |

**Códigos de error (decisión del 31/10/2026):**

| Situación | Código | Comprobado |
|---|---|---|
| Objeto existente sin permiso para el cliente (incluido el atributo 1) | `read-write-denied` (3) | ✅ potencia, curva, Association LN del 4, Security setup |
| Atributo que no existe en la clase | `object-undefined` (4) | ✅ reloj, atributo 20 (Gurux devolvía `hardware-fault`; corregido en `svr_preRead`/`svr_preWrite`) |
| OBIS inexistente o clase errónea para un OBIS | `read-write-denied` (3) | ✅ 1.0.1.8.0.255; reloj pedido como *Data* |
| Método pedido por el público | Excepción `service-not-allowed` | ✅ su conformidad negociada solo incluye GET |

Valores de `Data-Access-Result`/`Action-Result`: IEC 62056-5-3:2023, p. 259 (`[@iec62056-5-3, p. 259]`). La norma no fija qué código usar cuando el objeto no es visible; los derechos de acceso son cosa de cada especificación de proyecto (apdo. 4.1.5.6). Para el OBIS inexistente el autor prefería `object-undefined`, pero Gurux devuelve deliberadamente `read-write-denied` y lo justifica en el código con la prueba `APPL_DATA_LN_N1` de la herramienta de conformidad de la DLMS UA (CTT; `server.c`, junto a la llamada a `svr_findObject` en el GET). **Decisión del autor (31/10/2026): se mantiene**, y la memoria debe decir que es para no apartarse de esa prueba, cuyo contenido no se ha podido consultar. El Yellow Book (pp. 20–22) no nombra la prueba, pero explica por qué: los planes de prueba (*Abstract Test Plan*) son un documento interno de la DLMS UA que solo se entrega con el CTT. Como el Yellow Book es de acceso restringido, en la memoria se cita el comentario del código de Gurux y no el Yellow Book.

**Lista de objetos del cliente público** (leída de 0.0.40.0.0.255 el 31/10/2026): asociación actual 0.0.40.0.0.255 (la añade Gurux), su Association LN 0.0.40.0.1.255, LDN, SAP assignment, *invocation counter* y reloj; atributos en modo 1 (*read_only*) y métodos en modo 0 (*no_access*). Ocupa 501 B y llega en dos bloques (PDU de 256 B del cliente público).

⏳ Verificar en el Blue Book / IEC 62056-6-2 la numeración de métodos citada (Association LN, Security setup v0, Register, Profile generic, Script table, Disconnect control) antes de citarla en la memoria.

## 4. Transferencia por bloques y acceso selectivo

**Conformidad por cliente** (bits del *conformance block* que negocia cada asociación):

| Servicio | Público (16) | Head-end (4) |
|---|---|---|
| GET | ✅ | ✅ |
| `block-transfer-with-get-or-read` (GET-Response-with-datablock y petición del bloque siguiente) | ✅ (añadido el 31/10/2026) | ✅ |
| SET y `block-transfer-with-set-or-write` | — | ✅ |
| ACTION y `block-transfer-with-action` | — | ✅ |
| `selective-access` (lectura del *buffer* por rango o por entrada) | — | ✅ |
| `multiple-references` (varios objetos en una petición) | — | ✅ |
| *General block transfer* (GBT) | — | — |

**Fallo de Gurux corregido:** el servidor divide en bloques las respuestas mayores que la PDU **sin comprobar** que la conformidad negociada incluya `block-transfer-with-get-or-read`. El cliente público solo tenía GET y recibía igualmente la lista de objetos por bloques, lo que no es conforme. Ahora negocia 0x080800 (GET + bloques), comprobado el 31/10/2026. Gurux tampoco comprueba el bit `selective-access` (sí `multiple-references`).

**Acceso selectivo a la curva de carga (pendiente, paso 5).** Gurux implementa la lectura por rango (selector 1, entre dos fechas) y por entrada (selector 2, de la fila *i* a la *j*) sobre el *buffer* en RAM del *Profile generic* (`gxget.c`). Falta lo que el ejemplo dejó en `TODO`: capturar filas periódicamente (`captureProfileGeneric`) y decidir dónde se guardan (PSRAM o flash). Es relevante para las métricas: el tamaño de la respuesta, y por tanto el número de bloques y el coste del cifrado, depende del rango pedido. Pruebas previstas: lectura completa, por rango y por entrada, con y sin cifrado; y SET/ACTION por bloques con el cliente 4 (un `key_transfer` cabe en una PDU, así que no se espera que lo necesite).

**Implementación:** listas de objetos separadas por asociación (`OA_ATTACH`: `PUBLIC_OBJECTS` para el 16, `ALL_OBJECTS` para el 4) y permisos en `svr_getAttributeAccess`/`svr_getMethodAccess` según la autenticación de la asociación (sin autenticación = cliente 16). Gurux no filtra por la lista de objetos de la asociación: el control real está en esas dos funciones. `svr_findObject` solo resuelve 0.0.40.0.0.255 a la asociación del cliente (antes resolvía cualquier Association LN inexistente). Conformidad del cliente 16: solo GET.

## 5. Suite 0 con claves propias (implementado el 31/10/2026)

- **Claves:** EK, AK y KEK de AES-128 generadas en el ordenador con `secrets` (generador criptográfico del sistema operativo) por `tfm.py claves generar`. Se guardan en `06_pruebas/claves/claves_local.json` (excluido de Git, con histórico para descifrar capturas antiguas) y llegan al firmware por el `sdkconfig` local. Sin claves válidas el contador no arranca: nunca vuelve a las claves de prueba públicas de Gurux.
- **Las claves no se imprimen** por el puerto serie (el ejemplo de Gurux mostraba EK y AK en claro al arrancar); solo su huella (4 primeros bytes del SHA-256), que se compara con `tfm.py claves huellas`.
- **System title del cliente 4:** `54 46 4D 00 00 00 00 04` («TFM» + dirección del cliente), fijado en *Security setup*. Con el valor a ceros del ejemplo, Gurux aceptaba cualquier *system title* de cliente.
- **Invocation counter del cliente:** el contador exige que sea mayor o igual que el que espera; la librería lo lee antes con el cliente público (0.0.43.1.0.255), que es para lo que existe ese objeto público. Comprobado que avanza en cada sesión.
- **Liberación protegida:** con la política «autenticado y cifrado», el contador rechaza el RLRQ sin proteger (`service-not-allowed`) y acepta el que lleva la información de usuario cifrada (`useProtectedRelease` en gurux-dlms).

| Prueba (cliente 4) | Resultado |
|---|---|
| Lectura cifrada del reloj, la potencia y la lista de objetos (22 objetos) | ✅ |
| EK errónea · AK errónea · *system title* ajeno | ✅ rechazo con `service-not-allowed / deciphering-error` |
| Lectura del reloj (una petición GET cifrada, ida y vuelta) | ≈ 6 ms, medida exploratoria sin repeticiones |

Pruebas automáticas: `06_pruebas/tests/test_clientes.py` (17 pruebas, todas correctas el 31/10/2026).

## 6. Invocation counters persistentes (implementado el 31/10/2026)

**Problema.** Los dos *invocation counters* vivían en RAM y volvían a su valor inicial al reiniciar: el contador habría repetido IV con la misma clave al cifrar sus respuestas (`[@nist-sp800-38d, p. 20]`) y habría aceptado de nuevo mensajes antiguos del cliente 4. No es un problema del prototipo: un contador real tampoco tiene alimentación garantizada (cortes, actualizaciones de firmware, reinicios del *watchdog*).

**Solución: reserva por bloques en NVS** (almacenamiento clave-valor de ESP-IDF en la partición `nvs` de la flash, que conserva los datos sin alimentación):
- Se guardan dos valores en el espacio `tfm_ic`: `servidor` (IC propio, `settings.base.cipher.invocationCounter`) y `cliente` (IC mínimo aceptado del cliente 4, `minimumInvocationCounter` de *Security setup*, que es lo que publica 0.0.43.1.0.255).
- No se guarda cada valor, sino un **límite reservado** = valor actual + B (B = `CONFIG_TFM_IC_BLOQUE`, 100 por defecto). Se renueva antes y después de cada petición cuando el valor en uso llega a la mitad del bloque.
- Al arrancar se continúa desde los límites guardados. Tras un corte se pierden como mucho B valores, pero ninguno se repite.
- Si la escritura en NVS falla, el contador se detiene (`abort`): sin reserva guardada no se puede garantizar la unicidad del IV.

**Comprobado en la placa (31/10/2026):**

| Momento | IC esperado del cliente | IC del contador |
|---|---|---|
| Antes del reinicio | 16 | 25 |
| Tras el reinicio | 101 | 104 |
| Tras 150 lecturas en una sesión (último usado: cliente 258, contador 259) y reinicio | 351 | 354 |

Un AARQ con un IC ya usado (20) tras el reinicio se rechaza con `service-not-allowed / invocation counter invalid`. El IC del contador se lee de las respuestas cifradas (cabecera de seguridad: etiqueta `cc` *glo-get-response*, control de seguridad `30` y el IC en claro), con `Contador.ic_servidor()`.

**Para P3 (coste):** con B = 100 hay una escritura en NVS por cada 50 mensajes cifrados de cada sentido. El tamaño del bloque es un compromiso entre desgaste de la flash (bloque pequeño) y valores perdidos por corte (bloque grande); con 2³² valores por clave, perder B por reinicio es despreciable. ⏳ Medir el tiempo de `nvs_commit` y buscar en la documentación de Espressif los ciclos de borrado de la flash antes de dar cifras.

**Límite pendiente:** al acercarse a 2³² (agotamiento del IC) hay que renovar las claves; enlaza con `key_transfer` (siguiente paso).

## 7. key_transfer en la placa (implementado el 31/10/2026)

Resuelve las pruebas pendientes (⏳) de `2026-10-28_analisis_claves.md`, sección 1.

**Cómo lo hace Gurux** (`invoke_SecuritySetup()` en `gxinvoke.c` y `server.c`, tras la respuesta al método):
1. Desenvuelve cada clave de la lista (AES *key wrap*) con la KEK vigente **en ese momento**, por orden.
2. Deja la GUEK y la GAK en los campos `guek`/`gak` del objeto *Security setup* y la KEK en `settings.base.kek`.
3. Prepara la respuesta (cifrada aún con las claves antiguas) y **después** copia al cifrado todas las claves no vacías del objeto (GAK, GUEK y GBEK).

**Fallos de Gurux encontrados y corregidos en `servidor_dlms.c`:**
- **Claves públicas por la puerta de atrás.** El objeto *Security setup* se inicializa con las claves de prueba públicas de Gurux (`cosem.c`), y el paso 3 copia todas sus claves, no solo las transferidas. Una transferencia de solo la GUEK habría dejado la AK pública `D0…DF` y la GBEK pública, sin aviso. Ahora el objeto se sincroniza con las claves reales al arrancar y la GBEK queda vacía (no se aplica).
- **Fallo a medias.** Si la segunda clave de la lista no se desenvuelve, la primera ya se había aplicado (estado mixto). Ahora se guarda una copia de la KEK en `svr_preAction` y, si hay error, `svr_postAction` restaura la KEK y las claves del objeto: o se aplican todas o ninguna.
- **Persistencia.** Las claves recibidas no se serializaban y se perdían al reiniciar. Ahora `svr_postAction` las guarda en NVS (espacio `tfm_claves`) **antes** de que el servidor las aplique; si no se pueden guardar, se rechaza la transferencia (`hardware-fault`). Al arrancar, las claves de NVS tienen prioridad sobre las de fábrica del `sdkconfig` («Claves: renovadas (NVS)» en el arranque).
- **Sin difusión:** se rechaza la GBEK (tipo 1); solo se admiten GUEK (0), GAK (2) y KEK (3).

**Orden de la lista:** la KEK nueva debe ir **la última**. Si fuera delante, las claves siguientes se desenvolverían con ella y no con la KEK con la que se envolvieron. La librería (`Contador.key_transfer`) ordena siempre EK, AK, KEK.

**Coherencia cliente-contador:** la librería anota las claves como `pendientes` en el archivo local antes de enviarlas y solo las confirma si el contador responde *success* (si se pierde la respuesta, la clave nueva no se pierde). Tras el cambio, la misma sesión sigue con las claves nuevas, porque el contador las aplica justo después de responder; la liberación protegida ya va con ellas.

**Resultados en la placa (31/10/2026):**

| Prueba | Resultado |
|---|---|
| Renovar EK y AK; leer en la misma sesión y en una nueva | ✅ |
| Reiniciar: el contador arranca con las claves renovadas («Claves: renovadas (NVS)») | ✅ |
| Asociarse con las claves anteriores | ✅ rechazado (`deciphering-error`) |
| Rotar la KEK y después transferir una EK envuelta con la KEK nueva | ✅ aceptada (la KEK nueva está activa) |
| Clave envuelta con una KEK que no es la vigente | ✅ rechazada (`object-class-inconsistent`, 9); claves sin cambios |
| GBEK | ✅ rechazada (9) |
| Fallo a medias (EK correcta + AK con KEK errónea) | ✅ rechazada (9); tampoco se aplica la EK |
| Cliente público | ✅ rechazado (su conformidad no incluye ACTION) |
| Renovación de EK + AK + KEK (`tfm.py renovar --kek`) | ≈ 41 ms de ida y vuelta, incluida la escritura en NVS (medida exploratoria) |

Pruebas: `06_pruebas/tests/test_key_transfer.py` (26 pruebas en total, todas correctas). Cada ejecución renueva de verdad las claves; el archivo local guarda las anteriores en el histórico.

**Implicaciones y limitaciones:**
- La KEK que custodian los custodios es la **vigente en el contador**; tras rotarla, el servicio de renovación debe repartir la nueva (P2).
- **Las claves del `sdkconfig` dejan de ser las vigentes** tras la primera renovación; solo valen si se borra la NVS. **No borrar nunca la partición `nvs`**: el contador volvería a las claves de fábrica y los *invocation counters* empezarían de nuevo, lo que repetiría IV con esas claves.
- NVS guarda las claves **sin cifrar** (no se usa el cifrado de flash ni de NVS del ESP32-S3). Un contador real las guardaría en un elemento seguro o en NVS cifrada: limitación declarada del prototipo.
- La respuesta al `key_transfer` va cifrada con las claves antiguas; si se perdiera, el cliente no sabría si el cambio se aplicó: para eso están las claves pendientes.

## 8. Capturas cifradas frente a sin cifrar (31/10/2026)

Capturas reproducibles con `tfm.py capturar <escenario>` (dumpcap en la interfaz Ethernet, filtro `host 192.0.2.10`), en `06_pruebas/capturas/`: `2026-10-31_lectura-publica`, `2026-10-31_lectura-suite0` y `2026-10-31_key-transfer`. Sustituyen como referencia a las del 29/10, que tenían el fallo del reloj (36 B). Análisis con `analizar_captura.py`.

**Tamaño de APDU (bytes, sin la cabecera wrapper de 8 B):**

| Mensaje | Sin cifrar (cliente 16) | Suite 0 (cliente 4) | Diferencia |
|---|---|---|---|
| AARQ | 31 | 95 | +64 |
| AARE | 43 | 107 | +64 |
| Autenticación HLS (`reply_to_HLS_authentication`), petición / respuesta | — | 51 / 44 | una ida y vuelta más |
| GET del reloj, petición / respuesta | 13 / 18 | 32 / 37 | +19 / +19 |
| GET del LDN, respuesta | 22 | 41 | +19 |
| RLRQ / RLRE (liberación protegida) | 5 / 5 | 42 / 42 | +37 / +37 |
| `key_transfer` de EK + AK, petición / respuesta | — | 94 / 24 | — |

- **+19 B por APDU cifrada:** etiqueta `glo-` (1) + longitud (1) + byte de control de seguridad (1) + *invocation counter* (4) + etiqueta de autenticación GCM (12). ⏳ Citar del Green Book la estructura de la APDU protegida y la longitud de la etiqueta.
- **Coste fijo por sesión cifrada:** +128 B en el establecimiento (AARQ + AARE), +96 B de la autenticación HLS, +74 B de la liberación protegida y una sesión previa con el cliente público para leer el IC (106 B en 3 idas y vueltas). En lecturas cortas pesa más el coste de sesión que el de cada APDU: dato para P3.
- **Las respuestas por bloques se cifran bloque a bloque** (cada bloque es una `glo-get-response` con su IC y su etiqueta).
- **Comprobación de confidencialidad:** el LDN (`TFM0492341443544`) aparece en claro en la captura pública y no en la cifrada; el *system title* del contador sí aparece en la cifrada (viaja en claro en el AARE, como prevé la norma).
- Las latencias de estas capturas incluyen la Wi-Fi y no son medidas de coste criptográfico (una sola ejecución, sin repeticiones).

### Compatibilidad con un cliente estándar: GXDLMSDirector (P2)

Captura `2026-10-31_gxdlmsdirector_suite0.pcapng` (tabla en `07_resultados/2026-10-31_gxdlmsdirector_suite0.csv`). GXDLMSDirector, configurado como cliente 4 con HIGH_GMAC, Suite 0, *Authentication Encryption*, *system title* `54464D0000000004` y lectura automática del IC en 0.0.43.1.0.255:

| Fase | Resultado |
|---|---|
| Lectura del IC con el cliente público (AARQ, GET 0.0.43.1.0.255, RLRQ) | ✅ |
| Asociación cifrada (AARQ 95 B / AARE 107 B) y autenticación HLS | ✅ idéntica en tamaño a la de la librería del TFM |
| 25 lecturas cifradas (todos los atributos del reloj, tres veces, y la potencia con una petición de varias referencias) | ✅ todas correctas (comprobado descifrando la captura) |
| Liberación | ⚠️ GXDLMSDirector envía un RLRQ **sin proteger** (5 B) y el contador responde `exception-response`: con la política «autenticado y cifrado» exige la liberación protegida. La asociación termina igualmente al cerrar el TCP. |

**Incidencias de configuración:**
- Al elegir *High GMAC*, GXDLMSDirector pone por su cuenta la **dirección de cliente 1**; el primer intento falló por tiempo de espera porque el contador no responde a clientes desconocidos (comprobado en la cabecera *wrapper*: origen `0001`). Hay que volver a fijar el cliente 4.
- El archivo `.gxc` guarda las claves **en claro**: los de la Suite 0 están excluidos de Git (`*suite0*.gxc`). Las claves que aparecieron en capturas de pantalla se renovaron a continuación (`tfm.py renovar --kek`).

**Descifrado de capturas:** `06_pruebas/descifrar_captura.py` descifra las APDU `glo-` con las claves del archivo local (vigentes e histórico), lo que demuestra que el tráfico es AES-GCM estándar de la Suite 0 (IV = *system title* + IC; dato autenticado = control de seguridad + AK; etiqueta de 12 B). En la captura de `key_transfer`, aun descifrando la APDU, las claves nuevas siguen envueltas con la KEK: sin la KEK no se obtienen.

## 9. Medida simulada y curva de carga (implementado el 01/11/2026)

- **Medida simulada:** la placa no mide energía. La potencia activa (`1.1.21.25.0.255`, W) sigue un perfil doméstico sintético (base nocturna de unos 250 W, picos a las 8, 14:30 y 21 h, ±10 % de ruido) y la energía activa importada A+ (`1.0.1.8.0.255`, Wh, OBIS estándar) se integra en el tiempo. **Los datos son sintéticos y así se declara en la memoria**; sirven para que la curva tenga tamaño y estructura realistas (métrica de tamaño de APDU).
- **Curva de carga** (`1.0.99.1.0.255`): columnas reloj, energía A+ y potencia; captura alineada al reloj cada `CONFIG_TFM_CURVA_PERIODO_S` (por defecto 60 s para las pruebas; 900 s sería lo realista) y *buffer* FIFO de `CONFIG_TFM_CURVA_FILAS` filas (96 = un día a 15 min), en RAM (se pierde al reiniciar). Una tarea de FreeRTOS captura las filas, con un *mutex* compartido con el servidor DLMS.
- **Registro de eventos** (`1.0.99.98.0.255`): la misma función de captura genérica le añade filas (50 como máximo); el evento de arranque se registra en cuanto el reloj está sincronizado. El método `reset` vacía de verdad el *buffer* (antes solo ponía a cero el contador de filas).
- **Relé** (`0.0.96.3.10.255`): arranca conectado (estado de salida verdadero, control «conectado»), coherente con un contador en servicio; la placa no tiene relé físico.

**Fallo de GuruxDLMS.c 9.0.2608.1701 en el acceso selectivo (`gxget.c`, `getProfileGenericData`):**
- **Selector 2 (por entrada):** la cabecera del *array* solo se escribe si el índice inicial es 0, pero el código lo fuerza antes a 1, así que nunca se escribe; además usa el número de entrada (desde 1) como índice del *array* (desde 0) y excluye la última. Resultado medido: pedir las entradas 1–2 devolvía solo la 2 y sin cabecera (el cliente no podía interpretarla); pedir la 1, nada.
- **Selector 1 (por rango):** no devolvía ninguna fila con límites que las incluían.
- **Solución sin tocar la librería:** acceso selectivo propio en `svr_preRead` para los selectores 1 y 2 (`readProfileSelective`); la lectura completa (selector 0) la sigue haciendo Gurux. Comprobado: por entrada y por rango devuelven exactamente las filas esperadas (`06_pruebas/tests/test_medida.py`, 7 pruebas). **Para P1:** otro defecto de la implementación de referencia, ahora en la interoperabilidad de la lectura de la curva.

**Librería e interfaz:** `Contador.leer_perfil(nombre, desde, hasta, primera, cuantas)`; la interfaz muestra la curva (gráfica de la potencia y tabla) y permite leer todas las filas, las últimas N o los últimos minutos.
