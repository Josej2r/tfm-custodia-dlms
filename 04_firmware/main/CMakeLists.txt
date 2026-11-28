idf_component_register(SRCS "servidor_dlms.c" "prueba_aes.c" "prueba_e1.c" "prueba_e2.c" "prueba_energia.c" "estado_led.c"
                       INCLUDE_DIRS "."
                       REQUIRES gurux_dlms
                       PRIV_REQUIRES mbedtls esp_timer esp_psram spi_flash esp_partition
                                     nvs_flash esp_wifi esp_driver_rmt esp_driver_gpio esp_netif esp_event lwip)

# El código derivado del ejemplo de Gurux genera avisos de terceros que no deben detener la compilación.
set_source_files_properties("servidor_dlms.c" PROPERTIES COMPILE_OPTIONS
    "-Wno-unused-variable;-Wno-unused-function;-Wno-format;-Wno-maybe-uninitialized;-Wno-unused-but-set-variable;-Wno-incompatible-pointer-types;-Wno-int-conversion;-Wno-implicit-function-declaration")
