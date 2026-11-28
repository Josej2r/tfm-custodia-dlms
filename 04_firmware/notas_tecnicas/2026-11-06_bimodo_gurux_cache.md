# Los dos modos de la vía de Gurux en E1: conflicto en la caché de instrucciones

*06/11/2026. Diagnóstico del experimento E1 (`main/prueba_e1.c`, `06_pruebas/medir_e1.py`). Datos resumidos en `07_resultados/2026-11-06_e1_diagnostico_cache.csv`. Pendiente de decidir si entra en la memoria.*

## Qué se observó

En la medida de E1 (commit `be29f73`, 10 000 cifrados de 256 B por variante), el cifrado con `cip_encrypt` de Gurux tenía dos valores habituales, separados unos 3,6 µs:

| Variante | Modo rápido | Modo lento | Operaciones en el modo lento |
|---|---|---|---|
| Gurux, Suite 0 (AES-128) | 216,7 µs | 220,3 µs | 52 % |
| Gurux, Suite 2 (AES-256) | 226,8 µs | 230,3 µs | 53 % |

Los dos modos se **alternaban de una operación a la siguiente**: en el 95 % de las parejas consecutivas, una caía en cada modo. La alternancia se desfasaba de vez en cuando, con dos o tres operaciones seguidas en el mismo modo. Con mbedTLS directo no había dos modos: solo la cola lenta del *tick* de FreeRTOS, a 100 Hz, que afecta al 1,5 % de las operaciones, la proporción que corresponde a su duración.

## Hipótesis descartadas

Una alternancia tan regular indica un estado que cambia en cada llamada. Las variantes de diagnóstico, temporales y fuera del commit, descartaron estas causas:

1. **El contador de invocaciones.** Con el contador fijo, la vía de Gurux da el mismo resultado que con el contador variable.
2. **La carga de la clave en cada operación**, que Gurux hace y la medida de mbedTLS directo no. `mbedtls_gcm_setkey` solo cuesta 2,08 µs y no alterna. mbedTLS con inicialización, carga de la clave y liberación en cada operación tampoco alterna (189,40 µs).
3. **El orden de ejecución de las variantes.** Con el mismo orden de la medida (mbedTLS-128, mbedTLS-256, Gurux-128, Gurux-256) y un binario con las funciones de diagnóstico añadidas, Gurux deja de alternar.

## Causa: la posición del código y la caché de instrucciones

El efecto depende del binario, no de la lógica de la prueba. El ESP32-S3 ejecuta el código desde la flash a través de una caché de instrucciones, que en la configuración por defecto de ESP-IDF tiene 16 KB, 8 vías y líneas de 32 B (`CONFIG_ESP32S3_INSTRUCTION_CACHE_16KB`). Cuatro ejecuciones lo muestran:

| Binario | Caché de instrucciones | Gurux-128 (mediana) | Alternancia |
|---|---|---|---|
| `prueba_e1.c` original (medida E1) | 16 KB | 220,26 µs | 95 % |
| El mismo, recompilado (repetición) | 16 KB | 220,34 µs | 93 % |
| Con funciones de diagnóstico añadidas (el resto del código se desplaza) | 16 KB | 214,78 µs | 9 % |
| `prueba_e1.c` original | **32 KB** | 214,72 µs | 5 % |

La alternancia se reproduce con el mismo binario y desaparece al desplazar el código o al duplicar la caché, sin cambiar el código. La explicación compatible con los cuatro casos es un **conflicto en la caché de instrucciones**: el código que recorre una llamada a `cip_encrypt` (Gurux, `tfm_gcmCrypt`, el GCM de mbedTLS y el controlador AES de ESP-IDF) ocupa, en ese binario, más líneas de las que caben en algunos conjuntos de la caché de 16 KB. Las llamadas consecutivas se expulsan el código unas a otras de forma alterna. Con 32 KB, o con otra distribución del código, el código de la llamada cabe y el efecto desaparece. Incluso el modo rápido de la medida (216,7 µs) es unos 2 µs más lento que la caché sin conflictos (214,7 µs), así que también tenía fallos de caché.

mbedTLS directo no se ve afectado porque su bucle ejecuta menos código: no pasa por Gurux ni carga la clave en cada operación.

## Qué no cambia: la comparación de E1

La diferencia entre AES-128 y AES-256 es la misma con y sin el conflicto:

| Caché | Gurux, Suite 0 | Gurux, Suite 2 | Diferencia |
|---|---|---|---|
| 16 KB (medida E1) | 220,26 µs | 230,30 µs | +10,04 µs (+4,6 %) |
| 32 KB | 214,72 µs | 224,77 µs | +10,05 µs (+4,7 %) |

Lo que se desplaza es el valor absoluto, unos 5 µs (un 2,5 %), según cómo queden el código y la caché en cada binario. Para la memoria, la conclusión de E1 (AES-256 cuesta unos 10 µs más por mensaje de 256 B) no depende de este efecto.

## Consecuencias para las medidas

- Los valores absolutos de la vía de Gurux solo son comparables entre medidas hechas con el **mismo binario**. Al comparar configuraciones (por ejemplo, AES por hardware frente a software), hay que medirlas en una misma compilación o declarar esta variabilidad.
- La caché de 32 KB da tiempos más estables, a cambio de 16 KB menos de SRAM interna. La medida de E1 se mantiene con la configuración por defecto (16 KB), que es la que tendría un firmware sin ajustar; si se quiere, puede repetirse con 32 KB como comprobación.

## Lo que no se ha comprobado

- Qué funciones concretas entran en conflicto. Se podría ver con el mapa de enlazado (`build/contador_tfm.map`) y las direcciones de las funciones de la llamada, o forzando ese código en IRAM (`IRAM_ATTR`), que no pasa por la caché.
- Si el efecto aparece en el servidor DLMS completo, donde entre dos cifrados se ejecuta mucho más código (red, Gurux, objetos). Lo previsible es que allí la caché esté más «fría» y el coste sea mayor y más variable que en el bucle de E1, que mide el caso más favorable.
