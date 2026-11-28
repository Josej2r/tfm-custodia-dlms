# Firmware del contador (prototipo DLMS/COSEM)

Servidor DLMS/COSEM sobre Wi-Fi + TCP/IP (*wrapper*, puerto 4059) para la placa ESP32-S3-DevKitC-1 v1.1 (módulo WROOM-1-N16R8), con ESP-IDF v5.5.6 y GuruxDLMS.c.

## Estructura

| Ruta | Contenido |
|---|---|
| `main/servidor_dlms.c` | Servidor DLMS, derivado del ejemplo oficial de Gurux para ESP32 (cambios documentados en su cabecera) |
| `main/prueba_aes.c` | Prueba de hardware y medida exploratoria de AES-GCM-128/256 al arrancar |
| `main/Kconfig.projbuild` | Menú «Contador TFM»: red Wi-Fi, contraseña y puerto DLMS |
| `components/gurux_dlms/` | Componente ESP-IDF que compila la librería |
| `external/GuruxDLMS.c/` | Submódulo Git de GuruxDLMS.c, fijado en la versión 9.0.2608.1701 |
| `sdkconfig.defaults` | Configuración versionada: flash 16 MB QIO, PSRAM Octal 80 MHz, CPU 240 MHz, AES por hardware, particiones |
| `partitions.csv` | Tabla de particiones con la zona `storage` donde el servidor guarda su configuración |

El `sdkconfig` generado **no se versiona**: contiene la red y la contraseña del Wi-Fi.

## Uso

En un terminal de VS Code:

```powershell
. C:\Espressif\tools\Microsoft.v5.5.6.PowerShell_profile.ps1   # activa ESP-IDF en este terminal
cd 04_firmware
idf.py menuconfig              # solo la primera vez: «Contador TFM» → red y contraseña Wi-Fi (2,4 GHz)
idf.py build
idf.py -p COM3 flash monitor   # graba y muestra los mensajes (salir: Ctrl+])
```

Tras clonar el repositorio en otro equipo: `git submodule update --init` para descargar GuruxDLMS.c.

## Conexión de un cliente DLMS

El contador muestra su IP al arrancar («Meter IP Address»). Parámetros del cliente (GXDLMSDirector o la librería Python de Gurux):

| Parámetro | Valor |
|---|---|
| Medio / interfaz | TCP/IP · *Wrapper* · puerto 4059 |
| Referencias | Nombre lógico (LN) |
| Dirección del servidor | 1 |
| Cliente público (sin autenticación ni cifrado; solo LDN, SAP, reloj e *invocation counter*) | 16 |
| Cliente *head-end* (HIGH_GMAC, Suite 0 cifrada y autenticada; acceso completo y `key_transfer`) | 4 |

**Claves (31/10/2026):** el contador ya no usa las claves de prueba públicas de Gurux. EK, AK y KEK (AES-128, Suite 0) y el *system title* del cliente 4 se leen del `sdkconfig` local (menú «Contador TFM»; no está en Git). Se generan en el ordenador con `.venv\Scripts\python 06_pruebas\tfm.py claves generar` y `tfm.py claves sdkconfig` da las líneas que hay que poner en `04_firmware/sdkconfig`. Sin claves válidas el contador no arranca. Al arrancar no imprime las claves, solo su huella (4 primeros bytes del SHA-256), que debe coincidir con `tfm.py claves huellas`. Si el `sdkconfig` se pierde, las claves siguen en `06_pruebas/claves/claves_local.json`, que conviene guardar en una copia de seguridad.

## Al retomar el trabajo otro día

