/*
 * Servidor DLMS/COSEM del prototipo de contador (TFM).
 *
 * Basado en el ejemplo oficial de Gurux para ESP32:
 *   external/GuruxDLMS.c/Espressif/GuruxDLMSServerExample/main/GuruxDLMSServerExample.c
 *   (GuruxDLMS.c v9.0.2608.1701, licencia GNU GPL v2; este archivo se distribuye bajo la misma licencia).
 *
 * Cambios respecto al original:
 *   - Red Wi-Fi y puerto tomados del menú «Contador TFM» (CONFIG_TFM_*), configurado en el sdkconfig local.
 *   - No se imprime la contraseña del Wi-Fi.
 *   - Al arrancar se ejecuta la prueba de hardware y de AES-GCM (prueba_aes.c).
 *   - El reloj del sistema se sincroniza por SNTP (servidor CONFIG_TFM_NTP_SERVER); el objeto
 *     Clock lo lee con time(NULL), así que muestra la hora real en UTC en lugar de 1970.
 *   - clock.time (atributo 2) se envía ya codificado (e->byteArray = 1): el original lo codificaba
 *     dos veces y la respuesta ocupaba 36 B en lugar de 18 B.
 *   - System title y Logical Device Name propios de cada placa, derivados de la MAC Wi-Fi
 *     (calcular_identidad()); el cifrado usa ese system title en lugar de «ABCDEFGH».
 *   - Claves propias (EK, AK y KEK) y system title del cliente 4 tomados del sdkconfig local; las claves
 *     no se imprimen por el puerto serie (solo su huella SHA-256).
 *   - Acceso selectivo propio a los Profile generic (selectores 1 y 2): el de Gurux falla.
 *   - Medida simulada (perfil doméstico sintético), energía A+ (1.0.1.8.0.255) y curva de carga con
 *     captura periódica y FIFO; registro de eventos con filas; relé conectado al arrancar.
 *   - key_transfer: claves renovadas persistentes en NVS; el objeto Security setup se sincroniza con
 *     las claves reales (Gurux lo inicializa con las claves públicas de prueba) y sin GBEK.
 *   - Invocation counters (propio y esperado del cliente 4) persistidos en NVS con reserva por bloques.
 *   - Dos clientes: público (16, sin seguridad, lista de objetos reducida y solo lectura) y head-end
 *     (4, HIGH_GMAC con Suite 0, acceso completo). Se eliminan los clientes 17 (LOW) y 18 (HIGH).
 *   - Suite del cliente 4 configurable (CONFIG_TFM_SUITE_0 o _2): la Suite 2 solo simétrica usa
 *     claves de 256 bits, con sus propias claves de fábrica y su propio espacio de NVS.
 */
#include <stdio.h>

#include <string.h>
#include <sys/param.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <unistd.h>
#include "esp_log.h"
#include "esp_system.h"
#include "esp_mac.h"
#include "mbedtls/sha256.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/semphr.h"
#include <math.h>
#include "esp_event.h"
#include "nvs_flash.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "esp_netif_sntp.h"
#include "lwip/sockets.h"
#include "lwip/netdb.h"
// Add support to push messages.
#include <sys/socket.h>

#include "gxmem.h"
#include "dlmssettings.h"
#include "variant.h"
#include "cosem.h"
#include "server.h"
// Add this if you want to send notify messages.
#include "notify.h"
// Add support for serialization.
#include "gxserializer.h"

// Prueba de hardware y de AES-GCM (prueba_aes.c).
void ejecutar_prueba_inicial(void);
// Experimento E1: latencia de AES-GCM-128 y AES-GCM-256 (prueba_e1.c; solo con CONFIG_TFM_E1).
void ejecutar_e1(void);
// Energía de E1: ráfagas de cifrado marcadas en CONFIG_TFM_ENERGIA_GPIO (GPIO7) para el medidor (prueba_energia.c; CONFIG_TFM_ENERGIA).
void ejecutar_energia(void);
// Experimento E2: memoria en ejecución (prueba_e2.c; sin efecto si no está CONFIG_TFM_E2).
void e2_tareas(TaskHandle_t dlms, TaskHandle_t curva);
void e2_registrar(const char *momento);
void e2_sesion_inicio(void);
void e2_tras_peticion(void);
void e2_sesion_fin(void);
static TaskHandle_t tareaCurva = NULL;
// LED RGB de estado (estado_led.c; sin efecto si no está CONFIG_TFM_LED).
void led_iniciar(bool suministro_desconectado);
void led_sesion(bool activa);
void led_desconectado(bool si);
void led_renovacion(void);

#define PORT CONFIG_TFM_DLMS_PORT
#define TAG "DLMS_SERVER"
#define WIFI_SSID CONFIG_TFM_WIFI_SSID
#define WIFI_PASS CONFIG_TFM_WIFI_PASSWORD

// DLMS settings.
dlmsServerSettings settings;
// DLMS push settings.
dlmsServerSettings pushSettings;

GX_TRACE_LEVEL trace = GX_TRACE_LEVEL_OFF;

// TFM: identificador de fabricante de laboratorio, no registrado en la FLAG Association.
const static char *FLAG_ID = "TFM";

// Space for client challenge.
static unsigned char C2S_CHALLENGE[64];
// Space for server challenge.
static unsigned char S2C_CHALLENGE[64];

unsigned char testMode = 1;
// TFM: número de serie de 40 bits tomado de los 5 últimos bytes de la MAC Wi-Fi (calcular_identidad()).
static uint64_t NUMERO_SERIE = 0;
static int hexToBytes(const char *hex, unsigned char *out, size_t n);
static void icReserve(void);
void updateState(uint16_t value);
void time_now(gxtime *value, unsigned char meterTime);
// 32 bits bajos del número de serie; el ejemplo de Gurux los usa para el direccionamiento por difusión.
uint32_t SERIAL_NUMBER = 0;

// TFM: suite del cliente 4 (menú «Contador TFM»). Cada suite tiene sus claves de fábrica y su propio
// espacio de NVS, para que las claves renovadas de una nunca se carguen con el tamaño de la otra.
#ifdef CONFIG_TFM_SUITE_2
#define TFM_SUITE DLMS_SECURITY_SUITE_V2
#define TFM_KEY_SIZE 32
#define TFM_CLAVE_EK CONFIG_TFM_CLAVE_EK_256
#define TFM_CLAVE_AK CONFIG_TFM_CLAVE_AK_256
#define TFM_CLAVE_KEK CONFIG_TFM_CLAVE_KEK_256
#define KEYS_NVS_NAMESPACE "tfm_claves_s2"
#else
#define TFM_SUITE DLMS_SECURITY_SUITE_V0
#define TFM_KEY_SIZE 16
#define TFM_CLAVE_EK CONFIG_TFM_CLAVE_EK
#define TFM_CLAVE_AK CONFIG_TFM_CLAVE_AK
#define TFM_CLAVE_KEK CONFIG_TFM_CLAVE_KEK
#define KEYS_NVS_NAMESPACE "tfm_claves"
#endif

// TODO: Allocate space where profile generic row values are serialized.
#define PDU_MAX_PROFILE_GENERIC_COLUMN_SIZE 100

#define PDU_BUFFER_SIZE 512
#define WRAPPER_BUFFER_SIZE 8 + PDU_BUFFER_SIZE
// Buffer where frames are saved.
static unsigned char frameBuff[WRAPPER_BUFFER_SIZE];
// Buffer where PDUs are saved.
static unsigned char pduBuff[PDU_BUFFER_SIZE];
static unsigned char replyFrame[WRAPPER_BUFFER_SIZE];
// Define server system title.
static unsigned char SERVER_SYSTEM_TITLE[8] = {0};
static gxByteBuffer reply;

uint32_t time_current(void)
{
    // Get current time somewhere.
    return (uint32_t)time(NULL);
}

uint32_t time_elapsed(void)
{
    return (uint32_t)clock() / (CLOCKS_PER_SEC / 1000);
}

// Don't use clock as a name. Some compilers are using clock as reserved word.
static gxClock clock1;
static gxIecHdlcSetup hdlc;
static gxData ldn;
static gxData eventCode;
static gxData unixTime;
static gxData invocationCounter;
static gxAssociationLogicalName associationNone;
static gxAssociationLogicalName associationHighGMac;
static gxRegister activePowerL1;
// TFM: energía activa importada A+ (1.0.1.8.0.255), la magnitud que registra la curva de carga.
static gxRegister activeEnergy;
static gxScriptTable scriptTableGlobalMeterReset;
static gxScriptTable scriptTableDisconnectControl;
static gxScriptTable scriptTableActivateTestMode;
static gxScriptTable scriptTableActivateNormalMode;
static gxProfileGeneric eventLog;
static gxActionSchedule actionScheduleDisconnectOpen;
static gxActionSchedule actionScheduleDisconnectClose;
static gxPushSetup pushSetup;
static gxDisconnectControl disconnectControl;
static gxProfileGeneric loadProfile;
static gxSapAssignment sapAssignment;
// Security Setup HighGMac is for GMac authentication.
static gxSecuritySetup securitySetupHighGMac;

// TFM: objetos visibles para el cliente público (16), solo lectura. El resto le devuelve read-write-denied.
static gxObject *PUBLIC_OBJECTS[] = {BASE(associationNone), BASE(ldn), BASE(sapAssignment), BASE(invocationCounter), BASE(clock1)};

static gxObject *ALL_OBJECTS[] = {BASE(associationNone), BASE(associationHighGMac), BASE(securitySetupHighGMac),
                                  BASE(ldn), BASE(sapAssignment), BASE(eventCode),
                                  BASE(clock1), BASE(activePowerL1), BASE(activeEnergy), BASE(pushSetup), BASE(scriptTableGlobalMeterReset), BASE(scriptTableDisconnectControl),
                                  BASE(scriptTableActivateTestMode), BASE(scriptTableActivateNormalMode), BASE(loadProfile), BASE(eventLog), BASE(hdlc),
                                  BASE(disconnectControl), BASE(actionScheduleDisconnectOpen), BASE(actionScheduleDisconnectClose), BASE(unixTime), BASE(invocationCounter)};

////////////////////////////////////////////////////
// Define what is serialized to decrease EEPROM usage.
gxSerializerIgnore NON_SERIALIZED_OBJECTS[] = {
    // Nothing is saved when authentication is not used.
    IGNORE_ATTRIBUTE(BASE(associationNone), GET_ATTRIBUTE_ALL()),
    // Only password is saved for low and high authentication.
    IGNORE_ATTRIBUTE(BASE(associationHighGMac), GET_ATTRIBUTE_EXCEPT(7)),
    // TFM: la identidad se calcula siempre a partir de la MAC; no se restaura desde la flash.
    IGNORE_ATTRIBUTE(BASE(ldn), GET_ATTRIBUTE(2)),
    IGNORE_ATTRIBUTE(BASE(sapAssignment), GET_ATTRIBUTE(2)),
    // System titles: el serializador de Gurux usa 4 = servidor y 5 = cliente (no la numeración COSEM).
    IGNORE_ATTRIBUTE(BASE(securitySetupHighGMac), GET_ATTRIBUTE(4, 5)),
    // Capture objects and period are not saved for profile generic objects.
    IGNORE_ATTRIBUTE_BY_TYPE(DLMS_OBJECT_TYPE_PROFILE_GENERIC, GET_ATTRIBUTE(2, 3)),
    // Only scaler and unit are saved for all register objects.
    IGNORE_ATTRIBUTE_BY_TYPE(DLMS_OBJECT_TYPE_REGISTER, GET_ATTRIBUTE(2))};

static gxSerializerSettings serializerSettings;
static uint32_t executeTime = 0;

static uint16_t activePowerL1Value = 0;
static uint32_t activeEnergyValue = 0;
// TFM: exclusión mutua entre el servidor DLMS y la tarea que captura la curva de carga.
static SemaphoreHandle_t dlmsMutex = NULL;

typedef enum
{
    // Meter is powered.
    GURUX_EVENT_CODES_POWER_UP = 0x1,
    // User has change the time.
    GURUX_EVENT_CODES_TIME_CHANGE = 0x2,
    // DST status is changed.
    GURUX_EVENT_CODES_DST = 0x4,
    // Push message is sent.
    GURUX_EVENT_CODES_PUSH = 0x8,
    // Meter makes auto connect.
    GURUX_EVENT_CODES_AUTO_CONNECT = 0x10,
    // User has change the password.
    GURUX_EVENT_CODES_PASSWORD_CHANGED = 0x20,
    // Wrong password tried 3 times.
    GURUX_EVENT_CODES_WRONG_PASSWORD = 0x40,
    // Disconnect control state is changed.
    GURUX_EVENT_CODES_OUTPUT_RELAY_STATE = 0x80,
    // User has reset the meter.
    GURUX_EVENT_CODES_GLOBAL_METER_RESET = 0x100
} GURUX_EVENT_CODES;

