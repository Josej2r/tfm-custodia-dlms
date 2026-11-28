/*
 * LED RGB de estado del contador (TFM). La ESP32-S3-DevKitC-1 lleva un LED direccionable WS2812:
 * en GPIO38 según la guía de la v1.1 y en GPIO48 en la v1.0 y en muchas placas compatibles
 * (CONFIG_TFM_LED_GPIO). Se maneja con el periférico RMT de ESP-IDF, sin componentes externos.
 *
 * Colores, de mayor a menor prioridad:
 *   - azul: durante un segundo tras un key_transfer aceptado (renovación de claves);
 *   - verde: mientras hay una sesión DLMS abierta;
 *   - rojo: suministro desconectado de forma remota (objeto Disconnect control);
 *   - apagado: en reposo con el suministro conectado.
 *
 * Con CONFIG_TFM_LED desactivada, las funciones no hacen nada: así se mide la energía sin el LED.
 */

#include <stdbool.h>
#include "sdkconfig.h"

#ifdef CONFIG_TFM_LED

#include <string.h>
#include "driver/rmt_tx.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define TAG "ESTADO_LED"
#define GPIO_LED CONFIG_TFM_LED_GPIO   // 38 según la guía de la DevKitC-1 v1.1; 48 en la v1.0 y en muchas compatibles
#define RESOLUCION_HZ 10000000      // 10 MHz: un tick = 0,1 µs
#define BRILLO 24                   // de 255: suficiente para verlo sin deslumbrar

static rmt_channel_handle_t canal = NULL;
static rmt_encoder_handle_t codificador = NULL;
static SemaphoreHandle_t cerrojo = NULL;
static esp_timer_handle_t temporizador = NULL;
static bool sesion = false, desconectado = false, renovacion = false;

// Envía un color al WS2812 (orden de los bytes: verde, rojo, azul).
static void enviar(uint8_t r, uint8_t g, uint8_t b)
{
    uint8_t grb[3] = {g, r, b};
    rmt_transmit_config_t cfg = {.loop_count = 0};
    if (rmt_transmit(canal, codificador, grb, sizeof(grb), &cfg) == ESP_OK)
    {
        rmt_tx_wait_all_done(canal, 50);
    }
}

static void actualizar(void)
{
    if (canal == NULL)
    {
        return;
    }
    xSemaphoreTake(cerrojo, portMAX_DELAY);
    if (renovacion)
        enviar(0, 0, BRILLO);
    else if (sesion)
        enviar(0, BRILLO, 0);
    else if (desconectado)
        enviar(BRILLO, 0, 0);
    else
        enviar(0, 0, 0);
    xSemaphoreGive(cerrojo);
}

static void fin_renovacion(void *arg)
{
    renovacion = false;
    actualizar();
}

void led_iniciar(bool suministro_desconectado)
{
    rmt_tx_channel_config_t cfg_canal = {
        .gpio_num = GPIO_LED,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = RESOLUCION_HZ,
        .mem_block_symbols = 64,
        .trans_queue_depth = 4,
    };
    // Tiempos del WS2812: «0» = 0,3 µs alto + 0,9 µs bajo; «1» = 0,9 µs alto + 0,3 µs bajo.
    rmt_bytes_encoder_config_t cfg_codificador = {
        .bit0 = {.level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9},
        .bit1 = {.level0 = 1, .duration0 = 9, .level1 = 0, .duration1 = 3},
        .flags.msb_first = 1,
    };
    esp_timer_create_args_t cfg_temporizador = {.callback = fin_renovacion, .name = "led_renovacion"};
    if (rmt_new_tx_channel(&cfg_canal, &canal) != ESP_OK || rmt_new_bytes_encoder(&cfg_codificador, &codificador) != ESP_OK ||
        rmt_enable(canal) != ESP_OK || esp_timer_create(&cfg_temporizador, &temporizador) != ESP_OK)
    {
        ESP_LOGW(TAG, "no se pudo iniciar el LED de estado");
        canal = NULL;
        return;
    }
    cerrojo = xSemaphoreCreateMutex();
    desconectado = suministro_desconectado;
    actualizar();                    // apaga el color que pudiera quedar de un programa anterior
    ESP_LOGI(TAG, "LED de estado en GPIO%d", GPIO_LED);
}

void led_sesion(bool activa)
{
    sesion = activa;
    actualizar();
}

void led_desconectado(bool si)
{
    desconectado = si;
    actualizar();
}

void led_renovacion(void)
{
    if (canal == NULL)
    {
        return;
    }
    renovacion = true;
    actualizar();
    esp_timer_stop(temporizador);
    esp_timer_start_once(temporizador, 1000 * 1000);
}

#else

void led_iniciar(bool suministro_desconectado) { (void)suministro_desconectado; }
void led_sesion(bool activa) { (void)activa; }
void led_desconectado(bool si) { (void)si; }
void led_renovacion(void) {}

#endif
