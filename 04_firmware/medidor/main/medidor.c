/*
 * Medidor de energía del banco de pruebas (placa C): lee un INA219 por I2C e integra la energía que
 * consume el contador (placa A) durante cada ráfaga que este marca en su GPIO7 (llega a GPIO10 de esta placa).
 *
 * Conexiones (06_pruebas/energia/README.md): INA219 en I2C (SDA GPIO5, SCL GPIO6, dirección 0x40),
 * alimentado desde el 3V3 de esta placa; la señal de A llega a CONFIG_MEDIDOR_GPIO_MARCA, con GND común.
 * El INA219 mide la caída en la resistencia de derivación (shunt) que hay en la línea VBUS de la placa A.
 *
 * Mientras la señal está a 1, una tarea lee sin pausa la tensión del shunt y la del bus y acumula la
 * potencia; al bajar la señal envía la media y la energía de la ráfaga (potencia media × duración).
 * La duración se toma de las marcas de tiempo de los flancos, capturadas en la interrupción.
 * Sin sensor, informa igualmente de la duración, lo que permite probar la sincronización.
 *
 * LED RGB (WS2812 en GPIO48, como en el contador): verde con el sensor detectado, ámbar sin sensor y
 * azul mientras mide una ráfaga. El consumo de esta placa no entra en la medida, que es la de la placa A.
 *
 * Formato de las líneas (las recoge 06_pruebas/medir_energia.py):
 *   MED,INICIO,<sensor 0|1>,<shunt en mΩ>,<GPIO de la marca>
 *   MED,<ráfaga>,<duración en µs>,<muestras>,<tensión media en mV>,<corriente media en mA>,
 *       <potencia media en mW>,<energía en µJ>,<muestras con desbordamiento>,<lecturas I2C con error>,
 *       <lecturas descartadas por tensión de bus 0>
 */
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include "driver/gpio.h"
#include "driver/i2c.h"
#include "driver/rmt_tx.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static const char *TAG = "medidor";

#define INA219_DIRECCION   0x40
#define INA219_CONFIG      0x00
#define INA219_SHUNT       0x01
#define INA219_BUS         0x02
/* Configuración: bus de 16 V, PGA /2 (±80 mV en el shunt: hasta 800 mA con 0,1 Ω), conversiones de
 * 12 bits sin promediar (532 µs cada una, hoja de datos p. 5) y modo continuo de shunt y bus. */
#define INA219_CFG_VALOR   ((0u << 13) | (1u << 11) | (3u << 7) | (3u << 3) | 7u)

#define I2C_PUERTO I2C_NUM_0
static bool hay_sensor;
static TaskHandle_t tarea_muestreo;
static volatile int64_t t_subida, t_bajada;
static volatile bool activo;

/* ---- LED de estado (WS2812 por RMT; tiempos y orden GRB como en 04_firmware/main/estado_led.c) ---- */
#define BRILLO 24
static rmt_channel_handle_t canal_led;
static rmt_encoder_handle_t codificador_led;

static void led(uint8_t r, uint8_t g, uint8_t b)
{
    if (canal_led == NULL)
    {
        return;
    }
    uint8_t grb[3] = {g, r, b};
    rmt_transmit_config_t cfg = {.loop_count = 0};
    if (rmt_transmit(canal_led, codificador_led, grb, sizeof(grb), &cfg) == ESP_OK)
    {
        rmt_tx_wait_all_done(canal_led, 50);
    }
}

static void led_reposo(void)
{
    if (hay_sensor)
        led(0, BRILLO, 0);                /* verde: listo para medir */
    else
        led(BRILLO, BRILLO / 3, 0);       /* ámbar: sin sensor, solo duración */
}

static void iniciar_led(void)
{
    rmt_tx_channel_config_t cfg_canal = {
        .gpio_num = CONFIG_MEDIDOR_GPIO_LED,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = 10000000,
        .mem_block_symbols = 64,
        .trans_queue_depth = 4,
    };
    rmt_bytes_encoder_config_t cfg_codificador = {
        .bit0 = {.level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9},
        .bit1 = {.level0 = 1, .duration0 = 9, .level1 = 0, .duration1 = 3},
        .flags.msb_first = 1,
    };
    if (rmt_new_tx_channel(&cfg_canal, &canal_led) != ESP_OK ||
        rmt_new_bytes_encoder(&cfg_codificador, &codificador_led) != ESP_OK || rmt_enable(canal_led) != ESP_OK)
    {
        ESP_LOGW(TAG, "no se pudo iniciar el LED");
        canal_led = NULL;
    }
}