// Returns profile generic buffer column sizes.
int getProfileGenericBufferColumnSizes(
    gxProfileGeneric *pg,
    DLMS_DATA_TYPE *dataTypes,
    uint8_t *columnSizes,
    uint16_t *rowSize)
{
    int ret = 0;
    uint8_t pos;
    gxKey *it;
    gxValueEventArg e;
    ve_init(&e);
    *rowSize = 0;
    uint16_t size;
    unsigned char type;
    // Loop capture columns and get values.
    for (pos = 0; pos != pg->captureObjects.size; ++pos)
    {
        if ((ret = arr_getByIndex(&pg->captureObjects, (uint16_t)pos, (void **)&it)) != 0)
        {
            break;
        }
        // Date time is saved in EPOCH to save space.
        if (((gxObject *)it->key)->objectType == DLMS_OBJECT_TYPE_CLOCK && ((gxTarget *)it->value)->attributeIndex == 2)
        {
            type = DLMS_DATA_TYPE_UINT32;
            size = 4;
        }
        else
        {
            e.target = (gxObject *)it->key;
            e.index = ((gxTarget *)it->value)->attributeIndex;
            if ((ret = cosem_getValue(&settings.base, &e)) != 0)
            {
                break;
            }
            if (bb_size(e.value.byteArr) != 0)
            {
                if ((ret = bb_getUInt8(e.value.byteArr, &type)) != 0)
                {
                    break;
                }
                size = bb_available(e.value.byteArr);
            }
            else
            {
                type = DLMS_DATA_TYPE_NONE;
                size = 0;
            }
        }
        if (dataTypes != NULL)
        {
            dataTypes[pos] = type;
        }
        if (columnSizes != NULL)
        {
            columnSizes[pos] = (uint8_t)size;
        }
        *rowSize += (uint16_t)size;
        ve_clear(&e);
    }
    ve_clear(&e);
    return ret;
}

// Get max row count for allocated buffer.
uint16_t getProfileGenericBufferMaxRowCount(
    gxProfileGeneric *pg)
{
    // TODO:
    return 0;
}

// Get current row count for allocated buffer.
uint16_t getProfileGenericBufferEntriesInUse(gxProfileGeneric *pg)
{
    // TODO:
    return 0;
}

///////////////////////////////////////////////////////////////////////
// TFM: medida simulada. La placa no mide energía: la potencia sigue un perfil doméstico
// sintético (base nocturna, picos de mañana, mediodía y noche, ±10 % de ruido) y la energía
// A+ se integra en el tiempo. Los datos son sintéticos (se declara en la memoria): sirven
// para que la curva de carga tenga un tamaño y una estructura realistas.
///////////////////////////////////////////////////////////////////////
static double energyWh = 0;
static int64_t lastIntegrationUs = 0;

static int clockValid(void)
{
    return time(NULL) > 1700000000;         // posterior a 2023: el SNTP ya ha sincronizado
}

static uint16_t simulatedPower(void)
{
    time_t now = time(NULL);
    struct tm tm;
    gmtime_r(&now, &tm);
    double h = tm.tm_hour + tm.tm_min / 60.0 + 1.0;     // hora peninsular aproximada (UTC+1)
    double w = 250.0 + 900.0 * exp(-pow((h - 8.0) / 1.2, 2)) + 400.0 * exp(-pow((h - 14.5) / 1.0, 2)) +
               1800.0 * exp(-pow((h - 21.0) / 1.8, 2));
    w *= 0.9 + 0.2 * (esp_random() / (double)UINT32_MAX);
    return (uint16_t)w;
}

// Actualiza la potencia instantánea y acumula la energía desde la última actualización.
static void updateMeasurement(void)
{
    int64_t now = esp_timer_get_time();
    if (lastIntegrationUs != 0)
    {
        energyWh += activePowerL1Value * ((now - lastIntegrationUs) / 3.6e9);
    }
    lastIntegrationUs = now;
    activePowerL1Value = simulatedPower();
    activeEnergyValue = (uint32_t)energyWh;
}

// Copia el valor (no la referencia) de un atributo capturado.
static void copyCapturedValue(dlmsVARIANT *target, dlmsVARIANT *source)
{
    switch (source->vt & ~DLMS_DATA_TYPE_BYREF)
    {
    case DLMS_DATA_TYPE_UINT16:
        var_setUInt16(target, GX_GET_UINT16((*source)));
        break;
    case DLMS_DATA_TYPE_UINT32:
        var_setUInt32(target, GX_GET_UINT32((*source)));
        break;
    default:
        var_copy(target, source);
        break;
    }
}

///////////////////////////////////////////////////////////////////////
// TFM: captura una fila en un Profile generic (curva de carga o registro de eventos). Gurux
// lee después el buffer, incluido el acceso selectivo por rango y por entrada.
// FIFO: con el buffer lleno se descarta la fila más antigua. Sin hora válida no se captura.
///////////////////////////////////////////////////////////////////////
int captureProfileGeneric(gxProfileGeneric *pg)
{
    if (!clockValid())
    {
        return 0;
    }
    if (pg == &loadProfile)
    {
        updateMeasurement();
    }
    variantArray *row = (variantArray *)gxmalloc(sizeof(variantArray));
    va_init(row);
    for (uint16_t pos = 0; pos != pg->captureObjects.size; ++pos)
    {
        gxKey *it;
        if (arr_getByIndex(&pg->captureObjects, pos, (void **)&it) != 0)
        {
            break;
        }
        gxObject *obj = (gxObject *)it->key;
        dlmsVARIANT *value = (dlmsVARIANT *)gxmalloc(sizeof(dlmsVARIANT));
        var_init(value);
        if (obj->objectType == DLMS_OBJECT_TYPE_CLOCK)
        {
            gxtime now;
            time_now(&now, 1);
            var_setDateTime(value, &now);
        }
        else if (obj->objectType == DLMS_OBJECT_TYPE_REGISTER)
        {
            copyCapturedValue(value, &((gxRegister *)obj)->value);
        }
        else if (obj->objectType == DLMS_OBJECT_TYPE_DATA)
        {
            copyCapturedValue(value, &((gxData *)obj)->value);
        }
        va_push(row, value);
    }
    if (pg->profileEntries != 0 && pg->buffer.size >= pg->profileEntries)
    {
        variantArray *oldest;
        if (arr_removeByIndex(&pg->buffer, 0, (void **)&oldest) == 0)
        {
            va_clear(oldest);
            gxfree(oldest);
        }
    }
    arr_push(&pg->buffer, row);
    pg->entriesInUse = pg->buffer.size;
    return 0;
}

///////////////////////////////////////////////////////////////////////
// TFM: acceso selectivo propio a los Profile generic. En GuruxDLMS.c 9.0.2608.1701 el selector 2
// (por entrada) no escribe la cabecera del array y usa el número de entrada (desde 1) como índice
// (desde 0), y el selector 1 (por rango) no devuelve filas. La lectura completa (selector 0) la
// sigue resolviendo Gurux. Parámetros (IEC 62056-6-2, Profile generic, atributo 2):
//   selector 1: {objeto de ordenación, desde, hasta, columnas}  (columnas vacías = todas)
//   selector 2: {desde_entrada, hasta_entrada, desde_columna, hasta_columna}  (desde 1; 0 = la última)
///////////////////////////////////////////////////////////////////////
static uint32_t profileRowTime(variantArray *row)
{
    dlmsVARIANT *value;
    if (va_getByIndex(row, 0, &value) != 0 || (value->vt & ~DLMS_DATA_TYPE_BYREF) != DLMS_DATA_TYPE_DATETIME)
    {
        return 0;
    }
    return time_toUnixTime2(value->dateTime);
}

static int profileLimit(dlmsVARIANT *limit, uint32_t *unixTime)
{
    if (limit->vt == DLMS_DATA_TYPE_UINT32)
    {
        *unixTime = limit->ulVal;
        return 0;
    }
    if (limit->vt == DLMS_DATA_TYPE_DATETIME)
    {
        *unixTime = time_toUnixTime2(limit->dateTime);
        return 0;
    }
    if (limit->vt == DLMS_DATA_TYPE_OCTET_STRING)
    {
        dlmsVARIANT tmp;
        var_init(&tmp);
        int ret = dlms_changeType(limit->byteArr, DLMS_DATA_TYPE_DATETIME, &tmp);
        if (ret == 0)
        {
            *unixTime = time_toUnixTime2(tmp.dateTime);
        }
        var_clear(&tmp);
        return ret;
    }
    return DLMS_ERROR_CODE_INVALID_PARAMETER;
}

static int encodeProfileRow(gxByteBuffer *bb, variantArray *row, uint16_t firstColumn, uint16_t lastColumn)
{
    int ret = cosem_setStructure(bb, lastColumn - firstColumn + 1);
    for (uint16_t column = firstColumn; ret == 0 && column <= lastColumn; ++column)
    {
        dlmsVARIANT *value;
        if ((ret = va_getByIndex(row, column, &value)) != 0)
        {
            break;
        }
        if ((value->vt & ~DLMS_DATA_TYPE_BYREF) == DLMS_DATA_TYPE_DATETIME)
        {
            ret = cosem_setDateTimeAsOctetString(bb, value->dateTime);   // como el atributo 2 del reloj
        }
        else
        {
            ret = dlms_setData(bb, value->vt, value);
        }
    }
    return ret;
}

static int readProfileSelective(gxProfileGeneric *pg, gxValueEventArg *e, gxByteBuffer *bb)
{
    uint16_t rows = pg->buffer.size, columns = pg->captureObjects.size;
    uint16_t firstColumn = 0, lastColumn = columns ? columns - 1 : 0;
    uint32_t from = 0, to = UINT32_MAX;
    uint32_t firstEntry = 1, lastEntry = rows;
    dlmsVARIANT *it;
    if (e->parameters.vt != DLMS_DATA_TYPE_STRUCTURE || e->parameters.Arr == NULL || columns == 0)
    {
        return DLMS_ERROR_CODE_INVALID_PARAMETER;
    }
    if (e->selector == 1)
    {
        if (va_getByIndex(e->parameters.Arr, 1, &it) != 0 || profileLimit(it, &from) != 0 ||
            va_getByIndex(e->parameters.Arr, 2, &it) != 0 || profileLimit(it, &to) != 0)
        {
            return DLMS_ERROR_CODE_INVALID_PARAMETER;
        }
    }
    else if (e->selector == 2)
    {
        uint32_t value[4] = {0, 0, 0, 0};
        for (uint16_t pos = 0; pos != 4; ++pos)
        {
            if (va_getByIndex(e->parameters.Arr, pos, &it) != 0)
            {
                return DLMS_ERROR_CODE_INVALID_PARAMETER;
            }
            value[pos] = (uint32_t)var_toInteger(it);
        }
        firstEntry = value[0] == 0 ? 1 : value[0];
        lastEntry = (value[1] == 0 || value[1] > rows) ? rows : value[1];
        if (value[2] > 0)
        {
            firstColumn = value[2] - 1;
        }
        if (value[3] > 0 && value[3] <= columns)
        {
            lastColumn = value[3] - 1;
        }
        if (firstColumn > lastColumn)
        {
            return DLMS_ERROR_CODE_INVALID_PARAMETER;
        }
    }
    else
    {
        return DLMS_ERROR_CODE_INVALID_PARAMETER;
    }
    // Primera pasada: cuántas filas cumplen la selección (el array lleva el número delante).
    uint16_t count = 0;
    for (uint16_t pos = 0; pos != rows; ++pos)
    {
        variantArray *row;
        if (arr_getByIndex(&pg->buffer, pos, (void **)&row) != 0)
        {
            return DLMS_ERROR_CODE_HARDWARE_FAULT;
        }
        uint32_t when = profileRowTime(row);
        if (pos + 1 >= firstEntry && pos + 1 <= lastEntry && when >= from && when <= to)
        {
            ++count;
        }
    }
    int ret = bb_setUInt8(bb, DLMS_DATA_TYPE_ARRAY);
    if (ret == 0)
    {
        ret = hlp_setObjectCount(count, bb);
    }
    for (uint16_t pos = 0; ret == 0 && pos != rows; ++pos)
    {
        variantArray *row;
        arr_getByIndex(&pg->buffer, pos, (void **)&row);
        uint32_t when = profileRowTime(row);
        if (pos + 1 >= firstEntry && pos + 1 <= lastEntry && when >= from && when <= to)
        {
            ret = encodeProfileRow(bb, row, firstColumn, lastColumn);
        }
    }
    return ret;
}

// TFM: captura la curva de carga al inicio de cada periodo (alineada al reloj, como un contador
// real: con 900 s, a las :00, :15, :30 y :45). El evento de arranque se registra cuando hay hora.
static void loadProfileTask(void *parameter)
{
    const uint32_t period = CONFIG_TFM_CURVA_PERIODO_S;
    time_t lastPeriod = 0;
    unsigned char powerUpPending = 1;
    for (;;)
    {
        vTaskDelay(pdMS_TO_TICKS(1000));
        if (!clockValid())
        {
            continue;
        }
        time_t current = time(NULL) / period;
        xSemaphoreTake(dlmsMutex, portMAX_DELAY);
        if (powerUpPending)
        {
            updateState(GURUX_EVENT_CODES_POWER_UP);
            powerUpPending = 0;
            lastPeriod = current;           // la primera fila llega al empezar el siguiente periodo
        }
        else if (current != lastPeriod)
        {
            captureProfileGeneric(&loadProfile);
            lastPeriod = current;
        }
        xSemaphoreGive(dlmsMutex);
    }
}

void updateState(uint16_t value)
{
    GX_UINT16(eventCode.value) = value;
    captureProfileGeneric(&eventLog);
}

///////////////////////////////////////////////////////////////////////
// Write trace to the serial port.
//
// This can be used for debugging.
///////////////////////////////////////////////////////////////////////
void GXTRACE(const char *str, const char *data)
{
    // Send trace to the serial port in test mode.
    if (testMode)
    {
        if (data == NULL)
        {
            ESP_LOGI(TAG, "%s", str);
        }
        else
        {
            ESP_LOGI(TAG, "%s %s", str, data);
        }
    }
}

///////////////////////////////////////////////////////////////////////
// Write trace to the serial port.
//
// This can be used for debugging.
///////////////////////////////////////////////////////////////////////
void GXTRACE_INT(const char *str, int32_t value)
{
    ESP_LOGI(TAG, "%s: %ld", str, value);
}

