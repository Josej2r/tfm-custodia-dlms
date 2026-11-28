# Custodia distribuida de la KEK (Shamir K-de-N)

Diseño e implementación de la contribución principal del TFM (OE3/OE4, P2–P4). Material directo para el apartado 4.3 de la memoria. Decisiones tomadas con el autor el 01/11/2026.

## Qué se custodia y qué no

- **Se reparte solo la clave maestra (KEK) de cada contador**, la que envuelve las claves globales en `key_transfer`. Las claves globales EK y AK (uso diario) las tiene el *head-end*, como hoy. (Feedback del director, 22/10/2026.)
- Tras el reparto inicial, **la KEK no se guarda en ningún sitio central**: solo existe repartida entre los custodios y se reconstruye, en memoria y durante unos milisegundos, para cada renovación.
- **Copia de laboratorio (decisión del autor):** se guarda aparte una copia de la KEK, fuera de Git (`06_pruebas/claves/kek_laboratorio.json`), solo para recuperar la placa y depurar. **No existiría en producción**; el servicio de renovación nunca la lee.

## Componentes

| Componente | Función | Implementación |
|---|---|---|
| **Custodio** (×N) | Guarda una participación de la KEK de cada contador y solo la entrega al servicio de renovación autenticado | Proceso Python con HTTP (biblioteca estándar); un contenedor Docker por custodio |
| **Servicio de renovación** | Proceso de vida corta: reúne K participaciones, reconstruye la KEK, la verifica, ejecuta `key_transfer` en el contador y la borra | Python; usa la librería `06_pruebas/contador` |
| **Registro de contadores** | Por contador: versión de la KEK, K, N, custodios y **valor de comprobación**. No contiene secretos | JSON en `05_custodia/datos/` |
| **Head-end** | Guarda EK y AK (lecturas). Recibe las claves globales nuevas tras cada renovación | Archivo de claves de `06_pruebas/claves/` |

## Parámetros por defecto

- **K = 3, N = 5**: tolera perder 2 custodios y exige que colaboren 3. Configurable (medidas de P3: K y N variables).
- KEK de **128 bits** (Suite 0) y de **256 bits** (Suite 2). PyCryptodome solo reparte secretos de 16 B: la KEK de 256 bits se reparte como **dos bloques de 16 B, cada uno con su polinomio y el mismo K-de-N**, y la participación de cada custodio concatena las dos con el mismo índice (implementado el 07/11/2026, `custodia/reparto.py`). En la custodia, la KEK de la Suite 2 de un contador se identifica como `LDN-s2` (`id_custodia`), separada de la de la Suite 0: `tfm_custodia.py --placa contador1 --suite 2 repartir|renovar|renovar-participaciones`.

## Canal servicio ↔ custodio: solo simétrico

Coherente con la hipótesis del TFM: sin clave pública en ningún punto, así que no hay riesgo de «capturar ahora, descifrar después» sobre las participaciones en tránsito (riesgo que señala `brendel2017`, p. 2, para canales cifrados clásicos).

- Cada custodio comparte con el servicio de renovación una **clave pre-compartida (PSK) de 256 bits**. De ella se derivan con HKDF-SHA-256 dos subclaves independientes: `k_aut` (autenticación) y `k_cif` (cifrado).
- El transporte es HTTP sin TLS: **la protección va en los propios mensajes**, como en DLMS.

**Petición de una participación (reto-respuesta):**
1. Servicio → custodio: `GET /reto`. El custodio devuelve un reto aleatorio `rc` (16 B), de un solo uso y con caducidad.
2. Servicio → custodio: `POST /participacion` con `contador`, `version`, un reto propio `rs` (16 B) y `mac = HMAC-SHA-256(k_aut, "obtener" ‖ id_custodio ‖ contador ‖ version ‖ rc ‖ rs)`.
3. El custodio comprueba el MAC (comparación en tiempo constante), consume `rc` y responde con la participación cifrada: `AES-256-GCM(k_cif, nonce aleatorio, datos autenticados = id_custodio ‖ contador ‖ version ‖ rc ‖ rs)`.

