/*
 * Experimento E1 del TFM (apartado 3.2.3): latencia de cifrar una APDU con AES-GCM-128 y AES-GCM-256.
 *
 * Con CONFIG_TFM_E1 se ejecuta al arrancar, antes de iniciar la Wi-Fi, para que la pila de red no
 * interrumpa las medidas. Hay cuatro variantes: AES-GCM con mbedTLS directo y con cip_encrypt de
 * Gurux (la vía que cifra las APDU reales), cada una con clave de 128 y de 256 bits.
 *
 * Cada operación se mide por separado con el contador de ciclos de la CPU. Los tiempos se guardan
 * en PSRAM y se envían por el puerto serie al terminar, para que el envío no altere la medida.
 * Lo recoge y analiza 06_pruebas/medir_e1.py. Formato de las líneas:
 *   E1,INICIO,<repeticiones>,<calentamiento>,<frecuencia de la CPU en Hz>,<bytes por operación>
 *   E1,DATOS,<variante>,<índice de la primera>,<ciclos>;<ciclos>;...
 *   E1,FIN
 * Las claves y datos son aleatorios y no corresponden a ningún despliegue real.
 */
#include <stdio.h>
#include <inttypes.h>
#include <string.h>
#include "esp_cpu.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_private/esp_clk.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/gcm.h"
#include "sdkconfig.h"
#include "ciphering.h"

#ifdef CONFIG_TFM_E1

static const char *TAG = "e1";

#define TAM_DATOS        256   /* bytes cifrados por operación, como en prueba_aes.c */
#define TAM_IV           12
#define TAM_ETIQUETA     12
#define CALENTAMIENTO    100   /* operaciones previas que no se guardan (cachés y acelerador) */
#define VALORES_POR_LINEA 50
/* Cada cuántas operaciones o líneas se cede la CPU: sin ello, la tarea inactiva no se ejecuta y
 * salta el watchdog de tareas (5 s). La pausa queda fuera de la zona cronometrada. */
#define CEDER_CADA       1000
#define LINEAS_POR_PAUSA 20

static void enviar(const char *variante, const uint32_t *ciclos, int n)
{
    for (int i = 0; i < n; i += VALORES_POR_LINEA)
    {
        printf("E1,DATOS,%s,%d,", variante, i);
        for (int j = i; j < n && j < i + VALORES_POR_LINEA; j++)
        {
            printf(j == i ? "%" PRIu32 : ";%" PRIu32, ciclos[j]);
        }
        printf("\n");
        if ((i / VALORES_POR_LINEA) % LINEAS_POR_PAUSA == LINEAS_POR_PAUSA - 1)
        {
            fflush(stdout);
            vTaskDelay(1);
        }
    }
    fflush(stdout);
}

static int medir_mbedtls(unsigned bits, uint32_t *ciclos, int n)
{
    static uint8_t clave[32], iv[TAM_IV], entrada[TAM_DATOS], salida[TAM_DATOS], etiqueta[TAM_ETIQUETA];
    esp_fill_random(clave, sizeof(clave));
    esp_fill_random(iv, sizeof(iv));
    esp_fill_random(entrada, sizeof(entrada));
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    int ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, clave, bits);
    for (int i = -CALENTAMIENTO; i < n && ret == 0; i++)
    {
        /* IV distinto en cada operación, como el invocation counter de DLMS. */
        memcpy(iv + TAM_IV - 4, &i, 4);
        uint32_t t0 = esp_cpu_get_cycle_count();
        ret = mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, TAM_DATOS, iv, TAM_IV,
                                        NULL, 0, entrada, salida, TAM_ETIQUETA, etiqueta);
        uint32_t t1 = esp_cpu_get_cycle_count();
        if (i >= 0)
        {
            ciclos[i] = t1 - t0;
        }
        if (i % CEDER_CADA == CEDER_CADA - 1)
        {
            vTaskDelay(1);
        }
    }
    mbedtls_gcm_free(&gcm);
    return ret;
}