///////////////////////////////////////////////////////////////////////
// Write trace to the serial port.
//
// This can be used for debugging.
///////////////////////////////////////////////////////////////////////
void GXTRACE_LN(const char *str, uint16_t type, unsigned char *ln)
{
    ESP_LOGI(TAG, "%d %d.%d.%d.%d.%d.%d", type, ln[0], ln[1], ln[2], ln[3], ln[4], ln[5]);
}

uint32_t SERIALIZER_SIZE()
{
    const esp_partition_t *part = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA,
        0x40,
        "storage");
    if (!part)
    {
        ESP_LOGE(TAG, "Partition not found!");
        return 0;
    }
    return part->size;
}

int SERIALIZER_LOAD(uint32_t index, uint32_t count, void *value)
{
    if (index + count > SERIALIZER_SIZE())
    {
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    const esp_partition_t *part = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA,
        0x40,
        "storage");

    if (!part)
    {
        ESP_LOGE(TAG, "Partition not found!");
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    unsigned char *buffer = (unsigned char *)value;
    esp_err_t err = esp_partition_read(part, index, buffer, count);
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Settings read failed: %s", esp_err_to_name(err));
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    return 0;
}

int SERIALIZER_SAVE(uint32_t index, uint32_t count, const void *value)
{
    if (index + count > SERIALIZER_SIZE())
    {
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    const esp_partition_t *part = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA,
        0x40,
        "storage");

    if (!part)
    {
        ESP_LOGE(TAG, "Partition not found!");
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    unsigned char *buffer = (unsigned char *)value;
    esp_err_t err = esp_partition_write(part, index, buffer, count);
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Settings write failed: %s", esp_err_to_name(err));
        return DLMS_ERROR_CODE_SERIALIZATION_LOAD_FAILURE;
    }
    return 0;
}

/////////////////////////////////////////////////////////////////////////////
// Save data to the flash.
//
// Only updated value is saved. This is done because write to EEPROM is slow
// and there is a limit how many times value can be written to the EEPROM.
/////////////////////////////////////////////////////////////////////////////
int saveSettings()
{
    int ret = 0;
    uint16_t count = sizeof(ALL_OBJECTS) / sizeof(ALL_OBJECTS[0]);
    GXTRACE_INT(GET_STR_FROM_EEPROM("Saving settings: "), count);
    // Erase old data.
    const esp_partition_t *part = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA,
        0x40,
        "storage");
    esp_err_t err = esp_partition_erase_range(part, 0, part->size);
    if (err == ESP_OK)
    {
        if ((ret = ser_saveObjects(&serializerSettings, ALL_OBJECTS, count)) != 0)
        {
            GXTRACE_INT(GET_STR_FROM_EEPROM("saveObjects failed: "), ret);
        }
        else
        {
            GXTRACE_INT(GET_STR_FROM_EEPROM("saveObjects succeeded. count: "), serializerSettings.position);
        }
    }
    else
    {
        GXTRACE_INT(GET_STR_FROM_EEPROM("Failed to erase partition: "), err);
        return DLMS_ERROR_CODE_SERIALIZATION_SAVE_FAILURE;
    }
    return ret;
}

/////////////////////////////////////////////////////////////////////////////
// Load data from the flash.
// Returns serialization version or zero if data is not saved.
/////////////////////////////////////////////////////////////////////////////
int loadSettings()
{
    int ret = 0;
    serializerSettings.position = 0;
    uint16_t count = sizeof(ALL_OBJECTS) / sizeof(ALL_OBJECTS[0]);
    GXTRACE_INT(GET_STR_FROM_EEPROM("Loading settings: "), count);

    ret = ser_loadObjects(&settings.base, &serializerSettings, ALL_OBJECTS, count);
    // TFM: el Security setup se guarda con su suite. Tras cambiar CONFIG_TFM_SUITE_*, la de la flash
    // sería la de la suite anterior y el contador exigiría esa al cliente: manda la configurada.
    securitySetupHighGMac.securitySuite = TFM_SUITE;
    // TFM: el serializador guarda las filas en uso (atributo 7) de los Profile generic, pero no sus
    // filas (atributo 2), que están en RAM: tras un reinicio quedaría el número de la última vez que se
    // guardó la configuración con el búfer vacío. Se igualan con el búfer; no se deja de guardar el
    // atributo para no cambiar el formato de lo que ya hay en la flash.
    loadProfile.entriesInUse = loadProfile.buffer.size;
    eventLog.entriesInUse = eventLog.buffer.size;
    if (ret != 0)
    {
        GXTRACE_INT(GET_STR_FROM_EEPROM("Failed to load settings from EEPROM."), serializerSettings.position);
    }
    else
    {
        GXTRACE_INT(GET_STR_FROM_EEPROM("loadSettings succeeded. Position: "), serializerSettings.position);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Print detailed information to the serial port.
void svr_trace(const char *str, const char *data)
{
    GXTRACE(str, data);
}

void time_now(
    gxtime *value,
    unsigned char meterTime)
{
    uint32_t offset = time_current();
    time_initUnix(value, offset);
    // If date time is wanted in meter time, not in utc time.
    if (meterTime)
    {
        clock_utcToMeterTime(&clock1, value);
    }
}

static void dlms_server(void *pvParameters)
{
    // TCP/IP max size is 1500 bytes.
    unsigned char rx_buffer[WRAPPER_BUFFER_SIZE];
    char addr_str[128];
    int addr_family = AF_INET;
    int ip_protocol = IPPROTO_IP;

    struct sockaddr_in dest_addr;
    dest_addr.sin_addr.s_addr = htonl(INADDR_ANY);
    dest_addr.sin_family = AF_INET;
    dest_addr.sin_port = htons(PORT);

    int listen_sock = socket(addr_family, SOCK_STREAM, ip_protocol);
    if (listen_sock < 0)
    {
        ESP_LOGE(TAG, "Unable to create socket: errno %d", errno);
        vTaskDelete(NULL);
        return;
    }
    bind(listen_sock, (struct sockaddr *)&dest_addr, sizeof(dest_addr));
    listen(listen_sock, 1);

    ESP_LOGI(TAG, "Socket listening on port %d", PORT);
    e2_tareas(xTaskGetCurrentTaskHandle(), tareaCurva);
    e2_registrar("servidor");

    while (1)
    {
        struct sockaddr_in6 source_addr;
        socklen_t addr_len = sizeof(source_addr);
        int sock = accept(listen_sock, (struct sockaddr *)&source_addr, &addr_len);
        inet_ntoa_r(((struct sockaddr_in *)&source_addr)->sin_addr, addr_str, sizeof(addr_str) - 1);

        ESP_LOGI(TAG, "Client connected: %s", addr_str);
        e2_sesion_inicio();
        led_sesion(true);

        while (1)
        {
            int len = recv(sock, rx_buffer, sizeof(rx_buffer) - 1, 0);
            if (len < 0)
            {
                ESP_LOGE(TAG, "recv failed: errno %d", errno);
                break;
            }
            else if (len == 0)
            {
                ESP_LOGI(TAG, "Connection closed");
                break;
            }
            else
            {
                if (trace == GX_TRACE_LEVEL_VERBOSE)
                {
                    ESP_LOGI(TAG, "RX:");
                    ESP_LOG_BUFFER_HEX_LEVEL(TAG, rx_buffer, len, ESP_LOG_INFO);
                }
                // TFM: reserva de invocation counters antes y después de cada petición.
                xSemaphoreTake(dlmsMutex, portMAX_DELAY);
                icReserve();
                if (svr_handleRequest2(&settings, rx_buffer, len, &reply) != 0)
                {
                    GXTRACE_INT(GET_STR_FROM_EEPROM("handleRequest failed:"), len);
                    bb_clear(&reply);
                }
                e2_tras_peticion();
                icReserve();
                xSemaphoreGive(dlmsMutex);
                if (reply.size != 0)
                {
                    // Send reply.
                    send(sock, reply.data, reply.size, 0);
                    if (trace == GX_TRACE_LEVEL_VERBOSE)
                    {
                        ESP_LOGI(TAG, "TX:");
                        ESP_LOG_BUFFER_HEX_LEVEL(TAG, rx_buffer, len, ESP_LOG_INFO);
                    }
                    bb_clear(&reply);
                }
            }
        }

        shutdown(sock, 0);
        close(sock);
        e2_sesion_fin();
        led_sesion(false);
    }

    close(listen_sock);
    vTaskDelete(NULL);
}

// Event handler for IP address acquisition
// This function is called when the device gets an IP address.
static void on_got_ip(void *arg, esp_event_base_t event_base,
                      int32_t event_id, void *event_data)
{
    ip_event_got_ip_t *event = (ip_event_got_ip_t *)event_data;
    esp_netif_ip_info_t ip_info = event->ip_info;

    ESP_LOGI(TAG, "Meter IP Address: " IPSTR, IP2STR(&ip_info.ip));
}

// TFM: si se pierde la Wi-Fi (corte del router, interferencia, renovación de la asociación), se vuelve
// a conectar. Sin esto, el contador quedaba fuera de la red hasta reiniciarse (visto el 07/11/2026).
static void on_wifi_disconnected(void *arg, esp_event_base_t event_base,
                                 int32_t event_id, void *event_data)
{
    wifi_event_sta_disconnected_t *event = (wifi_event_sta_disconnected_t *)event_data;
    static uint32_t reconexiones = 0;
    ESP_LOGW(TAG, "Wi-Fi desconectada (motivo %d): reconexión n.º %lu", event->reason, (unsigned long)++reconexiones);
    vTaskDelay(pdMS_TO_TICKS(reconexiones > 10 ? 2000 : 500));   // espera mayor si el AP no responde
    esp_wifi_connect();
}

// TFM: se llama cada vez que SNTP ajusta el reloj del sistema (al conectar y después cada hora).
static void on_time_sync(struct timeval *tv)
{
    struct tm utc;
    char text[32];
    gmtime_r(&tv->tv_sec, &utc);
    strftime(text, sizeof(text), "%Y-%m-%d %H:%M:%S", &utc);
    ESP_LOGI(TAG, "Reloj sincronizado por NTP: %s UTC", text);
}

///////////////////////////////////////////////////////////////////////
// This method adds example Logical Name Association object.
///////////////////////////////////////////////////////////////////////
int addAssociationNone()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 40, 0, 1, 255};
    if ((ret = INIT_OBJECT(associationNone, DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME, ln)) == 0)
    {
        // TFM: el cliente público solo ve su lista reducida.
        OA_ATTACH(associationNone.objectList, PUBLIC_OBJECTS);
        associationNone.authenticationMechanismName.mechanismId = DLMS_AUTHENTICATION_NONE;
        associationNone.clientSAP = 0x10;
        // Max PDU is half of PDU size. This is for demonstration purposes only.
        associationNone.xDLMSContextInfo.maxSendPduSize = associationNone.xDLMSContextInfo.maxReceivePduSize = PDU_BUFFER_SIZE / 2;
        // TFM: GET con transferencia por bloques. Gurux envía por bloques las respuestas mayores que la PDU
        // sin comprobar la conformidad negociada; sin este bit, la lista de objetos (381 B) no sería conforme.
        associationNone.xDLMSContextInfo.conformance = (DLMS_CONFORMANCE)(DLMS_CONFORMANCE_BLOCK_TRANSFER_WITH_GET_OR_READ |
                                                                          DLMS_CONFORMANCE_GET);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// This method adds example Logical Name Association object for GMAC High authentication.
//  UA in Indian standard.
///////////////////////////////////////////////////////////////////////
int addAssociationHighGMac()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 40, 0, 4, 255};
    if ((ret = INIT_OBJECT(associationHighGMac, DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME, ln)) == 0)
    {
        associationHighGMac.authenticationMechanismName.mechanismId = DLMS_AUTHENTICATION_HIGH_GMAC;
        OA_ATTACH(associationHighGMac.objectList, ALL_OBJECTS);
        // TFM: cliente 4 (head-end). IEC 62056-5-3:2023, tabla 1: SAP 0x02-0x0F libres para asignación.
        associationHighGMac.clientSAP = 0x4;
        associationHighGMac.xDLMSContextInfo.maxSendPduSize = associationHighGMac.xDLMSContextInfo.maxReceivePduSize = PDU_BUFFER_SIZE;
        associationHighGMac.xDLMSContextInfo.conformance = (DLMS_CONFORMANCE)(DLMS_CONFORMANCE_BLOCK_TRANSFER_WITH_ACTION |
                                                                              DLMS_CONFORMANCE_BLOCK_TRANSFER_WITH_SET_OR_WRITE |
                                                                              DLMS_CONFORMANCE_BLOCK_TRANSFER_WITH_GET_OR_READ |
                                                                              DLMS_CONFORMANCE_SET |
                                                                              DLMS_CONFORMANCE_SELECTIVE_ACCESS |
                                                                              DLMS_CONFORMANCE_ACTION |
                                                                              DLMS_CONFORMANCE_MULTIPLE_REFERENCES |
                                                                              DLMS_CONFORMANCE_GET);
        // GMAC authentication don't need password.
#ifndef DLMS_IGNORE_OBJECT_POINTERS
        associationHighGMac.securitySetup = &securitySetupHighGMac;
#else
        memcpy(associationHighGMac.securitySetupReference, securitySetupHighGMac.base.logicalName, 6);
#endif // DLMS_IGNORE_OBJECT_POINTERS
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// This method adds security setup object for High GMAC authentication.
///////////////////////////////////////////////////////////////////////
int addSecuritySetupHighGMac()
{
    int ret;
    // TFM: system title del cliente 4 (CONFIG_TFM_CLIENTE4_SYSTEM_TITLE). Solo se aceptan asociaciones
    // cifradas de un cliente con este system title; a ceros, Gurux aceptaría cualquiera.
    static unsigned char CLIENT_SYSTEM_TITLE[8] = {0};
    const unsigned char ln[6] = {0, 0, 43, 0, 2, 255};
    if (hexToBytes(CONFIG_TFM_CLIENTE4_SYSTEM_TITLE, CLIENT_SYSTEM_TITLE, sizeof(CLIENT_SYSTEM_TITLE)) != 0)
    {
        ESP_LOGE(TAG, "CONFIG_TFM_CLIENTE4_SYSTEM_TITLE debe tener 16 caracteres hexadecimales.");
        return DLMS_ERROR_CODE_INVALID_PARAMETER;
    }
    if ((ret = INIT_OBJECT(securitySetupHighGMac, DLMS_OBJECT_TYPE_SECURITY_SETUP, ln)) == 0)
    {
        BB_ATTACH(securitySetupHighGMac.serverSystemTitle, SERVER_SYSTEM_TITLE, 8);
        BB_ATTACH(securitySetupHighGMac.clientSystemTitle, CLIENT_SYSTEM_TITLE, 8);
        // Only Authenticated encrypted connections are allowed.
        securitySetupHighGMac.securityPolicy = DLMS_SECURITY_POLICY_AUTHENTICATED_ENCRYPTED;
        securitySetupHighGMac.securitySuite = TFM_SUITE;
        securitySetupHighGMac.minimumInvocationCounter = 1;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add SAP Assignment object.
///////////////////////////////////////////////////////////////////////
int addSapAssignment()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 41, 0, 0, 255};
    if ((ret = INIT_OBJECT(sapAssignment, DLMS_OBJECT_TYPE_SAP_ASSIGNMENT, ln)) == 0)
    {
        char tmp[17];
        gxSapItem *it = (gxSapItem *)gxmalloc(sizeof(gxSapItem));
        BYTE_BUFFER_INIT(&it->name);
        ret = sprintf(tmp, "%s%013llu", FLAG_ID, (unsigned long long)NUMERO_SERIE);
        bb_addString(&it->name, tmp);
        it->id = 1;
        ret = arr_push(&sapAssignment.sapAssignmentList, it);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add Logical Device Name. TFM: número de serie derivado de la MAC (calcular_identidad()).
///////////////////////////////////////////////////////////////////////
// COSEM Logical Device Name is defined as an octet-string of 16 octets.
// The first three octets uniquely identify the manufacturer of the device and it corresponds
// to the manufacturer's identification in IEC 62056-21.
// The following 13 octets are assigned by the manufacturer.
// The manufacturer is responsible for guaranteeing the uniqueness of these octets.
int addLogicalDeviceName()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 42, 0, 0, 255};
    if ((ret = INIT_OBJECT(ldn, DLMS_OBJECT_TYPE_DATA, ln)) == 0)
    {
        char tmp[17];
        sprintf(tmp, "%s%013llu", FLAG_ID, (unsigned long long)NUMERO_SERIE);
        var_addBytes(&ldn.value, (unsigned char *)tmp, 16);
    }
    return ret;
}

// Add event code object.
int addEventCode()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 96, 11, 0, 255};
    if ((ret = INIT_OBJECT(eventCode, DLMS_OBJECT_TYPE_DATA, ln)) == 0)
    {
        GX_UINT16(eventCode.value) = 0;
    }
    return ret;
}