Así se autentican **las dos partes**: solo el servicio conoce `k_aut` para pedir, y solo el custodio legítimo puede producir un cifrado GCM válido con `k_cif` ligado a `rs`. Un mensaje capturado no sirve para repetirlo (retos de un solo uso).

**Guardar participaciones (reparto inicial y tras rotar la KEK):** mismo esquema con la operación `"guardar"`; la participación viaja cifrada con `k_cif`. Las participaciones nuevas entran como **pendientes** y solo pasan a vigentes cuando el servicio confirma que el contador aceptó la KEK nueva (`"confirmar"`); si el `key_transfer` falla, se descartan (`"descartar"`). Así nunca se mezclan participaciones de dos versiones de la KEK.

## Almacén cifrado de cada custodio (21/11/2026)

Cada custodio guarda sus participaciones en `participaciones.cif`: el JSON `{contador: {"vigente", "pendiente"}}` cifrado con AES-256-GCM (nonce aleatorio de 12 B en cada escritura) y `"TFM-ALMACEN-v1|" ‖ id_custodio` como dato autenticado.

- **La clave (32 B) no está en el directorio del custodio.** En local, `datos/claves_almacen/cN.key`; en Docker, un secreto por contenedor montado en `/run/secrets/almacen.key`, aparte del volumen `/datos`. Una copia del volumen o de una copia de seguridad no revela la participación.
- El dato autenticado liga el archivo al custodio: el almacén de c1 no se acepta en c2.
- Un archivo alterado o una clave errónea hacen fallar el arranque, o la petición con 500 (queda en `auditoria.log`); el servicio sigue con los demás custodios.
- **Migración:** `tfm_custodia.py cifrar-almacen` crea las claves que falten y cifra los `participaciones.json` del formato anterior, que se borran. Hecho con los datos del banco el 21/11/2026: las cuatro KEK (dos placas, Suite 0 y Suite 2) se reconstruyen con su valor de comprobación. El borrado del JSON no garantiza que no quede en el disco; una `renovar-participaciones` posterior deja inservibles esas copias.

## Detección de participaciones falsas: valor de comprobación

PyCryptodome no detecta una participación alterada: reconstruye otra KEK sin avisar (nota del 28/10/2026).

- Al repartir se guarda en el registro `vc = HMAC-SHA-256(KEK, "TFM-VC" ‖ contador ‖ version)`. No revela la KEK (HMAC con la KEK como clave).
- Tras reconstruir, el servicio recalcula `vc` y lo compara. Si no coincide, prueba **otras combinaciones de K custodios** (como mucho C(5,3) = 10) hasta encontrar una válida, e identifica a los custodios cuya participación nunca aparece en una combinación válida.
- Una participación falsa no compromete la confidencialidad: sin la KEK correcta, el contador rechazaría la clave envuelta (*key wrap* comprueba la integridad). Sin el valor de comprobación, el coste sería la **disponibilidad**.

## Flujo de renovación

1. Leer el registro del contador (versión, custodios, `vc`).
2. Pedir participaciones a los custodios hasta reunir K válidas (se saltan los que no responden).
3. Reconstruir la KEK en un `bytearray` y verificar `vc`. **Empieza la ventana de exposición.**
4. Abrir sesión como cliente 4 con EK y AK del *head-end* y ejecutar `key_transfer` con EK y AK nuevas (y opcionalmente una KEK nueva) envueltas con la KEK reconstruida.
5. Sobrescribir la KEK en memoria. **Termina la ventana de exposición** (se mide).
6. Entregar EK y AK nuevas al *head-end*. Si se rotó la KEK: repartirla como pendiente **antes** del paso 4 y confirmar después.

## Renovación de las participaciones (`renovar-participaciones`)

Reparte **la misma KEK** con un polinomio nuevo, sin tocar el contador (shamir1979, p. 613). Cubre el compromiso gradual de custodios: un adversario tiene que reunir K participaciones dentro de un mismo periodo entre renovaciones (herzberg1995, p. 340).

