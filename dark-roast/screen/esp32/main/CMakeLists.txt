idf_component_register(
    SRCS "main.c" "../../core/sb.c" "../../core/gfx.c" "../../core/roast.c" "../../core/assets.c" "../../core/assets_fb.c"
    INCLUDE_DIRS "." "../../core"
    REQUIRES esp_lcd esp_driver_uart esp_driver_spi esp_driver_gpio esp_driver_ledc nvs_flash esp_timer)
if(CONFIG_SB_THEME_FREEDOOM)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE SB_FREEDOOM=1)
endif()
target_compile_options(${COMPONENT_LIB} PRIVATE -O2 -Wno-unused-parameter)