// Add unix time object.
int addUnixTime()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 1, 1, 0, 255};
    if ((ret = INIT_OBJECT(unixTime, DLMS_OBJECT_TYPE_DATA, ln)) == 0)
    {
        // Set initial value.
        GX_UINT32(unixTime.value) = 0;
    }
    return ret;
}

// Add invocation counter object.
int addInvocationCounter()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 43, 1, 0, 255};
    if ((ret = INIT_OBJECT(invocationCounter, DLMS_OBJECT_TYPE_DATA, ln)) == 0)
    {
        // Initial invocation counter value.
        GX_UINT32_BYREF(invocationCounter.value, securitySetupHighGMac.minimumInvocationCounter);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add push setup object. (On Connectivity)
///////////////////////////////////////////////////////////////////////
int addPushSetup()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 25, 9, 0, 255};
    if ((ret = INIT_OBJECT(pushSetup, DLMS_OBJECT_TYPE_PUSH_SETUP, ln)) == 0)
    {
        pushSetup.service = DLMS_SERVICE_TYPE_HDLC;
        gxtime *start, *end;
        start = (gxtime *)gxmalloc(sizeof(gxtime));
        end = (gxtime *)gxmalloc(sizeof(gxtime));
        // This push is sent every minute, but max 10 seconds over.
        time_init(start, -1, -1, -1, -1, -1, 0, 0, 0);
        time_init(end, -1, -1, -1, -1, -1, 10, 0, 0);
        arr_push(&pushSetup.communicationWindow, key_init(start, end));
        // This push is sent every half minute, but max 40 seconds over.
        start = (gxtime *)gxmalloc(sizeof(gxtime));
        end = (gxtime *)gxmalloc(sizeof(gxtime));
        time_init(start, -1, -1, -1, -1, -1, 30, 0, 0);
        time_init(end, -1, -1, -1, -1, -1, 40, 0, 0);
        arr_push(&pushSetup.communicationWindow, key_init(start, end));
        // Add logical device name.
        gxTarget *capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&pushSetup.pushObjectList, key_init(BASE(ldn), capture));

        // Add push object logical name. This is needed to tell structure of data to the Push listener.
        // Also capture object list can be used here.
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 1;
        capture->dataIndex = 0;
        arr_push(&pushSetup.pushObjectList, key_init(BASE(pushSetup), capture));
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// This method adds example clock object.
///////////////////////////////////////////////////////////////////////
int addClockObject()
{
    int ret = 0;
    // Add default clock. Clock's Logical Name is 0.0.1.0.0.255.
    const unsigned char ln[6] = {0, 0, 1, 0, 0, 255};
    if ((ret = INIT_OBJECT(clock1, DLMS_OBJECT_TYPE_CLOCK, ln)) == 0)
    {
        // Set default values.
        time_init(&clock1.begin, -1, 3, -1, 2, 0, 0, 0, 0);
        clock1.begin.extraInfo = DLMS_DATE_TIME_EXTRA_INFO_LAST_DAY;
        time_init(&clock1.end, -1, 10, -1, 3, 0, 0, 0, 0);
        clock1.end.extraInfo = DLMS_DATE_TIME_EXTRA_INFO_LAST_DAY;
        // Meter is using UTC time zone.
        clock1.timeZone = 0;
        // Deviation is 60 minutes.
        clock1.deviation = 60;
        clock1.clockBase = DLMS_CLOCK_BASE_FREQUENCY_50;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// This method adds example register object.
///////////////////////////////////////////////////////////////////////
int addRegisterObject()
{
    int ret;
    const unsigned char ln[6] = {1, 1, 21, 25, 0, 255};
    if ((ret = INIT_OBJECT(activePowerL1, DLMS_OBJECT_TYPE_REGISTER, ln)) == 0)
    {
        // TFM: potencia activa en W (escala 10^0, unidad 27 = W) del perfil simulado.
        activePowerL1Value = 0;
        GX_UINT16_BYREF(activePowerL1.value, activePowerL1Value);
        activePowerL1.scaler = 0;
        activePowerL1.unit = 27;
    }
    // TFM: energía activa importada A+ en Wh (escala 10^0, unidad 30 = Wh).
    const unsigned char lnEnergy[6] = {1, 0, 1, 8, 0, 255};
    if (ret == 0 && (ret = INIT_OBJECT(activeEnergy, DLMS_OBJECT_TYPE_REGISTER, lnEnergy)) == 0)
    {
        GX_UINT32_BYREF(activeEnergy.value, activeEnergyValue);
        activeEnergy.scaler = 0;
        activeEnergy.unit = 30;
    }
    return ret;
}

uint16_t readActivePowerValue()
{
    updateMeasurement();                    // TFM: medida simulada (antes, un contador que crecía)
    return activePowerL1Value;
}

uint16_t readEventCode()
{
    return eventCode.value.uiVal;
}
///////////////////////////////////////////////////////////////////////
// Add script table object for meter reset. This will erase the EEPROM.
///////////////////////////////////////////////////////////////////////
int addscriptTableGlobalMeterReset()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 10, 0, 0, 255};
    if ((ret = INIT_OBJECT(scriptTableGlobalMeterReset, DLMS_OBJECT_TYPE_SCRIPT_TABLE, ln)) == 0)
    {
        gxScript *s = (gxScript *)gxmalloc(sizeof(gxScript));
        s->id = 1;
        arr_init(&s->actions);
        // Add executed script to script list.
        arr_push(&scriptTableGlobalMeterReset.scripts, s);
    }
    return ret;
}

/////////////////////////////////////////////////////////////////////
// Add script table object for disconnect control.
// Action 1 calls remote_disconnect #1 (close).
// Action 2 calls remote_connect #2(open).
///////////////////////////////////////////////////////////////////////
int addscriptTableDisconnectControl()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 10, 0, 106, 255};
    if ((ret = INIT_OBJECT(scriptTableDisconnectControl, DLMS_OBJECT_TYPE_SCRIPT_TABLE, ln)) == 0)
    {
        gxScript *s = (gxScript *)gxmalloc(sizeof(gxScript));
        s->id = 1;
        arr_init(&s->actions);
        gxScriptAction *a = (gxScriptAction *)gxmalloc(sizeof(gxScriptAction));

        a->type = DLMS_SCRIPT_ACTION_TYPE_EXECUTE;
        a->target = BASE(disconnectControl);
        a->index = 1;
        var_init(&a->parameter);
        // Action data is Int8 zero.
        GX_INT8(a->parameter) = 0;
        arr_push(&s->actions, a);
        // Add executed script to script list.
        arr_push(&scriptTableDisconnectControl.scripts, s);

        s = (gxScript *)gxmalloc(sizeof(gxScript));
        s->id = 2;
        arr_init(&s->actions);
        a = (gxScriptAction *)gxmalloc(sizeof(gxScriptAction));
        a->type = DLMS_SCRIPT_ACTION_TYPE_EXECUTE;
        a->target = BASE(disconnectControl);
        a->index = 2;
        var_init(&a->parameter);
        // Action data is Int8 zero.
        GX_INT8(a->parameter) = 0;
        arr_push(&s->actions, a);
        // Add executed script to script list.
        arr_push(&scriptTableDisconnectControl.scripts, s);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add script table object for test mode. In test mode meter is sending trace to the serial port.
///////////////////////////////////////////////////////////////////////
int addscriptTableActivateTestMode()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 10, 0, 101, 255};
    if ((ret = INIT_OBJECT(scriptTableActivateTestMode, DLMS_OBJECT_TYPE_SCRIPT_TABLE, ln)) == 0)
    {
        gxScript *s = (gxScript *)gxmalloc(sizeof(gxScript));
        s->id = 1;
        arr_init(&s->actions);
        // Add executed script to script list.
        arr_push(&scriptTableActivateTestMode.scripts, s);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add script table object for Normal mode. In normal mode meter is NOT sending trace to the serial port.
///////////////////////////////////////////////////////////////////////
int addscriptTableActivateNormalMode()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 10, 0, 102, 255};
    if ((ret = INIT_OBJECT(scriptTableActivateNormalMode, DLMS_OBJECT_TYPE_SCRIPT_TABLE, ln)) == 0)
    {
        gxScript *s = (gxScript *)gxmalloc(sizeof(gxScript));
        s->id = 1;
        arr_init(&s->actions);
        // Add executed script to script list.
        arr_push(&scriptTableActivateNormalMode.scripts, s);
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add profile generic (historical data) object.
///////////////////////////////////////////////////////////////////////
int addLoadProfileProfileGeneric()
{
    int ret;
    const unsigned char ln[6] = {1, 0, 99, 1, 0, 255};
    if ((ret = INIT_OBJECT(loadProfile, DLMS_OBJECT_TYPE_PROFILE_GENERIC, ln)) == 0)
    {
        gxTarget *capture;
        // Set default values if load the first time.
        loadProfile.sortMethod = DLMS_SORT_METHOD_FIFO;
        ///////////////////////////////////////////////////////////////////
        // Add 2 columns.
        // Add clock obect.
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&loadProfile.captureObjects, key_init(&clock1, capture));
        // TFM: energía activa importada A+ (lo que registra una curva de carga real).
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&loadProfile.captureObjects, key_init(&activeEnergy, capture));
        // Add active power.
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&loadProfile.captureObjects, key_init(&activePowerL1, capture));
        ///////////////////////////////////////////////////////////////////
        // Update amount of capture objects.
        // Set clock to sort object.
        loadProfile.sortObject = BASE(clock1);
        loadProfile.sortObjectAttributeIndex = 2;
        // TFM: periodo y tamaño del buffer (FIFO) configurables en el menú «Contador TFM».
        loadProfile.capturePeriod = CONFIG_TFM_CURVA_PERIODO_S;
        loadProfile.profileEntries = CONFIG_TFM_CURVA_FILAS;
        loadProfile.entriesInUse = 0;
    }
    return 0;
}

