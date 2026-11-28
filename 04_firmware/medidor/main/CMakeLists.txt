idf_component_register(SRCS "medidor.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES driver esp_driver_gpio esp_driver_rmt esp_timer)