static void IRAM_ATTR al_cambiar_marca(void *arg)
{
    int64_t ahora = esp_timer_get_time();
    BaseType_t despertar = pdFALSE;
    if (gpio_get_level((gpio_num_t)CONFIG_MEDIDOR_GPIO_MARCA))
    {
        if (!activo)
        {
            t_subida = ahora;
            activo = true;
            vTaskNotifyGiveFromISR(tarea_muestreo, &despertar);
        }
    }
    else if (activo)
    {
        t_bajada = ahora;
        activo = false;
    }
    portYIELD_FROM_ISR(despertar);
}

/* I2C con el controlador clásico de ESP-IDF (driver/i2c.h). El 13/11/2026, con el controlador nuevo
 * (i2c_master.h, ESP-IDF 5.5.6) y el sensor bien conectado (pull-ups de 10 kΩ en el módulo), solo
 * funcionaba la primera transacción tras un sondeo sin respuesta: las siguientes devolvían
 * ESP_ERR_INVALID_STATE aunque se esperara entre ellas. 100 kHz por los cables Dupont. */
static esp_err_t sondear(uint8_t direccion);

/* Con este montaje, las transacciones con el sensor fallan una sí y una no (13/11/2026, con los dos
 * controladores y a 100 y 20 kHz), y la que sigue a un fallo funciona. Un sondeo a una dirección
 * vacía antes de cada transacción provoca ese fallo inofensivo. */
#define DIRECCION_VACIA 0x77

static esp_err_t leer_registro(uint8_t reg, uint16_t *valor)
{
    uint8_t datos[2] = {0, 0};
#if CONFIG_MEDIDOR_SONDEO_PREVIO
    sondear(DIRECCION_VACIA);
#endif
    esp_err_t err = i2c_master_write_read_device(I2C_PUERTO, INA219_DIRECCION, &reg, 1, datos, 2,
                                                 pdMS_TO_TICKS(50));
    *valor = (uint16_t)((datos[0] << 8) | datos[1]);
    return err;
}

static esp_err_t escribir_registro(uint8_t reg, uint16_t valor)
{
    uint8_t datos[3] = {reg, (uint8_t)(valor >> 8), (uint8_t)valor};
#if CONFIG_MEDIDOR_SONDEO_PREVIO
    sondear(DIRECCION_VACIA);
#endif
    return i2c_master_write_to_device(I2C_PUERTO, INA219_DIRECCION, datos, sizeof(datos), pdMS_TO_TICKS(50));
}

static void iniciar_bus(int sda, int scl)
{
    i2c_config_t conf = {
        .mode = I2C_MODE_MASTER,
        .sda_io_num = sda,
        .scl_io_num = scl,
        .sda_pullup_en = GPIO_PULLUP_ENABLE,   /* el módulo del INA219 ya lleva las suyas */
        .scl_pullup_en = GPIO_PULLUP_ENABLE,
        .master.clk_speed = 100000,
    };
    ESP_ERROR_CHECK(i2c_param_config(I2C_PUERTO, &conf));
    ESP_ERROR_CHECK(i2c_driver_install(I2C_PUERTO, I2C_MODE_MASTER, 0, 0, 0));
}

static esp_err_t sondear(uint8_t direccion)
{
    i2c_cmd_handle_t c = i2c_cmd_link_create();
    i2c_master_start(c);
    i2c_master_write_byte(c, (uint8_t)(direccion << 1) | I2C_MASTER_WRITE, true);
    i2c_master_stop(c);
    esp_err_t err = i2c_master_cmd_begin(I2C_PUERTO, c, pdMS_TO_TICKS(20));
    i2c_cmd_link_delete(c);
    return err;
}

/* Ayuda a montar el sensor: si no responde en 0x40, busca cualquier dispositivo I2C con los pines
 * configurados y con SDA y SCL intercambiados. Distingue un módulo con A0/A1 puenteados (otra
 * dirección) de un cableado cruzado o sin contacto. */
static int buscar_i2c(const char *caso)
{
    int encontrados = 0;
    for (uint8_t a = 0x08; a < 0x78; a++)
    {
        if (sondear(a) == ESP_OK)
        {
            ESP_LOGW(TAG, "diagnóstico (%s): responde un dispositivo en 0x%02x", caso, a);
            encontrados++;
        }
    }
    if (!encontrados)
    {
        ESP_LOGW(TAG, "diagnóstico (%s): no responde ningún dispositivo", caso);
    }
    return encontrados;
}