///////////////////////////////////////////////////////////////////////
// Add profile generic (historical data) object.
///////////////////////////////////////////////////////////////////////
int addEventLogProfileGeneric()
{
    int ret;
    const unsigned char ln[6] = {1, 0, 99, 98, 0, 255};
    if ((ret = INIT_OBJECT(eventLog, DLMS_OBJECT_TYPE_PROFILE_GENERIC, ln)) == 0)
    {
        eventLog.sortMethod = DLMS_SORT_METHOD_FIFO;
        eventLog.profileEntries = 50;        // TFM: tamaño máximo del registro de eventos
        ///////////////////////////////////////////////////////////////////
        // Add 2 columns as default.
        gxTarget *capture;
        // Add clock obect.
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&eventLog.captureObjects, key_init(&clock1, capture));

        // Add event code.
        capture = (gxTarget *)gxmalloc(sizeof(gxTarget));
        capture->attributeIndex = 2;
        capture->dataIndex = 0;
        arr_push(&eventLog.captureObjects, key_init(&eventCode, capture));
        // Set clock to sort object.
        eventLog.sortObject = BASE(clock1);
        eventLog.sortObjectAttributeIndex = 2;
        eventLog.profileEntries = getProfileGenericBufferMaxRowCount(&eventLog);
        eventLog.entriesInUse = getProfileGenericBufferEntriesInUse(&eventLog);
    }
    return 0;
}
///////////////////////////////////////////////////////////////////////
// Add action schedule object for disconnect control to close the led.
///////////////////////////////////////////////////////////////////////
int addActionScheduleDisconnectClose()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 15, 0, 1, 255};
    if ((ret = INIT_OBJECT(actionScheduleDisconnectClose, DLMS_OBJECT_TYPE_ACTION_SCHEDULE, ln)) == 0)
    {
        actionScheduleDisconnectClose.executedScript = &scriptTableDisconnectControl;
        actionScheduleDisconnectClose.executedScriptSelector = 1;
        actionScheduleDisconnectClose.type = DLMS_SINGLE_ACTION_SCHEDULE_TYPE1;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add action schedule object for disconnect control to open the led.
///////////////////////////////////////////////////////////////////////
int addActionScheduleDisconnectOpen()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 15, 0, 3, 255};
    // Action schedule execution times.
    if ((ret = INIT_OBJECT(actionScheduleDisconnectOpen, DLMS_OBJECT_TYPE_ACTION_SCHEDULE, ln)) == 0)
    {
        actionScheduleDisconnectOpen.executedScript = &scriptTableDisconnectControl;
        actionScheduleDisconnectOpen.executedScriptSelector = 2;
        actionScheduleDisconnectOpen.type = DLMS_SINGLE_ACTION_SCHEDULE_TYPE1;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add Disconnect control object.
///////////////////////////////////////////////////////////////////////
int addDisconnectControl()
{
    int ret;
    const unsigned char ln[6] = {0, 0, 96, 3, 10, 255};
    if ((ret = INIT_OBJECT(disconnectControl, DLMS_OBJECT_TYPE_DISCONNECT_CONTROL, ln)) == 0)
    {
        // TFM: suministro conectado al arrancar (la placa no tiene relé físico).
        disconnectControl.outputState = 1;
        disconnectControl.controlState = DLMS_CONTROL_STATE_CONNECTED;
        disconnectControl.controlMode = DLMS_CONTROL_MODE_NONE;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// Add IEC HDLC Setup object.
///////////////////////////////////////////////////////////////////////
int addIecHdlcSetup()
{
    int ret = 0;
    unsigned char ln[6] = {0, 0, 22, 0, 0, 255};
    if ((ret = INIT_OBJECT(hdlc, DLMS_OBJECT_TYPE_IEC_HDLC_SETUP, ln)) == 0)
    {
        hdlc.communicationSpeed = DLMS_BAUD_RATE_9600;
        hdlc.windowSizeReceive = hdlc.windowSizeTransmit = 1;
        hdlc.maximumInfoLengthTransmit = hdlc.maximumInfoLengthReceive = 128;
        hdlc.inactivityTimeout = 120;
        hdlc.deviceAddress = 0x10;
    }
    settings.hdlc = &hdlc;
    return ret;
}

// Create objects and load values from EEPROM.
int createObjects()
{
    int ret;
    OA_ATTACH(settings.base.objects, ALL_OBJECTS);
    if ((ret = addLogicalDeviceName()) != 0 ||
        (ret = addSapAssignment()) != 0 ||
        (ret = addEventCode()) != 0 ||
        (ret = addUnixTime()) != 0 ||
        (ret = addInvocationCounter()) != 0 ||
        (ret = addClockObject()) != 0 ||
        (ret = addRegisterObject()) != 0 ||
        (ret = addAssociationNone()) != 0 ||
        (ret = addAssociationHighGMac()) != 0 ||
        (ret = addSecuritySetupHighGMac()) != 0 ||
        (ret = addPushSetup()) != 0 ||
        (ret = addscriptTableGlobalMeterReset()) != 0 ||
        (ret = addscriptTableDisconnectControl()) != 0 ||
        (ret = addscriptTableActivateTestMode()) != 0 ||
        (ret = addscriptTableActivateNormalMode()) != 0 ||
        (ret = addLoadProfileProfileGeneric()) != 0 ||
        (ret = addEventLogProfileGeneric()) != 0 ||
        (ret = addActionScheduleDisconnectOpen()) != 0 ||
        (ret = addActionScheduleDisconnectClose()) != 0 ||
        (ret = addDisconnectControl()) != 0 ||
        (ret = addIecHdlcSetup()) != 0 ||
        (ret = oa_verify(&settings.base.objects)) != 0 ||
        (ret = svr_initialize(&settings)) != 0)
    {
        GXTRACE_INT(("Failed to start the meter!"), ret);
        executeTime = 0;
        return ret;
    }
    if ((ret = loadSettings()) != 0)
    {
        GXTRACE_INT(("Failed to load settings!"), ret);
        if ((ret = saveSettings()) != 0)
        {
            GXTRACE_INT(("Failed to save settings!"), ret);
            return ret;
        }
        executeTime = 0;
        return ret;
    }
    updateState(GURUX_EVENT_CODES_POWER_UP);
    GXTRACE(("Meter started."), NULL);
    return 0;
}

int svr_findObject(
    dlmsSettings *settings,
    DLMS_OBJECT_TYPE objectType,
    int sn,
    unsigned char *ln,
    gxValueEventArg *e)
{
    GXTRACE_LN(("findObject"), objectType, ln);
    // TFM: solo 0.0.40.0.0.255 (asociación actual) se resuelve a la asociación del cliente;
    // antes, cualquier Association LN inexistente se resolvía también a ella.
    static const unsigned char CURRENT_ASSOCIATION[6] = {0, 0, 40, 0, 0, 255};
    if (objectType == DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME && memcmp(ln, CURRENT_ASSOCIATION, 6) == 0)
    {
        uint16_t pos;
        objectArray objects;
        gxObject *tmp[6];
        oa_attach(&objects, tmp, sizeof(tmp) / sizeof(tmp[0]));
        objects.size = 0;
        if (oa_getObjects(&settings->objects, DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME, &objects) == 0)
        {
            gxAssociationLogicalName *a;
            for (pos = 0; pos != objects.size; ++pos)
            {
                if (oa_getByIndex(&objects, pos, (gxObject **)&a) == 0)
                {
                    if (a->clientSAP == settings->clientAddress &&
                        a->authenticationMechanismName.mechanismId == settings->authentication)
                    {
                        e->target = (gxObject *)a;
                        break;
                    }
                }
            }
        }
    }
    if (e->target == NULL)
    {
        GXTRACE_LN(("Unknown object"), objectType, ln);
    }
    return 0;
}

/**
  Find restricting object.
*/
int getRestrictingObject(dlmsSettings *settings,
                         gxValueEventArg *e,
                         gxObject **obj,
                         short *index)
{
    int ret;
    dlmsVARIANT *it, *it2;
    if ((ret = va_getByIndex(e->parameters.Arr, 0, &it)) != 0)
    {
        return ret;
    }
    DLMS_OBJECT_TYPE ot;
    unsigned char *ln;
    if ((ret = va_getByIndex(it->Arr, 0, &it2)) != 0)
    {
        return ret;
    }
    ot = it2->iVal;
    if ((ret = va_getByIndex(it->Arr, 1, &it2)) != 0)
    {
        return ret;
    }
    ln = it2->byteArr->data;
    if ((ret = va_getByIndex(it->Arr, 3, &it2)) != 0)
    {
        return ret;
    }
    *index = it2->iVal;
    if ((ret = oa_findByLN(&settings->objects, ot, ln, obj)) != 0)
    {
        return ret;
    }
    return ret;
}

///////////////////////////////////////////////////////////////////////
// TFM: convierte una cadena hexadecimal de exactamente 2 * n caracteres en n bytes.
///////////////////////////////////////////////////////////////////////
static int hexToBytes(const char *hex, unsigned char *out, size_t n)
{
    if (hex == NULL || strlen(hex) != 2 * n)
    {
        return -1;
    }
    for (size_t i = 0; i != n; ++i)
    {
        unsigned int byte;
        if (sscanf(hex + 2 * i, "%2x", &byte) != 1)
        {
            return -1;
        }
        out[i] = (unsigned char)byte;
    }
    return 0;
}

// TFM: huella de una clave (4 primeros bytes de su SHA-256), para identificarla sin revelarla.
static void logKeyFingerprint(const char *name, const unsigned char *key, size_t size)
{
    unsigned char hash[32];
    mbedtls_sha256(key, size, hash, 0);
    ESP_LOGI(TAG, "Huella %s: %02x%02x%02x%02x", name, hash[0], hash[1], hash[2], hash[3]);
}

///////////////////////////////////////////////////////////////////////
// TFM: identidad única de la placa (IEC 62056-5-3:2023, 4.1.3.4).
// System title = «TFM» + 5 últimos bytes de la MAC Wi-Fi, en el orden de la MAC.
// El mismo valor de 40 bits, en decimal, completa los 13 caracteres del Logical Device Name.
///////////////////////////////////////////////////////////////////////
static void calcular_identidad(void)
{
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    memcpy(SERVER_SYSTEM_TITLE, FLAG_ID, 3);
    memcpy(SERVER_SYSTEM_TITLE + 3, mac + 1, 5);
    NUMERO_SERIE = 0;
    for (int i = 1; i != 6; ++i)
    {
        NUMERO_SERIE = (NUMERO_SERIE << 8) | mac[i];
    }
    SERIAL_NUMBER = (uint32_t)NUMERO_SERIE;
}

///////////////////////////////////////////////////////////////////////
// TFM: persistencia de los invocation counters en NVS, con reserva por bloques.
// - "servidor": IC con el que el contador cifra sus mensajes. Si se repitiera con la misma clave,
//   se repetiría el IV de GCM (NIST SP 800-38D, apdo. 8.2.1).
// - "cliente": IC mínimo que el contador acepta del cliente 4. Si volviera a 1, se aceptarían
//   de nuevo mensajes antiguos del cliente (repetición).
// En NVS se guarda el límite reservado (valor actual + CONFIG_TFM_IC_BLOQUE), no cada valor: la flash
// admite un número limitado de borrados. Tras un corte, el contador continúa desde el límite guardado;
// se pierden como mucho CONFIG_TFM_IC_BLOQUE valores, pero nunca se repite ninguno.
///////////////////////////////////////////////////////////////////////
#define IC_NVS_NAMESPACE "tfm_ic"
static uint32_t icServerLimit = 0;
static uint32_t icClientLimit = 0;
static uint32_t icNvsWrites = 0;

static uint32_t icLoad(const char *key)
{
    nvs_handle_t handle;
    uint32_t value = 0;
    if (nvs_open(IC_NVS_NAMESPACE, NVS_READONLY, &handle) == ESP_OK)
    {
        nvs_get_u32(handle, key, &value);
        nvs_close(handle);
    }
    return value;
}

static void icSave(const char *key, uint32_t value)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(IC_NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err == ESP_OK)
    {
        err = nvs_set_u32(handle, key, value);
        if (err == ESP_OK)
        {
            err = nvs_commit(handle);
        }
        nvs_close(handle);
    }
    if (err != ESP_OK)
    {
        // Sin reserva guardada no se puede garantizar la unicidad del IV: se detiene el contador.
        ESP_LOGE(TAG, "No se pudo guardar el invocation counter «%s»: %s", key, esp_err_to_name(err));
        abort();
    }
    ++icNvsWrites;
    ESP_LOGI(TAG, "IC «%s» reservado hasta %lu (escrituras en NVS: %lu)", key, (unsigned long)value, (unsigned long)icNvsWrites);
}

// Reserva un bloque nuevo cuando el valor en uso se acerca al límite guardado. Se llama antes y
// después de procesar cada petición; una petición consume muy pocos valores (uno por APDU cifrada).
static void icReserve(void)
{
    const uint32_t block = CONFIG_TFM_IC_BLOQUE;
    if (settings.base.cipher.invocationCounter + block / 2 >= icServerLimit)
    {
        icServerLimit = settings.base.cipher.invocationCounter + block;
        icSave("servidor", icServerLimit);
    }
    if (securitySetupHighGMac.minimumInvocationCounter + block / 2 >= icClientLimit)
    {
        icClientLimit = securitySetupHighGMac.minimumInvocationCounter + block;
        icSave("cliente", icClientLimit);
    }
}

// Al arrancar, continúa desde los límites guardados y reserva el primer bloque.
static void icRestore(void)
{
    uint32_t server = icLoad("servidor");
    uint32_t client = icLoad("cliente");
    if (server > settings.base.cipher.invocationCounter)
    {
        settings.base.cipher.invocationCounter = server;
    }
    if (client > securitySetupHighGMac.minimumInvocationCounter)
    {
        securitySetupHighGMac.minimumInvocationCounter = client;
    }
    icServerLimit = icClientLimit = 0;
    icReserve();
    ESP_LOGI(TAG, "Invocation counters restaurados: servidor %lu, cliente %lu (bloque %d)",
             (unsigned long)settings.base.cipher.invocationCounter,
             (unsigned long)securitySetupHighGMac.minimumInvocationCounter, CONFIG_TFM_IC_BLOQUE);
}

///////////////////////////////////////////////////////////////////////
// TFM: claves renovadas con key_transfer, persistentes en NVS (espacio "tfm_claves").
// Gurux deja las claves recibidas en el objeto Security setup (guek, gak) y en settings.base.kek, y
// después de cualquier key_transfer copia al cifrado TODAS las claves del objeto. Como el objeto se
// inicializa con las claves de prueba públicas de Gurux, una transferencia de solo la GUEK dejaba la
// AK pública. Por eso el objeto se sincroniza con las claves reales al arrancar.
// Limitación del prototipo: NVS guarda las claves sin cifrar (no se usa el cifrado de flash/NVS del
// ESP32-S3); un contador real las guardaría en un elemento seguro o en NVS cifrada.
///////////////////////////////////////////////////////////////////////
// El espacio de NVS (KEYS_NVS_NAMESPACE) depende de la suite: "tfm_claves" o "tfm_claves_s2".
static unsigned char kekBackup[TFM_KEY_SIZE];

static int keysLoadFromNvs(unsigned char *ek, unsigned char *ak, unsigned char *kek)
{
    nvs_handle_t handle;
    size_t lenEk = TFM_KEY_SIZE, lenAk = TFM_KEY_SIZE, lenKek = TFM_KEY_SIZE;
    int ok = 0;
    if (nvs_open(KEYS_NVS_NAMESPACE, NVS_READONLY, &handle) == ESP_OK)
    {
        ok = nvs_get_blob(handle, "ek", ek, &lenEk) == ESP_OK && lenEk == TFM_KEY_SIZE &&
             nvs_get_blob(handle, "ak", ak, &lenAk) == ESP_OK && lenAk == TFM_KEY_SIZE &&
             nvs_get_blob(handle, "kek", kek, &lenKek) == ESP_OK && lenKek == TFM_KEY_SIZE;
        nvs_close(handle);
    }
    return ok;
}

static esp_err_t keysSaveToNvs(const unsigned char *ek, const unsigned char *ak, const unsigned char *kek)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(KEYS_NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err == ESP_OK)
    {
        if ((err = nvs_set_blob(handle, "ek", ek, TFM_KEY_SIZE)) == ESP_OK &&
            (err = nvs_set_blob(handle, "ak", ak, TFM_KEY_SIZE)) == ESP_OK &&
            (err = nvs_set_blob(handle, "kek", kek, TFM_KEY_SIZE)) == ESP_OK)
        {
            err = nvs_commit(handle);
        }
        nvs_close(handle);
    }
    return err;
}

// Copia las claves en uso al objeto Security setup, para que key_transfer no aplique las de Gurux.
static void keysSyncSecuritySetup(void)
{
    bb_clear(&securitySetupHighGMac.guek);
    bb_set(&securitySetupHighGMac.guek, settings.base.cipher.blockCipherKey.data, settings.base.cipher.blockCipherKey.size);
    bb_clear(&securitySetupHighGMac.gak);
    bb_set(&securitySetupHighGMac.gak, settings.base.cipher.authenticationKey.data, settings.base.cipher.authenticationKey.size);
    // Sin difusión: la GBEK vacía no se aplica al cifrado (server.c solo copia claves no vacías).
    bb_clear(&securitySetupHighGMac.gbek);
}

// Al arrancar, las claves renovadas guardadas en NVS sustituyen a las de fábrica del sdkconfig.
static void keysRestore(void)
{
    unsigned char ek[TFM_KEY_SIZE], ak[TFM_KEY_SIZE], kek[TFM_KEY_SIZE];
    if (keysLoadFromNvs(ek, ak, kek))
    {
        bb_clear(&settings.base.cipher.blockCipherKey);
        bb_set(&settings.base.cipher.blockCipherKey, ek, TFM_KEY_SIZE);
        bb_clear(&settings.base.cipher.authenticationKey);
        bb_set(&settings.base.cipher.authenticationKey, ak, TFM_KEY_SIZE);
        bb_clear(&settings.base.kek);
        bb_set(&settings.base.kek, kek, TFM_KEY_SIZE);
        ESP_LOGI(TAG, "Claves: renovadas (NVS)");
    }
    else
    {
        ESP_LOGI(TAG, "Claves: de fábrica (sdkconfig)");
    }
    memset(ek, 0, sizeof(ek));
    memset(ak, 0, sizeof(ak));
    memset(kek, 0, sizeof(kek));
    keysSyncSecuritySetup();
}

int init_dlms()
{
    int ret;
    dlmsMutex = xSemaphoreCreateMutex();
    // Initialize serialization settings.
    ser_init(&serializerSettings);
    serializerSettings.ignoredAttributes = NON_SERIALIZED_OBJECTS;
    serializerSettings.count = sizeof(NON_SERIALIZED_OBJECTS) / sizeof(NON_SERIALIZED_OBJECTS[0]);

    calcular_identidad();

    bb_attach(&reply, replyFrame, 0, sizeof(replyFrame));
    // Start server using logical name referencing and WRAPPER framing.
    svr_init(&settings, 1, DLMS_INTERFACE_TYPE_WRAPPER, WRAPPER_BUFFER_SIZE, PDU_BUFFER_SIZE, frameBuff, WRAPPER_BUFFER_SIZE, pduBuff, PDU_BUFFER_SIZE);
    // Allocate space for client challenge.
    BB_ATTACH(settings.base.ctoSChallenge, C2S_CHALLENGE, 0);
    // Allocate space for server challenge.
    BB_ATTACH(settings.base.stoCChallenge, S2C_CHALLENGE, 0);
    // TFM: claves propias de la placa (EK, AK y KEK de la suite configurada: AES-128 en la Suite 0,
    // AES-256 en la Suite 2) tomadas del sdkconfig local, que no se sube a Git. Sin claves válidas el
    // contador no arranca: nunca usa las claves de prueba públicas de Gurux. «static» corrige además un
    // fallo del ejemplo original: la KEK era una variable local y settings.base.kek quedaba apuntando a
    // memoria liberada al salir de init_dlms().
    static unsigned char KEK[TFM_KEY_SIZE];
    unsigned char ek[TFM_KEY_SIZE], ak[TFM_KEY_SIZE];
    if (hexToBytes(TFM_CLAVE_EK, ek, sizeof(ek)) != 0 ||
        hexToBytes(TFM_CLAVE_AK, ak, sizeof(ak)) != 0 ||
        hexToBytes(TFM_CLAVE_KEK, KEK, sizeof(KEK)) != 0)
    {
        ESP_LOGE(TAG, "Claves no configuradas: «Contador TFM» -> claves EK, AK y KEK de la Suite %d (%d caracteres hexadecimales).",
                 TFM_SUITE, 2 * TFM_KEY_SIZE);
        return DLMS_ERROR_CODE_INVALID_PARAMETER;
    }
    ESP_LOGI(TAG, "Security suite del cliente 4: %d (AES-GCM-%d)", TFM_SUITE, 8 * TFM_KEY_SIZE);
    // Gurux descifra el AARQ con la suite que ya tiene el servidor (cip_decrypt rechaza otra) y solo
    // copia la recibida después; sin esto, el AARQ de la Suite 2 se descifraba como AES-128 y fallaba.
    settings.base.cipher.suite = TFM_SUITE;
    BB_ATTACH(settings.base.kek, KEK, sizeof(KEK));
    bb_clear(&settings.base.cipher.blockCipherKey);
    bb_set(&settings.base.cipher.blockCipherKey, ek, sizeof(ek));
    bb_clear(&settings.base.cipher.authenticationKey);
    bb_set(&settings.base.cipher.authenticationKey, ak, sizeof(ak));
    memset(ek, 0, sizeof(ek));
    memset(ak, 0, sizeof(ak));
    // TFM: el cifrado usa el mismo system title que anuncia Security setup (antes, «ABCDEFGH» de Gurux).
    bb_clear(&settings.base.cipher.systemTitle);
    bb_set(&settings.base.cipher.systemTitle, SERVER_SYSTEM_TITLE, sizeof(SERVER_SYSTEM_TITLE));
    // Add COSEM objects.
    if ((ret = createObjects()) != 0)
    {
        return ret;
    }
    keysRestore();
    icRestore();
    // Set default clock.
    settings.defaultClock = &clock1;

    // Push service uses the same settings as main service.
    // This makes possible to used different settings for push service.
    svr_init(&pushSettings, 1, DLMS_INTERFACE_TYPE_WRAPPER, WRAPPER_BUFFER_SIZE, PDU_BUFFER_SIZE, frameBuff, WRAPPER_BUFFER_SIZE, pduBuff, PDU_BUFFER_SIZE);
    // Allocate space for client challenge.
    BB_ATTACH(pushSettings.base.ctoSChallenge, C2S_CHALLENGE, 0);
    // Allocate space for server challenge.
    BB_ATTACH(pushSettings.base.stoCChallenge, S2C_CHALLENGE, 0);
    BB_ATTACH(pushSettings.base.kek, KEK, sizeof(KEK));
    pushSettings.base.cipher.suite = TFM_SUITE;
    OA_ATTACH(pushSettings.base.objects, ALL_OBJECTS);
    return 0;
}

/*Show partition info.*/
void showPartitionInfo()
{
    esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, NULL);
    while (it != NULL)
    {
        const esp_partition_t *p = esp_partition_get(it);
        //        ESP_LOGI(TAG, "Found: label=%s, type=0x%x, subtype=0x%x, addr=0x%x",
        //                 p->label, p->type, p->subtype, p->address);
        ESP_LOGI(TAG, "Found partition: %s (type %d, subtype 0x%02x)",
                 p->label, p->type, p->subtype);
        it = esp_partition_next(it);
    }
    esp_partition_iterator_release(it);
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND)
    {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);
    ejecutar_prueba_inicial();
    ejecutar_e1();
    ejecutar_energia();
    // showPartitionInfo();
    ESP_ERROR_CHECK(init_dlms());
    e2_registrar("arranque");
    led_iniciar(disconnectControl.outputState == 0);   // rojo si el suministro quedó desconectado
    esp_netif_init();

    esp_event_loop_create_default();
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    ESP_LOGI(TAG, "Connecting to SSID: %s", WIFI_SSID);

    ESP_LOGI(TAG, "----------------------------------------------------------");
    ESP_LOGI(TAG, "Authentication levels:");
    ESP_LOGI(TAG, "Public (None): Client address 16 (0x10)");
    ESP_LOGI(TAG, "Head-end (HighGMac): Client address 4 (0x04)");
    ESP_LOGI(TAG, "----------------------------------------------------------");
    ESP_LOGI(TAG, "System Title");
    ESP_LOG_BUFFER_HEX_LEVEL(TAG, settings.base.cipher.systemTitle.data, settings.base.cipher.systemTitle.size, ESP_LOG_INFO);
    // TFM: las claves no se imprimen; solo su huella, para comprobar cuáles hay cargadas.
    logKeyFingerprint("EK ", settings.base.cipher.blockCipherKey.data, settings.base.cipher.blockCipherKey.size);
    logKeyFingerprint("AK ", settings.base.cipher.authenticationKey.data, settings.base.cipher.authenticationKey.size);
    logKeyFingerprint("KEK", settings.base.kek.data, settings.base.kek.size);

    if (settings.base.preEstablishedSystemTitle != NULL)
    {
        ESP_LOGI(TAG, "Pre-established System title");
        ESP_LOG_BUFFER_HEX_LEVEL(TAG, settings.base.preEstablishedSystemTitle->data, settings.base.preEstablishedSystemTitle->size, ESP_LOG_INFO);
    }
    else
    {
        ESP_LOGI(TAG, "No pre-established System title");
    }
    ESP_LOGI(TAG, "----------------------------------------------------------");

    // Connect to Wi-Fi (SSID + PASSWORD are set in sdkconfig)
    wifi_config_t wifi_config = {
        .sta = {
            .ssid = WIFI_SSID,
            .password = WIFI_PASS,
        }};
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_config));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &on_got_ip, NULL, NULL));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, &on_wifi_disconnected, NULL, NULL));
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_connect();
    // TFM: sincronización del reloj por SNTP. Empieza sola en cuanto hay red; hasta entonces
    // el reloj marca 1970. Si un cliente DLMS escribe la hora, la siguiente sincronización la corrige.
    esp_sntp_config_t sntp_config = ESP_NETIF_SNTP_DEFAULT_CONFIG(CONFIG_TFM_NTP_SERVER);
    sntp_config.sync_cb = on_time_sync;
    ESP_ERROR_CHECK(esp_netif_sntp_init(&sntp_config));
    ESP_LOGI(TAG, "Servidor NTP: %s", CONFIG_TFM_NTP_SERVER);
    // Start DLMS server task
    // La curva se crea antes para que el servidor conozca su tarea (E2).
    xTaskCreate(loadProfileTask, "curva_carga", 4096, NULL, 4, &tareaCurva);
    xTaskCreate(dlms_server, "dlms_server", CONFIG_TFM_PILA_DLMS, NULL, 5, NULL);
}

