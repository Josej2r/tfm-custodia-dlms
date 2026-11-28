# Componente ESP-IDF que compila la librería GuruxDLMS.c (servidor DLMS/COSEM).
# El código fuente está en el submódulo external/GuruxDLMS.c (versión fijada; licencia GPLv2).
set(GURUX_DIR "${CMAKE_CURRENT_LIST_DIR}/../../external/GuruxDLMS.c/development")

file(GLOB GURUX_SRCS "${GURUX_DIR}/src/*.c")

# TFM: con CONFIG_TFM_GCM_MBEDTLS se compila ciphering_tfm.c (parche: etiqueta GCM con mbedTLS)
# en lugar de ciphering.c de Gurux. Diferencias exactas en ciphering_tfm.patch.
if(CONFIG_TFM_GCM_MBEDTLS)
    list(REMOVE_ITEM GURUX_SRCS "${GURUX_DIR}/src/ciphering.c")
    list(APPEND GURUX_SRCS "${CMAKE_CURRENT_LIST_DIR}/ciphering_tfm.c")
endif()

# TFM: server_tfm.c sustituye a server.c de Gurux para liberar el búfer del RLRE en la liberación
# protegida (pérdida de unos 40 B de heap por sesión cifrada). Diferencias en server_tfm.patch.
list(REMOVE_ITEM GURUX_SRCS "${GURUX_DIR}/src/server.c")
list(APPEND GURUX_SRCS "${CMAKE_CURRENT_LIST_DIR}/server_tfm.c")

# aes_hsm_mbedtls.c es propio del TFM: el AES de bloque de Gurux con el acelerador del ESP32-S3.
idf_component_register(SRCS ${GURUX_SRCS} "aes_hsm_mbedtls.c"
                       INCLUDE_DIRS "${GURUX_DIR}/include"
                       PRIV_REQUIRES mbedtls)

# Opciones de compilación del ejemplo oficial de Gurux para ESP32 (Espressif/GuruxDLMSServerExample):
#  - GX_DLMS_MICROCONTROLLER: memoria estática, sin malloc dinámico en los buffers principales.
#  - DLMS_IGNORE_CLIENT: solo la parte servidor (el contador).
#  - DLMS_IGNORE_HIGH_MD5 / _SHA256: se descartan métodos HLS débiles o no usados (ver luring2018).
#  - DLMS_USE_EPOCH_TIME y GX_DLMS_SERIALIZER: hora en formato epoch y persistencia de objetos.
target_compile_definitions(${COMPONENT_LIB} PUBLIC
    GX_DLMS_MICROCONTROLLER
    DLMS_IGNORE_CLIENT
    DLMS_IGNORE_HIGH_SHA256
    DLMS_IGNORE_HIGH_MD5
    DLMS_USE_EPOCH_TIME
    GX_DLMS_SERIALIZER)

# TFM: AES por hardware (menú «Contador TFM» -> CONFIG_TFM_AES_HARDWARE). Sin ella, Gurux usa su
# AES por software (gxaes.c); se conservan las dos para compararlas en P3.
if(CONFIG_TFM_AES_HARDWARE)
    target_compile_definitions(${COMPONENT_LIB} PUBLIC DLMS_USE_AES_HARDWARE_SECURITY_MODULE)
endif()

# La librería de terceros genera avisos que no son nuestros; no deben detener la compilación.
target_compile_options(${COMPONENT_LIB} PRIVATE -Wno-unused-variable -Wno-unused-function
                       -Wno-format -Wno-maybe-uninitialized -Wno-unused-but-set-variable)