1. Reunir K participaciones y reconstruir la KEK, como en la renovación.
2. Calcular en local las participaciones nuevas y el `vc` de la versión siguiente, y **borrar la KEK antes de enviar nada**.
3. Guardar las nuevas como pendientes en los N custodios (si alguno falla, se descartan en todos) y confirmarlas: cada custodio sustituye la vigente, y la antigua desaparece.

La versión del registro identifica el **reparto**, no la KEK: sube al rotar la KEK y al renovar las participaciones. Las participaciones de dos repartos no se combinan (`tests/test_custodios.py`). La variante sin reconstrucción (reparto proactivo de Herzberg) queda como trabajo futuro: necesita comunicación entre custodios y reparto verificable, que suele basarse en el logaritmo discreto (nist-ir8214, pp. 9, 12).

Primera ejecución con la placa (06/11/2026, custodios locales): 316 ms en total, 60 mensajes HTTP y 6 285 B, ventana de exposición de la KEK de 0,1 ms. La renovación de EK y AK posterior reconstruyó la KEK con las participaciones nuevas (versión 5) y el contador la aceptó.

## Métricas que produce (P3)

Ventana de exposición de la KEK (ms), latencia de cada fase (participaciones, reconstrucción, `key_transfer`), mensajes y bytes intercambiados con los custodios, comparado con el modelo centralizado (KEK leída de un almacén único).

## Limitaciones declaradas (P4)

- **Nodo que reconstruye:** durante la ventana de exposición, quien comprometa el servicio de renovación obtiene la KEK. Además, el servicio guarda las PSK de todos los custodios: comprometerlo permite pedir participaciones. Mitigaciones: registro de auditoría en cada custodio, límite de peticiones y, en producción, autorización independiente por custodio (control dual).
- **Borrado en Python:** no se puede garantizar que no queden copias de la KEK en memoria (objetos inmutables, copias internas de las bibliotecas; `mitre-cwe226`). Se usa `bytearray` y sobrescritura, y un proceso de vida corta.
- **Colusión de K custodios:** reconstruyen la KEK. Es la hipótesis de confianza del esquema.
- **Pérdida de N − K + 1 custodios:** se pierde la KEK y el contador solo se puede recuperar fuera de banda.
- **Clave del almacén en el mismo equipo:** el almacén de cada custodio va cifrado (abajo), pero quien comprometa el equipo del custodio lee también su clave. En producción estaría en un HSM o un TPM. El cifrado tampoco impide restaurar una copia antigua del almacén (no hay contador de versiones protegido).

## Uso

Desde la raíz del repositorio, con el entorno del proyecto:

```powershell
.venv\Scripts\python 05_custodia\tfm_custodia.py iniciar          # PSK, claves del almacén y directorios de 5 custodios (una vez)
.venv\Scripts\python 05_custodia\tfm_custodia.py cifrar-almacen   # solo para custodios creados antes del 21/11/2026
.venv\Scripts\python 05_custodia\tfm_custodia.py custodios        # los 5 custodios en un proceso local (o Docker, abajo)
.venv\Scripts\python 05_custodia\tfm_custodia.py repartir         # traspaso inicial: la KEK pasa a los custodios
.venv\Scripts\python 05_custodia\tfm_custodia.py renovar [--kek] [--csv 07_resultados\<archivo>.csv]
.venv\Scripts\python 05_custodia\tfm_custodia.py estado
.venv\Scripts\python -m pytest 05_custodia\tests -v               # 44 pruebas, sin placa ni Docker
```

Con Docker (un contenedor por custodio, cada uno en su red): `docker compose -f 05_custodia/docker-compose.yml up -d --build`. Usan los mismos datos (`05_custodia/datos/custodios/cN` y, como secreto, `datos/claves_almacen/cN.key`) y puertos (127.0.0.1:8701–8705) que el modo local; no arrancar los dos a la vez.

`05_custodia/datos/` está fuera de Git: contiene las PSK, las claves del almacén y las participaciones cifradas.