void handleProfileGenericActions(
    gxValueEventArg *it)
{
    if (it->index == 1)
    {
        // Profile generic clear is called. Clear data.
        // TFM: se liberan las filas (antes solo se ponía entriesInUse a 0).
        obj_clearProfileGenericBuffer(&((gxProfileGeneric *)it->target)->buffer);
        ((gxProfileGeneric *)it->target)->entriesInUse = 0;
    }
    else if (it->index == 2)
    {
        // Increase power value before each load profile read to increase the value.
        // This is needed for demo purpose only.
        if (it->target == BASE(loadProfile))
        {
            readActivePowerValue();
        }
        captureProfileGeneric(((gxProfileGeneric *)it->target));
    }
    saveSettings();
}

/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_preRead(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    DLMS_OBJECT_TYPE type;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        GXTRACE_LN(("svr_preRead: "), e->target->objectType, e->target->logicalName);
        // TFM: atributo inexistente en la clase -> object-undefined (Gurux respondía hardware-fault).
        if (e->index > obj_attributeCount(e->target))
        {
            e->error = DLMS_ERROR_CODE_UNDEFINED_OBJECT;
            e->handled = 1;
            continue;
        }
        // Let framework handle Logical Name read.
        if (e->index == 1)
        {
            continue;
        }

        // Get target type.
        type = (DLMS_OBJECT_TYPE)e->target->objectType;
        // Let Framework will handle Association objects and profile generic automatically.
        if (type == DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME ||
            type == DLMS_OBJECT_TYPE_ASSOCIATION_SHORT_NAME)
        {
            continue;
        }
        // Update value by one every time when user reads register.
        if (e->target == BASE(activePowerL1) && e->index == 2)
        {
            readActivePowerValue();
        }
        // Get time if user want to read date and time.
        if (e->target == BASE(clock1) && e->index == 2)
        {
            gxtime dt;
            time_now(&dt, 1);
            if (e->value.byteArr == NULL)
            {
                e->value.byteArr = (gxByteBuffer *)gxmalloc(sizeof(gxByteBuffer));
                BYTE_BUFFER_INIT(e->value.byteArr);
            }
            // TFM: cosem_setDateTimeAsOctetString() ya escribe etiqueta y longitud;
            // byteArray = 1 evita que el servidor vuelva a codificarlo (36 B -> 18 B).
            bb_clear(e->value.byteArr);
            e->error = cosem_setDateTimeAsOctetString(e->value.byteArr, &dt);
            e->value.vt = DLMS_DATA_TYPE_OCTET_STRING;
            e->byteArray = 1;
            e->handled = 1;
        }
        else if (e->target->objectType == DLMS_OBJECT_TYPE_PROFILE_GENERIC && e->index == 2 && e->selector != 0)
        {
            // TFM: acceso selectivo propio (selectores 1 y 2); la lectura completa la hace Gurux.
            if (e->value.byteArr == NULL)
            {
                e->value.byteArr = (gxByteBuffer *)gxmalloc(sizeof(gxByteBuffer));
                BYTE_BUFFER_INIT(e->value.byteArr);
            }
            bb_clear(e->value.byteArr);
            e->error = readProfileSelective((gxProfileGeneric *)e->target, e, e->value.byteArr);
            e->value.vt = DLMS_DATA_TYPE_OCTET_STRING;
            e->byteArray = 1;
            e->handled = 1;
        }
        // Update Unix time.
        if (e->target == BASE(unixTime) && e->index == 2)
        {
            gxtime dt;
            time_now(&dt, 0);
            e->value.ulVal = time_toUnixTime2(&dt);
            e->value.vt = DLMS_DATA_TYPE_UINT32;
            e->handled = 1;
        }
    }
}

