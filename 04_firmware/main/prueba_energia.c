/*
 * Energía por operación de E1 (apartado 3.2.3): ráfagas de cifrados AES-GCM marcadas con una señal.
 *
 * Con CONFIG_TFM_ENERGIA se ejecuta al arrancar, antes de iniciar la Wi-Fi, como E1. El contador pone
 * CONFIG_TFM_ENERGIA_GPIO a 1 durante cada ráfaga y a 0 entre ráfagas. La placa medidora (04_firmware/
 * medidor) integra la energía del INA219 solo mientras la señal está a 1; las dos placas comparten GND.
 *
 * Variantes (las mismas operaciones que E1, con 256 B por cifrado):
 *   reposo       la CPU duerme (vTaskDelay) durante la ráfaga: consumo base del sistema;
 *   espera       espera activa con la CPU ocupada sin cifrar: referencia para aislar el cifrado;
 *   mbedtls-128, mbedtls-256, gurux-128, gurux-256: CONFIG_TFM_ENERGIA_OPERACIONES cifrados seguidos.
 * Las variantes se alternan en cada ronda para que la deriva (temperatura, alimentación) las afecte por
 * igual. Dentro de una ráfaga no se cede la CPU: dura alrededor de 1 s, por debajo del watchdog (5 s).
 *
 * Formato de las líneas (las recoge 06_pruebas/medir_energia.py):
 *   EN,INICIO,<rondas>,<operaciones>,<bytes por operación>,<GPIO>
 *   EN,R,<índice de la ráfaga>,<variante>,<operaciones>,<duración en µs>
 *   EN,FIN
 * Las claves y datos son aleatorios y no corresponden a ningún despliegue real.
 */
#include <stdio.h>
#include <inttypes.h>
#include <string.h>
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/gcm.h"
#include "sdkconfig.h"
#include "ciphering.h"

#ifdef CONFIG_TFM_ENERGIA

static const char *TAG = "energia";

#define TAM_DATOS    256
#define TAM_IV       12
#define TAM_ETIQUETA 12
#define GPIO_MARCA   ((gpio_num_t)CONFIG_TFM_ENERGIA_GPIO)

typedef enum { REPOSO, ESPERA, MBEDTLS_128, MBEDTLS_256, GURUX_128, GURUX_256, N_VARIANTES } variante_t;
static const char *NOMBRES[N_VARIANTES] = {"reposo", "espera", "mbedtls-128", "mbedtls-256", "gurux-128", "gurux-256"};

static uint8_t clave[32], iv[TAM_IV], entrada[TAM_DATOS], salida[TAM_DATOS], etiqueta[TAM_ETIQUETA];
static unsigned char ek[32], ak[32], titulo[8], trabajo[TAM_DATOS + 64];

/* Duración de las ráfagas sin cifrado: la de una ráfaga típica de cifrado (≈ 1 s). */
#define DURACION_REFERENCIA_US 1000000

static int rafaga_mbedtls(unsigned bits, int n)
{
    mbedtls_gcm_context gcm;
    mbedtls_gcm_init(&gcm);
    int ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, clave, bits);
    for (int i = 0; i < n && ret == 0; i++)
    {
        memcpy(iv + TAM_IV - 4, &i, 4);   /* IV distinto en cada operación */
        ret = mbedtls_gcm_crypt_and_tag(&gcm, MBEDTLS_GCM_ENCRYPT, TAM_DATOS, iv, TAM_IV,
                                        NULL, 0, entrada, salida, TAM_ETIQUETA, etiqueta);
    }
    mbedtls_gcm_free(&gcm);
    return ret;
}