static void probar_variantes_lectura(void)
{
    const uint32_t velocidades[] = {100000, 20000};
    for (int v = 0; v < 2; v++)
    {
        ESP_ERROR_CHECK(i2c_driver_delete(I2C_PUERTO));
        i2c_config_t conf = {.mode = I2C_MODE_MASTER, .sda_io_num = CONFIG_MEDIDOR_GPIO_SDA,
                             .scl_io_num = CONFIG_MEDIDOR_GPIO_SCL, .sda_pullup_en = GPIO_PULLUP_ENABLE,
                             .scl_pullup_en = GPIO_PULLUP_ENABLE, .master.clk_speed = velocidades[v]};
        ESP_ERROR_CHECK(i2c_param_config(I2C_PUERTO, &conf));
        ESP_ERROR_CHECK(i2c_driver_install(I2C_PUERTO, I2C_MODE_MASTER, 0, 0, 0));
        uint16_t val;
        esp_err_t a = leer_registro(INA219_CONFIG, &val);
        ESP_LOGW(TAG, "variante a %" PRIu32 " Hz, puntero y lectura seguidos: %s, 0x%04x", velocidades[v],
                 esp_err_to_name(a), val);
        uint8_t reg = INA219_CONFIG, d[2] = {0, 0};
        esp_err_t w = i2c_master_write_to_device(I2C_PUERTO, INA219_DIRECCION, &reg, 1, pdMS_TO_TICKS(50));
        esp_err_t r = i2c_master_read_from_device(I2C_PUERTO, INA219_DIRECCION, d, 2, pdMS_TO_TICKS(50));
        ESP_LOGW(TAG, "variante a %" PRIu32 " Hz, puntero (%s) y lectura aparte (%s): 0x%02x%02x", velocidades[v],
                 esp_err_to_name(w), esp_err_to_name(r), d[0], d[1]);
        esp_err_t r2 = i2c_master_read_from_device(I2C_PUERTO, INA219_DIRECCION, d, 2, pdMS_TO_TICKS(50));
        ESP_LOGW(TAG, "variante a %" PRIu32 " Hz, solo lectura (puntero ya en 0): %s, 0x%02x%02x", velocidades[v],
                 esp_err_to_name(r2), d[0], d[1]);
    }
}

static void diagnosticar_i2c(void)
{
    probar_variantes_lectura();
    ESP_LOGW(TAG, "diagnóstico: nivel en reposo SDA (GPIO%d) = %d, SCL (GPIO%d) = %d (1 = correcto)",
             CONFIG_MEDIDOR_GPIO_SDA, gpio_get_level((gpio_num_t)CONFIG_MEDIDOR_GPIO_SDA),
             CONFIG_MEDIDOR_GPIO_SCL, gpio_get_level((gpio_num_t)CONFIG_MEDIDOR_GPIO_SCL));
    buscar_i2c("SDA y SCL como en la configuración");
    ESP_ERROR_CHECK(i2c_driver_delete(I2C_PUERTO));
    iniciar_bus(CONFIG_MEDIDOR_GPIO_SCL, CONFIG_MEDIDOR_GPIO_SDA);
    if (buscar_i2c("SDA y SCL intercambiados"))
    {
        ESP_LOGW(TAG, "diagnóstico: los cables de SDA y SCL están cruzados; intercambiarlos en el INA219");
    }
    ESP_ERROR_CHECK(i2c_driver_delete(I2C_PUERTO));
}

static void iniciar_sensor(void)
{
    iniciar_bus(CONFIG_MEDIDOR_GPIO_SDA, CONFIG_MEDIDOR_GPIO_SCL);
    uint16_t leido = 0;
    esp_err_t err = ESP_FAIL;
    for (int intento = 1; intento <= 3 && err != ESP_OK; intento++)
    {
        err = leer_registro(INA219_CONFIG, &leido);
        ESP_LOGI(TAG, "lectura %d del registro de configuración: %s, valor 0x%04x", intento,
                 esp_err_to_name(err), leido);
    }
    if (err != ESP_OK)
    {
        ESP_LOGW(TAG, "No responde ningún INA219 en 0x%02x: solo se mide la duración de las ráfagas",
                 INA219_DIRECCION);
        diagnosticar_i2c();
        return;
    }
    uint16_t comprobado = 0;
    hay_sensor = escribir_registro(INA219_CONFIG, INA219_CFG_VALOR) == ESP_OK &&
                 leer_registro(INA219_CONFIG, &comprobado) == ESP_OK && comprobado == INA219_CFG_VALOR;
    ESP_LOGI(TAG, "INA219 %s (configuración escrita 0x%04x, leída 0x%04x)",
             hay_sensor ? "configurado" : "no configurable", INA219_CFG_VALOR, comprobado);
    if (hay_sensor)
    {
        int bien = 0;
        uint16_t v;
        for (int k = 0; k < 100; k++)
        {
            bien += leer_registro(INA219_SHUNT, &v) == ESP_OK && leer_registro(INA219_BUS, &v) == ESP_OK;
        }
        ESP_LOGI(TAG, "lecturas seguidas de shunt y bus: %d de 100 correctas", bien);
    }
}