## Resultados (01/11/2026, placa real, custodios locales)

Primera ejecución completa del flujo con la placa (`07_resultados/2026-11-01_renovaciones_custodia.csv`): reparto inicial de la KEK (3 de 5), renovación de EK y AK, rotación de la KEK (versión 2) y renovación posterior con la KEK nueva. El contador siguió respondiendo con las claves renovadas en todos los casos.

| Renovación | Participaciones (3 custodios) | `key_transfer` (sesión DLMS completa) | Ventana de exposición de la KEK | Total |
|---|---|---|---|---|
| EK + AK, KEK borrada **después** de la sesión (primer diseño) | 52,9 ms · 12 mensajes · 1 221 B | 148,4 ms | **148,4 ms** | 201,3 ms |
| EK + AK + rotación de la KEK, primer diseño | 53,1 ms · 52 mensajes · 5 471 B | 175,7 ms | **256,9 ms** | 367,4 ms |
| EK + AK, KEK borrada **antes** de la sesión (diseño final) | 47,2 ms · 12 mensajes · 1 221 B | 147,9 ms | **1,2 ms** | 196,3 ms |
| EK + AK + rotación de la KEK, diseño final | 89,9 ms · 52 mensajes · 5 471 B | 190,4 ms | **1,7 ms** | 353,5 ms |

**Mejora de diseño encontrada al medir:** envolver las claves nuevas con la KEK es un cálculo local (AES *key wrap*). Reconstruir la KEK, envolver, **borrarla** y solo después abrir la sesión DLMS reduce su ventana de exposición de 150–260 ms (dependiente de la Wi-Fi) a menos de 2 ms, sin cambiar nada en el contador (`Contador.envolver()`).

Mediciones exploratorias de una sola ejecución; las latencias de red incluyen la Wi-Fi del contador. La campaña de medidas de P3 (repeticiones, K y N variables, centralizado frente a distribuido) queda para después de la Entrega 2.

### Con Docker (01/11/2026)

Cinco contenedores `tfm-custodio:1` (`python:3.12.10-slim` + PyCryptodome), con los mismos datos que el modo local (`07_resultados/2026-11-01_renovaciones_custodia_docker.csv`):

| Prueba | Resultado |
|---|---|
| Renovación EK + AK | ✅ participaciones 74 ms, ventana de la KEK 1,2 ms, total 303 ms |
| Rotación de la KEK (versión 3 → 4) | ✅ ventana 2,2 ms; los contenedores escriben en su volumen |
| Dos custodios parados (c1, c4) | ✅ renueva con c2, c3 y c5; **reunir las participaciones tarda 4,1 s** |
| Tres custodios parados | ✅ falla: solo 2 participaciones (K = 3) |
| Aislamiento | ✅ c1 no resuelve ni alcanza a c2; proceso sin privilegios (uid 999); sistema de archivos de solo lectura salvo `/datos` |

**Estrategias para pedir las participaciones (01/11/2026):** `--estrategia secuencial` pide solo K, de una en una; `--estrategia paralela` (por defecto) pide a los N a la vez y usa las K primeras válidas, sin esperar a los custodios lentos o caídos. Con la placa y Docker (`07_resultados/2026-11-01_estrategias_custodia.csv`, una ejecución de cada):

| Estrategia | 5 custodios activos | c1 y c4 parados |
|---|---|---|
| Secuencial | 64,6 ms · 12 mensajes · 1 221 B | 4 129,6 ms · 12 mensajes |
| Paralela | 81,7 ms · 20 mensajes · 2 035 B | 78,5 ms · 12 mensajes |

La paralela elimina la espera por custodios caídos (unas 50 veces más rápida en ese caso) a cambio de hasta N/K veces más mensajes con todos activos: compromiso entre latencia, disponibilidad y coste de comunicación que la campaña de P3 medirá con repeticiones. Las respuestas de los custodios que llegan tarde se descartan; los mensajes de los caídos no se cuentan (la conexión no llega a establecerse).