/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_preWrite(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    char str[25];
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        // TFM: atributo inexistente en la clase -> object-undefined.
        if (e->index > obj_attributeCount(e->target))
        {
            e->error = DLMS_ERROR_CODE_UNDEFINED_OBJECT;
            e->handled = 1;
            continue;
        }
        hlp_getLogicalNameToString(e->target->logicalName, str);
        GXTRACE("Writing", str);
    }
}

void sendPush_task(void *pvParameter)
{
    char buff[32];
    gxPushSetup *push = (gxPushSetup *)pvParameter;
    if (!(push->destination.size < sizeof(buff)))
    {
        vTaskDelete(NULL); // End task.
        return;
    }
    strncpy(buff, (char *)push->destination.data, push->destination.size);
    buff[push->destination.size + 1] = '\0';
    char *colon = strchr(buff, ':');
    if (!colon)
    {
        vTaskDelete(NULL); // End task.
        return;
    }
    *colon = '\0';
    gxByteBuffer *bb;
    struct sockaddr_in dest_addr;
    dest_addr.sin_addr.s_addr = inet_addr(buff);
    dest_addr.sin_family = AF_INET;
    dest_addr.sin_port = htons(atoi(colon + 1));
    ESP_LOGI(TAG, "sendPush %s: %d", buff, atoi(colon + 1));
    int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
    if (sock < 0)
    {
        ESP_LOGE(TAG, "Socket creation failed: errno %d", errno);
        vTaskDelete(NULL); // End task.
        return;
    }
    int ret = connect(sock, (struct sockaddr *)&dest_addr, sizeof(dest_addr));
    if (ret != 0)
    {
        ESP_LOGE(TAG, "Socket unable to connect: errno %d", errno);
    }
    else
    {

        int pos;
        if (push->pushObjectList.size == 0)
        {
            GXTRACE(("sendPush Failed. No objects selected."), NULL);
        }
        message messages;
        mes_init(&messages);
        if ((ret = notify_generatePushSetupMessages(&settings.base, 0, push, &messages)) == 0)
        {
            for (pos = 0; pos != messages.size; ++pos)
            {
                bb = messages.data[pos];
                if ((ret = send(sock, (char *)bb->data, bb->size, 0)) == -1)
                {
                    break;
                }
            }
        }
        else
        {
            GXTRACE(("generatePushSetupMessages Failed."), NULL);
        }
        mes_clear(&messages);
    }
    close(sock);
    vTaskDelete(NULL); // End task.
}

/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_preAction(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        GXTRACE_LN(("svr_preAction: "), e->target->objectType, e->target->logicalName);
        // TFM: key_transfer. Se guarda la KEK por si la transferencia falla a medias, y solo se admiten
        // claves de cifrado unicast (0), autenticación (2) y KEK (3): sin difusión, la GBEK (1) se rechaza.
        if (e->target == BASE(securitySetupHighGMac) && e->index == 2)
        {
            memcpy(kekBackup, settings->kek.data, sizeof(kekBackup));
            dlmsVARIANT *it, *type;
            for (int i = 0; e->parameters.vt == DLMS_DATA_TYPE_ARRAY && i != e->parameters.Arr->size; ++i)
            {
                if (va_getByIndex(e->parameters.Arr, i, &it) != 0 || va_getByIndex(it->Arr, 0, &type) != 0 ||
                    type->cVal == DLMS_GLOBAL_KEY_TYPE_BROADCAST_ENCRYPTION)
                {
                    e->error = DLMS_ERROR_CODE_INCONSISTENT_CLASS_OR_OBJECT;
                    e->handled = 1;
                    break;
                }
            }
            continue;
        }
        if (e->target->objectType == DLMS_OBJECT_TYPE_PROFILE_GENERIC)
        {
            handleProfileGenericActions(e);
            e->handled = 1;
        }
        else if (e->target == BASE(activePowerL1))
        {
            // Set default value for active power.
            activePowerL1Value = 0;
            e->handled = 1;
        }
        else if (e->target == BASE(pushSetup) && e->index == 1)
        {
            updateState(GURUX_EVENT_CODES_PUSH);
            xTaskCreate(sendPush_task, "sendPush", 4096, (void *)e->target, 5, NULL);
            e->handled = 1;
        }
        // If client wants to clear EEPROM data using Global meter reset script.
        else if (e->target == BASE(scriptTableGlobalMeterReset) && e->index == 1)
        {
            // Erase old data.
            const esp_partition_t *part = esp_partition_find_first(
                ESP_PARTITION_TYPE_DATA,
                0x40,
                "storage");
            esp_partition_erase_range(part, 0, part->size);
            updateState(GURUX_EVENT_CODES_GLOBAL_METER_RESET);
            e->handled = 1;
        }
        else if (e->target == BASE(disconnectControl))
        {
            updateState(GURUX_EVENT_CODES_OUTPUT_RELAY_STATE);
            // TFM: el LED de estado se pone en rojo mientras el suministro está desconectado.
            if (e->index == 1)
            {
                ESP_LOGI(TAG, "Desconexión remota del suministro.");
                led_desconectado(true);
            }
            else if (e->index == 2)
            {
                ESP_LOGI(TAG, "Reconexión remota del suministro.");
                led_desconectado(false);
            }
        }
        else if (e->target == BASE(scriptTableActivateTestMode))
        {
            // Activate test mode.
            testMode = 1;
        }
        else if (e->target == BASE(scriptTableActivateNormalMode))
        {
            // Activate normal mode.
            testMode = 0;
        }
    }
}

/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_postRead(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        GXTRACE_LN(("svr_postRead: "), e->target->objectType, e->target->logicalName);
    }
}
/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_postWrite(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        GXTRACE_LN(("svr_postWrite: "), e->target->objectType, e->target->logicalName);
        if (e->target == BASE(clock1) && e->index == 2)
        {
            struct timeval now = {.tv_sec = time_toUnixTime2(&clock1.time), .tv_usec = 0};
            settimeofday(&now, NULL);
            updateState(GURUX_EVENT_CODES_TIME_CHANGE);
            e->handled = 1;
        }
        if (e->target->objectType == DLMS_OBJECT_TYPE_PROFILE_GENERIC)
        {
            // Use want to change capture objects.
            if (e->index == 3)
            {
                saveSettings();
                // Clear buffer if user changes captured objects.
                gxValueEventArg it;
                ve_init(&it);
                it.index = 1;
                handleProfileGenericActions(&it);
                // Count how many rows fit to the buffer.
                ((gxProfileGeneric *)e->target)->profileEntries = getProfileGenericBufferMaxRowCount(((gxProfileGeneric *)e->target));
                if (((gxProfileGeneric *)e->target)->captureObjects.size != 0)
                {
                    gxKey *k = NULL;
                    arr_getByIndex(&((gxProfileGeneric *)e->target)->captureObjects, 0, (void **)&k);
                    // Set 1st object to sort object.
                    ((gxProfileGeneric *)e->target)->sortObject = (gxObject *)k->key;
                }
                else
                {
                    ((gxProfileGeneric *)e->target)->sortObject = NULL;
                }
            }
            // Use want to change max amount of profile entries.
            else if (e->index == 8)
            {
                // Count how many rows fit to the buffer.
                uint16_t maxCount = getProfileGenericBufferMaxRowCount(((gxProfileGeneric *)e->target));
                // If use try to set max profileEntries bigger than can fit to allocated memory.
                if (maxCount < ((gxProfileGeneric *)e->target)->profileEntries)
                {
                    ((gxProfileGeneric *)e->target)->profileEntries = maxCount;
                }
            }
        }
        if (e->error == 0)
        {
            // Save settings to EEPROM.
            if ((ret = saveSettings(e->target, GET_ATTRIBUTE(e->index))) != 0)
            {
                GXTRACE_INT(("Failed to save settings!"), ret);
                e->error = ret;
            }
            if ((ret = loadSettings()) != 0)
            {
                GXTRACE_INT(("Failed to load settings!"), ret);
                e->error = ret;
            }
        }
        else
        {
            // Reject changes loading previous settings if there is an error.
            loadSettings();
        }
    }
    // Reset execute time to update execute time if user add new execute times or changes the time.
    executeTime = 0;
}

/////////////////////////////////////////////////////////////////////////////
//
/////////////////////////////////////////////////////////////////////////////
void svr_postAction(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
        GXTRACE_LN(("svr_postAction: "), e->target->objectType, e->target->logicalName);
        // TFM: key_transfer. Aquí las claves nuevas están en el objeto y en la KEK, pero el servidor aún
        // no las ha copiado al cifrado (lo hace después de preparar la respuesta, cifrada con las antiguas).
        if (e->target == BASE(securitySetupHighGMac) && e->index == 2)
        {
            if (e->error == 0 && !e->handled)
            {
                esp_err_t err = keysSaveToNvs(securitySetupHighGMac.guek.data, securitySetupHighGMac.gak.data, settings->kek.data);
                if (err != ESP_OK)
                {
                    // Sin guardar, el contador perdería las claves al reiniciar: se deshace el cambio.
                    ESP_LOGE(TAG, "key_transfer: no se pudieron guardar las claves (%s)", esp_err_to_name(err));
                    e->error = DLMS_ERROR_CODE_HARDWARE_FAULT;
                }
            }
            if (e->error != 0 || e->handled)
            {
                // Transferencia rechazada o fallida a medias: se restauran las claves anteriores.
                bb_clear(&settings->kek);
                bb_set(&settings->kek, kekBackup, sizeof(kekBackup));
                keysSyncSecuritySetup();
                ESP_LOGW(TAG, "key_transfer rechazado (%d): se mantienen las claves anteriores", e->error);
            }
            else
            {
                ESP_LOGI(TAG, "key_transfer aplicado y guardado en NVS");
                led_renovacion();
                logKeyFingerprint("EK ", securitySetupHighGMac.guek.data, securitySetupHighGMac.guek.size);
                logKeyFingerprint("AK ", securitySetupHighGMac.gak.data, securitySetupHighGMac.gak.size);
                logKeyFingerprint("KEK", settings->kek.data, settings->kek.size);
            }
            memset(kekBackup, 0, sizeof(kekBackup));
            continue;
        }
        // Check is client changing the settings with action.
        if (svr_isChangedWithAction(e->target->objectType, e->index))
        {
            // Save settings to EEPROM.
            if (e->error == 0)
            {
                saveSettings();
            }
            else
            {
                // Load default settings if there is an error.
                loadSettings();
            }
        }
    }
}