static void muestrear(void *arg)
{
    const double shunt_ohm = CONFIG_MEDIDOR_SHUNT_MILIOHMIOS / 1000.0;
    int rafaga = 0;
    for (;;)
    {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        led(0, 0, BRILLO);                    /* azul: midiendo */
        double suma_v = 0, suma_i = 0, suma_p = 0;
        int muestras = 0, desbordes = 0, errores = 0, descartadas = 0;
        while (activo)
        {
            if (!hay_sensor)
            {
                vTaskDelay(1);
                continue;
            }
            uint16_t shunt, bus;
            if (leer_registro(INA219_SHUNT, &shunt) != ESP_OK || leer_registro(INA219_BUS, &bus) != ESP_OK)
            {
                errores++;
                continue;
            }
            /* La tensión de bus nunca es 0 en este montaje (VBUS de la placa A, o el 3V3 de la prueba con
             * carga): una lectura de 0 es una transacción I2C corrupta que el controlador dio por buena
             * (13/11/2026), y se descarta. */
            if ((bus >> 3) == 0)
            {
                descartadas++;
                continue;
            }
            const double v_shunt = (int16_t)shunt * 10e-6;   /* LSB de 10 µV */
            const double v_bus = (bus >> 3) * 4e-3;           /* LSB de 4 mV */
            const double i = v_shunt / shunt_ohm;
            suma_v += v_bus;
            suma_i += i;
            suma_p += v_bus * i;
            desbordes += bus & 1;                             /* OVF: fuera de rango */
            muestras++;
        }
        led_reposo();
        const double dur_us = (double)(t_bajada - t_subida);
        rafaga++;
        if (muestras > 0)
        {
            const double p = suma_p / muestras;
            printf("MED,%d,%.0f,%d,%.1f,%.2f,%.2f,%.1f,%d,%d,%d\n", rafaga, dur_us, muestras,
                   suma_v / muestras * 1e3, suma_i / muestras * 1e3, p * 1e3, p * dur_us, desbordes, errores,
                   descartadas);
        }
        else
        {
            printf("MED,%d,%.0f,0,nan,nan,nan,nan,0,%d,%d\n", rafaga, dur_us, errores, descartadas);
        }
        fflush(stdout);
    }
}

void app_main(void)
{
    iniciar_led();
    iniciar_sensor();
    led_reposo();                             /* sustituye el color que dejara un programa anterior */
    xTaskCreatePinnedToCore(muestrear, "muestreo", 4096, NULL, 10, &tarea_muestreo, 1);
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << CONFIG_MEDIDOR_GPIO_MARCA,
        .mode = GPIO_MODE_INPUT,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,   /* a 0 si el contador está desconectado */
        .intr_type = GPIO_INTR_ANYEDGE,
    };
    ESP_ERROR_CHECK(gpio_config(&cfg));
    ESP_ERROR_CHECK(gpio_install_isr_service(0));
    ESP_ERROR_CHECK(gpio_isr_handler_add((gpio_num_t)CONFIG_MEDIDOR_GPIO_MARCA, al_cambiar_marca, NULL));
    printf("MED,INICIO,%d,%d,%d\n", hay_sensor, CONFIG_MEDIDOR_SHUNT_MILIOHMIOS, CONFIG_MEDIDOR_GPIO_MARCA);
    fflush(stdout);
#if CONFIG_MEDIDOR_MONITOR
    /* Una lectura por segundo en reposo, con los registros en bruto, para contrastar el sensor con un
     * polímetro. Las líneas empiezan por MON y medir_energia.py las ignora (solo recoge MED). */
    const double shunt_ohm = CONFIG_MEDIDOR_SHUNT_MILIOHMIOS / 1000.0;
    for (;;)
    {
        vTaskDelay(pdMS_TO_TICKS(1000));
        uint16_t shunt, bus, cfg_leida;
        if (!hay_sensor || activo)
        {
            continue;
        }
        if (leer_registro(INA219_SHUNT, &shunt) == ESP_OK && leer_registro(INA219_BUS, &bus) == ESP_OK &&
            leer_registro(INA219_CONFIG, &cfg_leida) == ESP_OK)
        {
            printf("MON,V_mV=%.0f,I_mA=%.2f,shunt=0x%04x,bus=0x%04x,config=0x%04x\n", (bus >> 3) * 4.0,
                   (int16_t)shunt * 10e-6 / shunt_ohm * 1e3, shunt, bus, cfg_leida);
            fflush(stdout);
        }
    }
#endif
}
