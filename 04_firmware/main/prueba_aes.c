/*
 * Prueba inicial del prototipo de contador (TFM). Se llama desde app_main (servidor_dlms.c).
 *
 * 1. Comprueba el hardware: chip, flash y PSRAM detectados.
 * 2. Mide el tiempo de cifrado autenticado AES-GCM con claves de 128 y 256 bits
 *    (mbedTLS), con una carga similar a una APDU DLMS: es la primera medida para P3.
 * 3. Mide el AES-GCM-128 de GuruxDLMS.c, el que cifra de verdad las APDU, con el AES de bloque
 *    por hardware o por software según CONFIG_TFM_AES_HARDWARE.
 *
 * Las claves y datos de esta prueba son aleatorios y no corresponden a ningún despliegue real.
 */
#include <stdio.h>
#include <inttypes.h>
#include "esp_chip_info.h"
#include "esp_flash.h"
#include "esp_psram.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "mbedtls/gcm.h"
#include "sdkconfig.h"
#include "ciphering.h"
#include <string.h>

#ifdef CONFIG_TFM_AES_HARDWARE
#define CONFIG_TFM_AES_HARDWARE_TEXTO "hardware"
#else
#define CONFIG_TFM_AES_HARDWARE_TEXTO "software"
#endif

static const char *TAG = "contador_tfm";

#define TAM_DATOS    256   /* bytes cifrados por operacion (orden de magnitud de una APDU) */
#define TAM_IV       12    /* IV de 96 bits, como en DLMS/COSEM */
#define TAM_ETIQUETA 12    /* etiqueta de autenticación de 96 bits, como en DLMS/COSEM */
#define REPETICIONES 1000

static void mostrar_hardware(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t tam_flash = 0;
    esp_flash_get_size(NULL, &tam_flash);

    ESP_LOGI(TAG, "Chip ESP32-S3, %d nucleos, revision v%d.%d",
             chip.cores, chip.revision / 100, chip.revision % 100);
    ESP_LOGI(TAG, "Flash: %" PRIu32 " MB", tam_flash / (1024 * 1024));
    ESP_LOGI(TAG, "PSRAM: %u MB", (unsigned)(esp_psram_get_size() / (1024 * 1024)));
    ESP_LOGI(TAG, "Memoria interna libre: %u KB",
             (unsigned)(heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024));
}

static void medir_aes_gcm(unsigned bits_clave)
{
    uint8_t clave[32], iv[TAM_IV], entrada[TAM_DATOS], salida[TAM_DATOS], etiqueta[TAM_ETIQUETA];
    esp_fill_random(clave, sizeof(clave));
    esp_fill_random(iv, sizeof(iv));
    esp_fill_random(entrada, sizeof(entrada));

    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    if (mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, clave, bits_clave) != 0) {
        ESP_LOGE(TAG, "No se pudo cargar la clave de %u bits", bits_clave);
        mbedtls_gcm_free(&gcm);
        return;
    }

    int64_t inicio = esp_timer_get_time();
    for (int i = 0; i < REPETICIONES; i++) {
        iv[TAM_IV - 1] = (uint8_t)i;   /* IV distinto en cada invocación */
        mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, TAM_DATOS, iv, TAM_IV,
                                  NULL, 0, entrada, salida, TAM_ETIQUETA, etiqueta);
    }
    int64_t total_us = esp_timer_get_time() - inicio;
    mbedtls_gcm_free(&gcm);

    ESP_LOGI(TAG, "AES-GCM-%u: %d cifrados de %d bytes en %lld us -> %.1f us por operacion",
             bits_clave, REPETICIONES, TAM_DATOS, total_us, (double)total_us / REPETICIONES);
}

/* AES-GCM-128 de Gurux sobre la misma carga: cifrado autenticado de una APDU (cip_encrypt). */
static void medir_gcm_gurux(void)
{
    static unsigned char ek[16], ak[16], titulo[8], datos[TAM_DATOS], trabajo[TAM_DATOS + 64];
    esp_fill_random(ek, sizeof(ek));
    esp_fill_random(ak, sizeof(ak));
    esp_fill_random(titulo, sizeof(titulo));
    esp_fill_random(datos, sizeof(datos));
    ciphering cifrado;
    cip_init(&cifrado);
    cifrado.security = DLMS_SECURITY_AUTHENTICATION_ENCRYPTION;
    bb_clear(&cifrado.authenticationKey);
    bb_set(&cifrado.authenticationKey, ak, sizeof(ak));
    gxByteBuffer clave, entrada;
    bb_attach(&clave, ek, sizeof(ek), sizeof(ek));
    int64_t inicio = esp_timer_get_time();
    int ret = 0;
    for (int i = 0; i < REPETICIONES && ret == 0; i++) {
        memcpy(trabajo, datos, TAM_DATOS);
        bb_attach(&entrada, trabajo, TAM_DATOS, sizeof(trabajo));
        ret = cip_encrypt(&cifrado, DLMS_SECURITY_AUTHENTICATION_ENCRYPTION, DLMS_COUNT_TYPE_PACKET,
                          (uint32_t)i + 1, 0xC8, titulo, &clave, &entrada);
    }
    int64_t total_us = esp_timer_get_time() - inicio;
    cip_clear(&cifrado);
    if (ret != 0) {
        ESP_LOGE(TAG, "cip_encrypt de Gurux falló (%d)", ret);
        return;
    }
    ESP_LOGI(TAG, "AES-GCM-128 de Gurux (AES de bloque por %s): %d cifrados de %d bytes en %lld us -> %.1f us por operacion",
             CONFIG_TFM_AES_HARDWARE_TEXTO, REPETICIONES, TAM_DATOS, total_us, (double)total_us / REPETICIONES);
}

void ejecutar_prueba_inicial(void)
{
    ESP_LOGI(TAG, "=== Prototipo de contador TFM: prueba inicial ===");
    mostrar_hardware();
    medir_aes_gcm(128);
    medir_aes_gcm(256);
    medir_gcm_gurux();
    ESP_LOGI(TAG, "=== Prueba terminada ===");
}