- **El firmware se queda grabado en la placa.** Al conectarla por USB arranca sola, se conecta al Wi-Fi y abre el servidor DLMS; no hay que volver a grabarla. Su configuración DLMS se guarda en la partición `storage` de la flash.
- **IP fija del contador: `192.0.2.10`**, reservada en el router (DHCP estático) para la MAC `02:00:00:00:00:0a` desde el 18/10/2026. Si alguna vez no responde, comprobarla con `idf.py -p COM3 monitor`, pulsando **RST** en la placa y buscando «Meter IP Address».
- **El puerto COM puede cambiar** si se enchufa en otro USB del ordenador: comprobarlo en el Administrador de dispositivos («Dispositivo serie USB») y sustituir `COM3` en los comandos.
- **Usar siempre el conector «UART»** de la placa (el mismo que hoy).
- **Activar ESP-IDF en cada terminal nuevo:** `. C:\Espressif\tools\Microsoft.v5.5.6.PowerShell_profile.ps1`, o usar *ESP-IDF: Open ESP-IDF Terminal*.
- **La red Wi-Fi y las claves están en `sdkconfig`**, que no se publica: tras clonar el repositorio, configurarlas con `idf.py menuconfig` → «Contador TFM».
- **GXDLMSDirector con la Suite 0 (cliente 4):** *Authentication* = High GMAC y, **después**, volver a poner *Client Address* = 4 (GXDLMSDirector cambia a 1 al elegir High GMAC). En *Secured Connections*: *Security* = AuthenticationEncryption, Suite0, *System title* `54464D0000000004`, *Block Cipher Key* y *Authentication Key* = `ek` y `ak` de `vigentes` en `06_pruebas/claves/claves_local.json`, e *Invocation Counter* → *Read Automatically* con `0.0.43.1.0.255`. Guardar como `06_pruebas/gxdlmsdirector/contador_tfm_suite0.gxc` (excluido de Git: guarda las claves en claro). Tras cada renovación (`tfm_custodia.py renovar` o `tfm.py renovar-lab`) hay que actualizar las claves. Al desconectar, el contador rechaza la liberación sin proteger de GXDLMSDirector (`exception-response`); es esperado.
- **GXDLMSDirector:** guardar el dispositivo (*File → Save*) en `06_pruebas/gxdlmsdirector/contador_tfm.gxc` para no tener que configurarlo de nuevo.

## Licencia

GuruxDLMS.c se distribuye bajo **GNU GPL v2**, y `servidor_dlms.c` deriva de su ejemplo, por lo que el firmware queda sujeto a la GPL v2. No hay problema mientras el repositorio sea privado; si se publicara, tendría que hacerse bajo la misma licencia.

## Estado (18/10/2026)