static int rafaga_gurux(DLMS_SECURITY_SUITE suite, int n, uint32_t *ic)
{
    const int tam = suite == DLMS_SECURITY_SUITE_V2 ? 32 : 16;
    ciphering cifrado;
    cip_init(&cifrado);
    cifrado.security = DLMS_SECURITY_AUTHENTICATION_ENCRYPTION;
    cifrado.suite = suite;
    bb_clear(&cifrado.authenticationKey);
    bb_set(&cifrado.authenticationKey, ak, tam);
    gxByteBuffer k, datos;
    bb_attach(&k, ek, tam, tam);
    int ret = 0;
    for (int i = 0; i < n && ret == 0; i++)
    {
        memcpy(trabajo, entrada, TAM_DATOS);   /* cip_encrypt cifra en el mismo búfer */
        bb_attach(&datos, trabajo, TAM_DATOS, sizeof(trabajo));
        ret = cip_encrypt(&cifrado, DLMS_SECURITY_AUTHENTICATION_ENCRYPTION, DLMS_COUNT_TYPE_PACKET,
                          ++*ic, 0xC8, titulo, &k, &datos);
    }
    cip_clear(&cifrado);
    return ret;
}

static int rafaga(variante_t v, int n, uint32_t *ic)
{
    switch (v)
    {
    case REPOSO:      vTaskDelay(pdMS_TO_TICKS(DURACION_REFERENCIA_US / 1000)); return 0;
    case ESPERA:      esp_rom_delay_us(DURACION_REFERENCIA_US); return 0;
    case MBEDTLS_128: return rafaga_mbedtls(128, n);
    case MBEDTLS_256: return rafaga_mbedtls(256, n);
    case GURUX_128:   return rafaga_gurux(DLMS_SECURITY_SUITE_V0, n, ic);
    case GURUX_256:   return rafaga_gurux(DLMS_SECURITY_SUITE_V2, n, ic);
    default:          return -1;
    }
}

void ejecutar_energia(void)
{
    const int n = CONFIG_TFM_ENERGIA_OPERACIONES;
    const int rondas = CONFIG_TFM_ENERGIA_RONDAS;
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << GPIO_MARCA,
        .mode = GPIO_MODE_OUTPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&cfg));
    gpio_set_level(GPIO_MARCA, 0);
    esp_fill_random(clave, sizeof(clave));
    esp_fill_random(iv, sizeof(iv));
    esp_fill_random(entrada, sizeof(entrada));
    esp_fill_random(ek, sizeof(ek));
    esp_fill_random(ak, sizeof(ak));
    esp_fill_random(titulo, sizeof(titulo));

    ESP_LOGI(TAG, "Energía: %d rondas de %d variantes, %d operaciones por ráfaga, marca en GPIO%d "
             "(no reiniciar hasta «EN,FIN»)", rondas, N_VARIANTES, n, CONFIG_TFM_ENERGIA_GPIO);
    vTaskDelay(pdMS_TO_TICKS(CONFIG_TFM_ENERGIA_PAUSA_MS));
    printf("EN,INICIO,%d,%d,%d,%d\n", rondas, n, TAM_DATOS, CONFIG_TFM_ENERGIA_GPIO);
    fflush(stdout);

    uint32_t ic = 0;
    int indice = 0;
    for (int r = 0; r < rondas; r++)
    {
        for (int v = 0; v < N_VARIANTES; v++)
        {
            const int ops = (v == REPOSO || v == ESPERA) ? 0 : n;
            vTaskDelay(pdMS_TO_TICKS(CONFIG_TFM_ENERGIA_PAUSA_MS));   /* señal a 0: el medidor informa */
            gpio_set_level(GPIO_MARCA, 1);
            int64_t t0 = esp_timer_get_time();
            int ret = rafaga((variante_t)v, ops, &ic);
            int64_t t1 = esp_timer_get_time();
            gpio_set_level(GPIO_MARCA, 0);
            if (ret != 0)
            {
                ESP_LOGE(TAG, "%s falló (%d)", NOMBRES[v], ret);
            }
            printf("EN,R,%d,%s,%d,%" PRId64 "\n", ++indice, NOMBRES[v], ops, t1 - t0);
            fflush(stdout);
        }
    }
    vTaskDelay(pdMS_TO_TICKS(CONFIG_TFM_ENERGIA_PAUSA_MS));
    printf("EN,FIN\n");
    fflush(stdout);
}

#else

void ejecutar_energia(void)
{
}

#endif /* CONFIG_TFM_ENERGIA */