unsigned char svr_isTarget(
    dlmsSettings *settings,
    unsigned long serverAddress,
    unsigned long clientAddress)
{
    GXTRACE(("svr_isTarget."), NULL);
    objectArray objects;
    oa_init(&objects);
    unsigned char ret = 0;
    uint16_t pos;
    gxObject *tmp[6];
    oa_attach(&objects, tmp, sizeof(tmp) / sizeof(tmp[0]));
    objects.size = 0;
    if (oa_getObjects(&settings->objects, DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME, &objects) == 0)
    {
        gxAssociationLogicalName *a;
        for (pos = 0; pos != objects.size; ++pos)
        {
            if (oa_getByIndex(&objects, pos, (gxObject **)&a) == 0)
            {
                if (a->clientSAP == clientAddress)
                {
                    ret = 1;
                    switch (a->authenticationMechanismName.mechanismId)
                    {
                    case DLMS_AUTHENTICATION_NONE:
                        // Client connects without authentication.
                        GXTRACE(("Connecting without authentication."), NULL);
                        break;
                    case DLMS_AUTHENTICATION_LOW:
                        // Client connects using low authentication.
                        GXTRACE(("Connecting using Low authentication."), NULL);
                        break;
                    default:
                        // Client connects using High authentication.
                        GXTRACE(("Connecting using High authentication."), NULL);
                        break;
                    }
                    settings->proposedConformance = a->xDLMSContextInfo.conformance;
                    settings->expectedClientSystemTitle = NULL;
                    // Set Invocation counter value.
                    settings->expectedInvocationCounter = NULL;
                    // Client can establish a ciphered connection only with Security Suite 1.
                    settings->expectedSecuritySuite = 0;
                    // Security policy is not defined by default. Client can connect using any security policy.
                    settings->expectedSecurityPolicy = 0xFF;
                    if (a->securitySetup != NULL)
                    {
                        // Set expected client system title. If this is set only client that is using expected client system title can connect to the meter.
                        if (a->securitySetup->clientSystemTitle.size == 8)
                        {
                            settings->expectedClientSystemTitle = a->securitySetup->clientSystemTitle.data;
                        }
                        // GMac authentication uses innocation counter.
                        if (a->securitySetup == &securitySetupHighGMac)
                        {
                            // Set invocation counter value. If this is set client's invocation counter must match with server IC.
                            settings->expectedInvocationCounter = &securitySetupHighGMac.minimumInvocationCounter;
                        }

                        // Set security suite that client must use.
                        settings->expectedSecuritySuite = a->securitySetup->securitySuite;
                        // Set security policy that client must use if it is set.
                        if (a->securitySetup->securityPolicy != 0)
                        {
                            settings->expectedSecurityPolicy = a->securitySetup->securityPolicy;
                        }
                    }
                    break;
                }
            }
        }
    }
    if (ret == 0)
    {
        GXTRACE_INT(("Invalid authentication level."), clientAddress);
        // Authentication is now allowed. Meter is quiet and doesn't return an error.
    }
    else
    {
        // If address is not broadcast or serial number.
        // Remove logical address from the server address.
        unsigned char broadcast = (serverAddress & 0xFFFF) == 0x3FFF || (serverAddress & 0xFF) == 0x7F;
        if (!(broadcast ||
              (serverAddress & 0x3FFF) == SERIAL_NUMBER % 10000 + 1000))
        {
            ret = 0;
            // Find address from the SAP table.
            gxSapAssignment *sap;
            objects.size = 0;
            if (oa_getObjects(&settings->objects, DLMS_OBJECT_TYPE_SAP_ASSIGNMENT, &objects) == 0)
            {
                gxSapItem *it;
                uint16_t sapIndex, pos;
                for (sapIndex = 0; sapIndex != objects.size; ++sapIndex)
                {
                    if (oa_getByIndex(&objects, sapIndex, (gxObject **)&sap) == 0)
                    {
                        for (pos = 0; pos != sap->sapAssignmentList.size; ++pos)
                        {
                            if (arr_getByIndex(&sap->sapAssignmentList, pos, (void **)&it) == 0)
                            {
                                // Check server address with one byte.
                                if (((serverAddress & 0xFFFFFF00) == 0 && (serverAddress & 0x7F) == it->id) ||
                                    // Check server address with two bytes.
                                    ((serverAddress & 0xFFFF0000) == 0 && (serverAddress & 0x7FFF) == it->id))
                                {
                                    ret = 1;
                                    break;
                                }
                            }
                        }
                    }
                }
            }
            oa_empty(&objects);
        }
        // Set serial number as meter address if broadcast is used.
        if (broadcast)
        {
            settings->serverAddress = SERIAL_NUMBER % 10000 + 1000;
        }
        if (ret == 0)
        {
            GXTRACE_INT(("Invalid server address"), serverAddress);
        }
    }
    return ret;
}

DLMS_SOURCE_DIAGNOSTIC svr_validateAuthentication(
    dlmsServerSettings *settings,
    DLMS_AUTHENTICATION authentication,
    gxByteBuffer *password)
{
    GXTRACE(("svr_validateAuthentication"), NULL);
    if (authentication == DLMS_AUTHENTICATION_NONE)
    {
        // Uncomment this if authentication is always required.
        // return DLMS_SOURCE_DIAGNOSTIC_AUTHENTICATION_MECHANISM_NAME_REQUIRED;
        return DLMS_SOURCE_DIAGNOSTIC_NONE;
    }
    // Hith authentication levels are check on phase two.
    return DLMS_SOURCE_DIAGNOSTIC_NONE;
}

// Get attribute access level for profile generic.
DLMS_ACCESS_MODE getProfileGenericAttributeAccess(
    dlmsSettings *settings,
    gxObject *obj,
    unsigned char index)
{
    // Only read is allowed for event log.
    if (obj == BASE(eventLog))
    {
        return DLMS_ACCESS_MODE_READ;
    }
    // Write is allowed only for High authentication.
    if (settings->authentication > DLMS_AUTHENTICATION_LOW)
    {
        switch (index)
        {
        case 3: // captureObjects.
            return DLMS_ACCESS_MODE_READ_WRITE;
        case 4: // capturePeriod
            return DLMS_ACCESS_MODE_READ_WRITE;
        case 8: // Profile entries.
            return DLMS_ACCESS_MODE_READ_WRITE;
        default:
            break;
        }
    }
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for Push Setup.
DLMS_ACCESS_MODE getPushSetupAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    // Write is allowed only for High authentication.
    if (settings->authentication > DLMS_AUTHENTICATION_LOW)
    {
        switch (index)
        {
        case 2: // Object List
        case 3: // Destination And Method
        case 4: // Communication Window
        case 5: // Randomisation Start Interval
        case 6: // Number Of Retries
        case 7: // Repetition Delay
            return DLMS_ACCESS_MODE_READ_WRITE;
        default:
            break;
        }
    }
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for Disconnect Control.
DLMS_ACCESS_MODE getDisconnectControlAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for register schedule.
DLMS_ACCESS_MODE getActionSchduleAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    // Write is allowed only for High authentication.
    if (settings->authentication > DLMS_AUTHENTICATION_LOW)
    {
        switch (index)
        {
        case 4: // Execution time.
            return DLMS_ACCESS_MODE_READ_WRITE;
        default:
            break;
        }
    }
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for register.
DLMS_ACCESS_MODE getRegisterAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for data objects.
DLMS_ACCESS_MODE getDataAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for script table.
DLMS_ACCESS_MODE getScriptTableAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for IEC HDLS setup.
DLMS_ACCESS_MODE getHdlcSetupAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    // Write is allowed only for High authentication.
    if (settings->authentication > DLMS_AUTHENTICATION_LOW)
    {
        switch (index)
        {
        case 2: // Communication speed.
        case 7:
        case 8:
            return DLMS_ACCESS_MODE_READ_WRITE;
        default:
            break;
        }
    }
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for association LN.
DLMS_ACCESS_MODE getAssociationAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    // If secret
    if (settings->authentication == DLMS_AUTHENTICATION_LOW && index == 7)
    {
        return DLMS_ACCESS_MODE_READ_WRITE;
    }
    return DLMS_ACCESS_MODE_READ;
}

// Get attribute access level for security setup.
DLMS_ACCESS_MODE getSecuritySetupAttributeAccess(
    dlmsSettings *settings,
    unsigned char index)
{
    // Only client system title is writable.
    if (settings->authentication > DLMS_AUTHENTICATION_LOW && index == 4)
    {
        return DLMS_ACCESS_MODE_READ_WRITE;
    }
    return DLMS_ACCESS_MODE_READ;
}

// TFM: indica si el objeto está en la lista del cliente público.
static unsigned char isPublicObject(gxObject *obj)
{
    for (uint16_t pos = 0; pos != sizeof(PUBLIC_OBJECTS) / sizeof(PUBLIC_OBJECTS[0]); ++pos)
    {
        if (PUBLIC_OBJECTS[pos] == obj)
        {
            return 1;
        }
    }
    return 0;
}

/**
 * Get attribute access level.
 */
DLMS_ACCESS_MODE svr_getAttributeAccess(
    dlmsSettings *settings,
    gxObject *obj,
    unsigned char index)
{
    GXTRACE("svr_getAttributeAccess", NULL);
    // TFM: el cliente público solo lee los objetos de su lista; para el resto, read-write-denied.
    if (settings->authentication == DLMS_AUTHENTICATION_NONE)
    {
        return isPublicObject(obj) ? DLMS_ACCESS_MODE_READ : DLMS_ACCESS_MODE_NONE;
    }
    if (index == 1)
    {
        return DLMS_ACCESS_MODE_READ;
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_ASSOCIATION_LOGICAL_NAME)
    {
        return getAssociationAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_PROFILE_GENERIC)
    {
        return getProfileGenericAttributeAccess(settings, obj, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_PUSH_SETUP)
    {
        return getPushSetupAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_DISCONNECT_CONTROL)
    {
        return getDisconnectControlAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_DISCONNECT_CONTROL)
    {
        return getDisconnectControlAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_ACTION_SCHEDULE)
    {
        return getActionSchduleAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_SCRIPT_TABLE)
    {
        return getScriptTableAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_REGISTER)
    {
        return getRegisterAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_DATA)
    {
        return getDataAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_IEC_HDLC_SETUP)
    {
        return getHdlcSetupAttributeAccess(settings, index);
    }
    if (obj->objectType == DLMS_OBJECT_TYPE_SECURITY_SETUP)
    {
        return getSecuritySetupAttributeAccess(settings, index);
    }
    // Only clock write is allowed.
    if (settings->authentication == DLMS_AUTHENTICATION_LOW)
    {
        if (obj->objectType == DLMS_OBJECT_TYPE_CLOCK)
        {
            return DLMS_ACCESS_MODE_READ_WRITE;
        }
        return DLMS_ACCESS_MODE_READ;
    }
    // All writes are allowed.
    return DLMS_ACCESS_MODE_READ_WRITE;
}

/**
 * Get method access level.
 */
DLMS_METHOD_ACCESS_MODE svr_getMethodAccess(
    dlmsSettings *settings,
    gxObject *obj,
    unsigned char index)
{
    // TFM: el cliente público no invoca métodos; el head-end (4) puede invocarlos todos,
    // incluidos key_transfer (Security setup) y la desconexión remota (Disconnect control).
    if (settings->authentication == DLMS_AUTHENTICATION_NONE)
    {
        return DLMS_METHOD_ACCESS_MODE_NONE;
    }
    return DLMS_METHOD_ACCESS_MODE_ACCESS;
}

/////////////////////////////////////////////////////////////////////////////
// Client has made connection to the server.
/////////////////////////////////////////////////////////////////////////////
int svr_connected(
    dlmsServerSettings *settings)
{
    if (settings->base.connected == DLMS_CONNECTION_STATE_HDLC)
    {
        GXTRACE(("svr_connected to HDLC level."), NULL);
    }
    else if ((settings->base.connected & DLMS_CONNECTION_STATE_DLMS) != 0)
    {
        GXTRACE(("svr_connected DLMS level."), NULL);
    }
    return 0;
}

/**
 * Client has try to made invalid connection. Password is incorrect.
 *
 * @param connectionInfo
 *            Connection information.
 */
int svr_invalidConnection(dlmsServerSettings *settings)
{
    GXTRACE(("svr_invalidConnection"), NULL);
    updateState(GURUX_EVENT_CODES_WRONG_PASSWORD);
    return 0;
}

/////////////////////////////////////////////////////////////////////////////
// Client has close the connection.
/////////////////////////////////////////////////////////////////////////////
int svr_disconnected(
    dlmsServerSettings *settings)
{
    GXTRACE(("svr_disconnected"), NULL);
    if (settings->base.cipher.security != 0 && (settings->base.connected & DLMS_CONNECTION_STATE_DLMS) != 0)
    {
        // Save Invocation counter value when connection is closed.
        // saveSettings();
    }
    return 0;
}

void svr_preGet(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
    gxValueEventArg *e;
    int ret, pos;
    for (pos = 0; pos != args->size; ++pos)
    {
        if ((ret = vec_getByIndex(args, pos, &e)) != 0)
        {
            return;
        }
    }
}

void svr_postGet(
    dlmsSettings *settings,
    gxValueEventCollection *args)
{
}