- [x] ESP-IDF instalado; placa comprobada (16 MB flash, 8 MB PSRAM)
- [x] Servidor DLMS sobre Wi-Fi: lectura de objetos COSEM desde el ordenador comprobada
- [x] Corregido un fallo del ejemplo de Gurux (la KEK apuntaba a memoria liberada)
- [x] Sincronización de la hora por SNTP (29/10/2026): servidor en «Contador TFM» → «Servidor NTP» (por defecto `pool.ntp.org`), resincroniza cada hora; el reloj trabaja en UTC (`time_zone` = 0). Al leerlo, la librería Python de Gurux lo muestra convertido a la hora local del ordenador.
- [x] Corregida la respuesta de `clock.time` (31/10/2026): se codificaba dos veces (36 B); ahora `svr_preRead()` marca el valor como ya codificado (`e->byteArray = 1`) y la Get-Response ocupa 18 B (4 B de cabecera + `09 0c` + 12 B de fecha).
- [x] Identidad propia de la placa (31/10/2026): *system title* `TFM` + 5 últimos bytes de la MAC Wi-Fi (`54 46 4D 72 A1 D6 3B D8`) y LDN `TFM0492341443544`; el cifrado usa ese *system title* (antes, `ABCDEFGH`). La identidad no se guarda en `storage`: se recalcula en cada arranque. Al cambiar lo que se serializa (objetos o atributos guardados) hay que borrar `storage` **después** de grabar: `idf.py -p COM3 flash` y luego `python -m esptool --chip esp32s3 -p COM3 erase_region 0x210000 0x10000`. En orden inverso, el borrado reinicia la placa con el firmware anterior, que vuelve a guardar su estructura antigua; el nuevo la carga a medias y el guardado falla en cada arranque (`saveObjects failed: 258`). Decisiones y matriz de permisos: `notas_tecnicas/2026-10-31_clientes_y_system_title.md`.
- [x] Clientes y permisos (31/10/2026): se eliminan los clientes 17 (LOW) y 18 (HIGH); el cliente HIGH_GMAC pasa de 1 a 4. El público (16) solo ve y lee 5 objetos; el resto le devuelve `read-write-denied`. Un atributo inexistente devuelve `object-undefined` (antes `hardware-fault`). Resultados en la nota técnica del 31/10/2026.
- [x] **Suite 0 (AES-128-GCM) como caso principal** (31/10/2026): claves propias, cliente 4 con HIGH_GMAC y política «autenticado y cifrado». Comprobado: lectura cifrada del reloj, la potencia y la lista de objetos; rechazo (`deciphering-error`) con EK, AK o *system title* del cliente erróneos; liberación protegida obligatoria (la liberación sin proteger da `service-not-allowed`). Pruebas: `06_pruebas/tests/test_clientes.py`.
- [x] *Invocation counters* persistentes (31/10/2026): el propio del contador y el que espera del cliente 4 se guardan en NVS (espacio `tfm_ic`) con reserva por bloques de `CONFIG_TFM_IC_BLOQUE` valores (100 por defecto, menú «Contador TFM»). Tras un reinicio continúan desde el límite reservado: se saltan valores, pero nunca se repiten. Comprobado con reinicios y con un IC ya usado, que el contador rechaza. Prueba: `test_ic_no_retrocede_tras_reinicio` (reinicia la placa por COM3; `-m "not reinicio"` la omite).
- [x] `key_transfer` (31/10/2026): renovación de EK, AK y KEK con la Suite 0, persistente en NVS (espacio `tfm_claves`), con vuelta atrás si falla a medias y sin GBEK. Corregido un fallo de Gurux que habría aplicado las claves públicas de prueba tras una transferencia parcial. Desde el ordenador: `tfm_custodia.py renovar [--kek]` (con los custodios; `tfm.py renovar-lab` sin ellos, solo en el laboratorio). **No borrar la partición `nvs`**: el contador volvería a las claves de fábrica del `sdkconfig` y reiniciaría los *invocation counters*. Detalle: nota técnica del 31/10/2026, sección 7.
- [ ] Suite 2 solo simétrica (AES-256-GCM) como refuerzo: exige corregir `cip_decryptKey()` de Gurux para AES-256 *key wrap*
- [x] AES-GCM acelerado (01/11/2026): AES de bloque por hardware (enganche de Gurux, `CONFIG_TFM_AES_HARDWARE`) y AES-GCM delegado en mbedTLS con una copia parcheada de `ciphering.c` (`CONFIG_TFM_GCM_MBEDTLS`), sin tocar el submódulo. Cifrar 256 B: **3 514 µs → 229 µs** (15 veces más rápido; mbedTLS directo: 154,5 µs). Detalle, parche y comprobaciones en `components/gurux_dlms/README.md`.
- [x] Objetos del contador (01/11/2026): potencia y energía A+ simuladas (perfil doméstico sintético), curva de carga con captura periódica alineada al reloj (`CONFIG_TFM_CURVA_PERIODO_S`, 60 s para pruebas; 900 s realista) y FIFO de `CONFIG_TFM_CURVA_FILAS` filas, registro de eventos con filas y relé conectado al arrancar. Acceso selectivo propio (por rango y por entrada) porque el de Gurux falla. Detalle: nota técnica del 31/10/2026, sección 9. Tras grabar este firmware por primera vez hubo que borrar `storage` (registro nuevo).
