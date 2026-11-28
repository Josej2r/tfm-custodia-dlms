/*
 * Experimento E2, parte dinámica: memoria en ejecución del contador (TFM).
 *
 * Con CONFIG_TFM_E2, el contador escribe por el puerto serie líneas
 *   E2,<momento>,<int_libre>,<int_min>,<psram_libre>,<psram_min>,<pila_dlms>,<pila_curva>
 * con, en bytes:
 *   - int_libre / psram_libre: heap libre en la RAM interna y en la PSRAM en ese momento;
 *   - int_min / psram_min: en «arranque» y «servidor», el mínimo libre desde el arranque
 *     (heap_caps_get_minimum_free_size); en «sesion», el mínimo libre durante la sesión, desde
 *     que se acepta la conexión hasta que se cierra (heap_caps_monitor_local_minimum_free_size_*).
 *     Es un valor de todo el sistema: incluye lo que reservan a la vez la Wi-Fi y lwIP;
 *   - pila_dlms / pila_curva: pila que nunca se ha llegado a usar en las tareas del servidor
 *     DLMS y de la curva de carga (uxTaskGetStackHighWaterMark; en ESP-IDF, en bytes).
 * Momentos: «arranque» (tras init_dlms, antes de la Wi-Fi), «servidor» (al empezar la tarea
 * del servidor, con la red ya iniciada) y «sesion» (al cerrarse cada conexión), que lleva
 * además el heap libre al empezar la sesión (campos 9 y 10).
 * Los recoge 06_pruebas/medir_e2_dinamico.py.
 */

#include "sdkconfig.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#ifdef CONFIG_TFM_E2

#include <stdio.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#ifdef CONFIG_HEAP_TRACING_STANDALONE
// Diagnóstico de la pérdida de memoria: lista las reservas de cada sesión que no se liberan al cerrarla.
#include "esp_heap_trace.h"
static heap_trace_record_t registrosTraza[200];
#endif

static TaskHandle_t tareaDlms = NULL, tareaCurva = NULL;
static size_t inicioInt, inicioPsram, minInt, minPsram;

static size_t libre_int(void) { return heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT); }
static size_t libre_psram(void) { return heap_caps_get_free_size(MALLOC_CAP_SPIRAM); }

static unsigned pila(TaskHandle_t t)
{
    return t != NULL ? (unsigned)uxTaskGetStackHighWaterMark(t) : 0;
}

void e2_registrar(const char *momento)
{
    printf("E2,%s,%u,%u,%u,%u,%u,%u\n", momento,
           (unsigned)libre_int(), (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)libre_psram(), (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_SPIRAM),
           pila(tareaDlms), pila(tareaCurva));
}

// Registro periódico (cada 10 s), también sin sesiones: separa lo que se pierde con el tiempo de lo
// que se pierde por sesión (búsqueda de la pérdida de memoria de la prueba larga, 07/11/2026).
static void periodico(void *arg)
{
    e2_registrar("periodo");
}

void e2_tareas(TaskHandle_t dlms, TaskHandle_t curva)
{
    static esp_timer_handle_t temporizador = NULL;
    tareaDlms = dlms;
    tareaCurva = curva;
    if (temporizador == NULL)
    {
#ifdef CONFIG_HEAP_TRACING_STANDALONE
        heap_trace_init_standalone(registrosTraza, sizeof(registrosTraza) / sizeof(registrosTraza[0]));
#endif
        esp_timer_create_args_t cfg = {.callback = periodico, .name = "e2_periodo"};
        if (esp_timer_create(&cfg, &temporizador) == ESP_OK)
        {
            esp_timer_start_periodic(temporizador, 10 * 1000 * 1000);
        }
    }
}

void e2_sesion_inicio(void)
{
    inicioInt = minInt = libre_int();
    inicioPsram = minPsram = libre_psram();
    heap_caps_monitor_local_minimum_free_size_start();
#ifdef CONFIG_HEAP_TRACING_STANDALONE
    heap_trace_start(HEAP_TRACE_LEAKS);
#endif
}

void e2_tras_peticion(void)
{
    size_t i = libre_int(), p = libre_psram();
    if (i < minInt)
        minInt = i;
    if (p < minPsram)
        minPsram = p;
}

void e2_sesion_fin(void)
{
    size_t i = heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    size_t p = heap_caps_get_minimum_free_size(MALLOC_CAP_SPIRAM);
    heap_caps_monitor_local_minimum_free_size_stop();
    if (i < minInt)
        minInt = i;
    if (p < minPsram)
        minPsram = p;
    printf("E2,sesion,%u,%u,%u,%u,%u,%u,%u,%u\n",
           (unsigned)libre_int(), (unsigned)minInt, (unsigned)libre_psram(), (unsigned)minPsram,
           pila(tareaDlms), pila(tareaCurva), (unsigned)inicioInt, (unsigned)inicioPsram);
#ifdef CONFIG_HEAP_TRACING_STANDALONE
    heap_trace_stop();
    printf("E2,traza_inicio\n");
    heap_trace_dump();
    printf("E2,traza_fin\n");
#endif
}

#else

void e2_tareas(TaskHandle_t dlms, TaskHandle_t curva) { (void)dlms; (void)curva; }
void e2_registrar(const char *momento) { (void)momento; }
void e2_sesion_inicio(void) {}
void e2_tras_peticion(void) {}
void e2_sesion_fin(void) {}

#endif