static int medir_gurux(DLMS_SECURITY_SUITE suite, uint32_t *ciclos, int n)
{
    const int tam = suite == DLMS_SECURITY_SUITE_V2 ? 32 : 16;
    static unsigned char ek[32], ak[32], titulo[8], datos[TAM_DATOS], trabajo[TAM_DATOS + 64];
    esp_fill_random(ek, sizeof(ek));
    esp_fill_random(ak, sizeof(ak));
    esp_fill_random(titulo, sizeof(titulo));
    esp_fill_random(datos, sizeof(datos));
    ciphering cifrado;
    cip_init(&cifrado);
    cifrado.security = DLMS_SECURITY_AUTHENTICATION_ENCRYPTION;
    cifrado.suite = suite;   /* el parche de Gurux elige AES-128 o AES-256 según la suite */
    bb_clear(&cifrado.authenticationKey);
    bb_set(&cifrado.authenticationKey, ak, tam);
    gxByteBuffer clave, entrada;
    bb_attach(&clave, ek, tam, tam);
    int ret = 0;
    for (int i = -CALENTAMIENTO; i < n && ret == 0; i++)
    {
        memcpy(trabajo, datos, TAM_DATOS);
        bb_attach(&entrada, trabajo, TAM_DATOS, sizeof(trabajo));
        uint32_t t0 = esp_cpu_get_cycle_count();
        ret = cip_encrypt(&cifrado, DLMS_SECURITY_AUTHENTICATION_ENCRYPTION, DLMS_COUNT_TYPE_PACKET,
                          (uint32_t)(i + CALENTAMIENTO + 1), 0xC8, titulo, &clave, &entrada);
        uint32_t t1 = esp_cpu_get_cycle_count();
        if (i >= 0)
        {
            ciclos[i] = t1 - t0;
        }
        if (i % CEDER_CADA == CEDER_CADA - 1)
        {
            vTaskDelay(1);
        }
    }
    cip_clear(&cifrado);
    return ret;
}

void ejecutar_e1(void)
{
    const int n = CONFIG_TFM_E1_REPETICIONES;
    uint32_t *ciclos = heap_caps_malloc(n * sizeof(uint32_t), MALLOC_CAP_SPIRAM);
    if (ciclos == NULL)
    {
        ESP_LOGE(TAG, "Sin memoria para %d medidas", n);
        return;
    }
    ESP_LOGI(TAG, "Experimento E1: %d repeticiones por variante (no reiniciar hasta «E1,FIN»)", n);
    printf("E1,INICIO,%d,%d,%" PRIu32 ",%d\n", n, CALENTAMIENTO, (uint32_t)esp_clk_cpu_freq(), TAM_DATOS);
    int ret;
    if ((ret = medir_mbedtls(128, ciclos, n)) == 0) enviar("mbedtls-128", ciclos, n);
    else ESP_LOGE(TAG, "mbedtls-128 falló (%d)", ret);
    if ((ret = medir_mbedtls(256, ciclos, n)) == 0) enviar("mbedtls-256", ciclos, n);
    else ESP_LOGE(TAG, "mbedtls-256 falló (%d)", ret);
    if ((ret = medir_gurux(DLMS_SECURITY_SUITE_V0, ciclos, n)) == 0) enviar("gurux-128", ciclos, n);
    else ESP_LOGE(TAG, "gurux-128 falló (%d)", ret);
    if ((ret = medir_gurux(DLMS_SECURITY_SUITE_V2, ciclos, n)) == 0) enviar("gurux-256", ciclos, n);
    else ESP_LOGE(TAG, "gurux-256 falló (%d)", ret);
    printf("E1,FIN\n");
    fflush(stdout);
    heap_caps_free(ciclos);
}

#else

void ejecutar_e1(void)
{
}

#endif /* CONFIG_TFM_E1 */
