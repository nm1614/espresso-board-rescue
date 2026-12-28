/* SPDX-License-Identifier: GPL-3.0-or-later */
/* main.c - the display firmware (ESP-IDF 5.3).
 *
 * Listens to the serial line of the game board (../README.md has the wiring;
 * receive only) and draws DARK ROAST with the shared core in ../../core. Two
 * display targets (menuconfig, "Game display"):
 *   SB_CYD   ESP32 "CYD", ST7789 or ILI9341 320x240 on HSPI (MOSI 13, SCK 14,
 *            CS 15, DC 2); backlight and serial input pins are settings;
 *            serial in on UART2
 *   SB_QEMU  Espressif QEMU's virtual RGB panel; serial in on UART0, so a
 *            recorded stream can be fed into -serial tcp:...
 *
 * The frame lives in four 60-row blocks (no 150 KB contiguous block exists
 * on the ESP32). Only changed rows are sent to the panel: a hash per row
 * finds them, and runs of changed rows go out by DMA, byte-swapped. */
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "esp_lcd_panel_ops.h"
#include "sb.h"
#include "gfx.h"
#if CONFIG_SB_CYD
#include "driver/spi_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_ili9341.h"
#include "esp_lcd_panel_vendor.h"
#else
#include "esp_lcd_qemu_rgb.h"
#endif

static const char *TAG = "roast";
static esp_lcd_panel_handle_t panel;
static nvs_handle_t nvs;

#if CONFIG_SB_CYD
#define UART_NUM UART_NUM_2
#define RX_PIN CONFIG_SB_RX_GPIO
#else
#define UART_NUM UART_NUM_0
#define RX_PIN UART_PIN_NO_CHANGE
#endif

/* ---------------------------------------------------------- best scores */
uint32_t sb_plat_load(int slot)
{
    uint32_t v = 0;
    char key[8] = "best0";
    key[4] = (char)('0' + slot);
    if (nvs) nvs_get_u32(nvs, key, &v);
    return v;
}

void sb_plat_save(int slot, uint32_t v)
{
    char key[8] = "best0";
    key[4] = (char)('0' + slot);
    if (nvs) {
        nvs_set_u32(nvs, key, v);
        nvs_commit(nvs);
    }
}

static uint32_t ms(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

/* -------------------------------------------------------------- display */
#if CONFIG_SB_CYD
#define CHUNK 20                                     /* rows per DMA transfer */
static uint16_t *dma_buf[2];
static SemaphoreHandle_t dma_done;
static uint32_t row_hash[SH];

static bool on_done(esp_lcd_panel_io_handle_t io, esp_lcd_panel_io_event_data_t *e, void *ctx)
{
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(dma_done, &woken);
    return woken == pdTRUE;
}

static esp_lcd_panel_io_handle_t io;

static esp_lcd_panel_io_handle_t io_open(int mhz)
{
    esp_lcd_panel_io_handle_t h;
    esp_lcd_panel_io_spi_config_t c = {
        .dc_gpio_num = 2, .cs_gpio_num = 15, .pclk_hz = mhz * 1000 * 1000,
        .lcd_cmd_bits = 8, .lcd_param_bits = 8, .spi_mode = 0, .trans_queue_depth = 4,
        .on_color_trans_done = on_done,
    };
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &c, &h));
    return h;
}

static void panel_open(int mhz)
{
    io = io_open(mhz);
    esp_lcd_panel_dev_config_t dev = {.reset_gpio_num = -1, .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR, .bits_per_pixel = 16};
#if CONFIG_SB_PANEL_ST7789
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io, &dev, &panel));
#else
    ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(io, &dev, &panel));
#endif
}

static void panel_orient(void)
{
    esp_lcd_panel_swap_xy(panel, true);              /* landscape, as the CYD is usually mounted */
#if CONFIG_SB_PANEL_ST7789
    esp_lcd_panel_mirror(panel, false, true);        /* its columns run the other way from the ILI9341's */
    esp_lcd_panel_invert_color(panel, true);         /* as the factory firmware does (INVON); without it the picture is a negative */
#else
    esp_lcd_panel_mirror(panel, true, true);
#endif
}

/* Is the panel's memory written correctly at this speed? Random pixels go
 * out at `mhz`, and come back over a slow link (RAMRD: one dummy byte, then
 * 3 bytes a pixel). Closes the open panel; the screen is still off. */
static int spi_test(int mhz)
{
    enum { ROWS = 16, N = 60 };                      /* N pixels read back per row */
    static uint8_t rd[1 + N * 3 + 3];
    int bad = 0, n = 0;
    uint32_t r = 0x5348;
    esp_lcd_panel_del(panel);
    esp_lcd_panel_io_del(io);
    panel_open(mhz);
    panel_orient();
    for (int i = 0; i < SW * ROWS; i++) {
        r ^= r << 13; r ^= r >> 17; r ^= r << 5;
        dma_buf[0][i] = (uint16_t)r;
    }
    for (int k = 0; k < 4; k++) {
        xSemaphoreTake(dma_done, portMAX_DELAY);
        esp_lcd_panel_draw_bitmap(panel, 0, 0, SW, ROWS, dma_buf[0]);
    }
    xSemaphoreTake(dma_done, portMAX_DELAY);
    xSemaphoreTake(dma_done, portMAX_DELAY);
    xSemaphoreGive(dma_done);
    xSemaphoreGive(dma_done);
    esp_lcd_panel_del(panel);
    esp_lcd_panel_io_del(io);
    io = io_open(5);
    for (int y = 0; y < ROWS; y++) {
        int x0 = y * 16;
        uint8_t cs[4] = {x0 >> 8, x0 & 255, (x0 + N - 1) >> 8, (x0 + N - 1) & 255}, rs[4] = {0, y, 0, y};
        esp_lcd_panel_io_tx_param(io, 0x2A, cs, 4);
        esp_lcd_panel_io_tx_param(io, 0x2B, rs, 4);
        esp_lcd_panel_io_rx_param(io, 0x2E, rd, 1 + N * 3);
        for (int i = 0; i < N; i++, n++) {
            uint16_t w = __builtin_bswap16(dma_buf[0][y * SW + x0 + i]);
            const uint8_t *p = rd + 1 + i * 3;
            int a5 = w >> 11, g6 = (w >> 5) & 63, b5 = w & 31;
            int ok = (p[1] >> 2) == g6 && (((p[0] >> 3) == a5 && (p[2] >> 3) == b5) || ((p[0] >> 3) == b5 && (p[2] >> 3) == a5));
            if (!ok && !bad++) ESP_LOGW(TAG, "row %d px %d: wrote %04x, read %02x %02x %02x", y, i, w, p[0], p[1], p[2]);
        }
    }
    esp_lcd_panel_io_del(io);
    ESP_LOGI(TAG, "panel test at %d MHz: %d of %d pixels wrong", mhz, bad, n);
    return bad == 0;
}

static void display_init(void)
{
    for (int b = 0; b < 4; b++) {
        uint16_t *blk = heap_caps_malloc(SW * 60 * 2, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        assert(blk);
        for (int y = 0; y < 60; y++) fb[b * 60 + y] = blk + y * SW;
    }
    for (int i = 0; i < 2; i++) {
        dma_buf[i] = heap_caps_malloc(SW * CHUNK * 2, MALLOC_CAP_DMA);
        assert(dma_buf[i]);
    }
    dma_done = xSemaphoreCreateCounting(2, 2);
    gpio_config_t bl = {.pin_bit_mask = 1ULL << CONFIG_SB_BACKLIGHT_GPIO, .mode = GPIO_MODE_OUTPUT};
    gpio_config(&bl);
    gpio_set_level(CONFIG_SB_BACKLIGHT_GPIO, 1);
    spi_bus_config_t bus = {
        .mosi_io_num = 13, .miso_io_num = 12, .sclk_io_num = 14,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = SW * CHUNK * 2 + 8,
    };
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));
    panel_open(40);
    esp_lcd_panel_reset(panel);
    esp_lcd_panel_init(panel);
    panel_orient();
    int mhz = spi_test(80) ? 80 : 40;                /* leaves the panel closed */
    ESP_LOGI(TAG, "panel SPI %d MHz", mhz);
    panel_open(mhz);
    panel_orient();
    esp_lcd_panel_disp_on_off(panel, true);
    memset(row_hash, 0xA5, sizeof row_hash);
}

static uint32_t hash_row(const uint16_t *p)
{
    uint32_t h = 2166136261u;
    const uint32_t *q = (const uint32_t *)p;
    for (int i = 0; i < SW / 2; i++) h = (h ^ q[i]) * 16777619u;
    return h;
}

static void present(void)
{
    int buf = 0;
    for (int y = 0; y < SH;) {
        uint32_t h = hash_row(fb[y]);
        if (h == row_hash[y]) { y++; continue; }
        int y0 = y, n = 0;
        while (y < SH && n < CHUNK) {                /* a run of changed rows */
            h = hash_row(fb[y]);
            if (h == row_hash[y] && n) break;
            row_hash[y] = h;
            uint16_t *d = dma_buf[buf] + n * SW;
            xSemaphoreTake(dma_done, portMAX_DELAY) == pdTRUE ? xSemaphoreGive(dma_done) : 0;
            for (int x = 0; x < SW; x++) d[x] = __builtin_bswap16(fb[y][x]);
            y++; n++;
        }
        xSemaphoreTake(dma_done, portMAX_DELAY);
        esp_lcd_panel_draw_bitmap(panel, 0, y0, SW, y0 + n, dma_buf[buf]);
        buf ^= 1;
    }
}
#else
static void display_init(void)
{
    esp_lcd_rgb_qemu_config_t cfg = {.width = SW, .height = SH, .bpp = RGB_QEMU_BPP_16};
    ESP_ERROR_CHECK(esp_lcd_new_rgb_qemu(&cfg, &panel));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
    uint16_t *qfb;
    ESP_ERROR_CHECK(esp_lcd_rgb_qemu_get_frame_buffer(panel, (void **)&qfb));
    for (int y = 0; y < SH; y++) fb[y] = qfb + y * SW;   /* draw straight into the panel */
}

/* esp_lcd_rgb_qemu_refresh() waits for QEMU's display loop, which never
 * runs without a window (-display none); ask for the update ourselves and
 * wait a bounded time. The frame is at 0x20000000 either way, where the
 * test runner reads it (QEMU monitor: pmemsave 0x20000000 153600 file). */
static void present(void)
{
    volatile uint32_t *dev = (volatile uint32_t *)0x21000000;
    dev[2] = 0;                                     /* update_from x=0 y=0 */
    dev[3] = (uint32_t)SW << 16 | SH;               /* update_to */
    dev[4] = 0x20000000;                            /* content: the frame itself */
    dev[5] = 1;                                     /* go */
    for (int i = 0; i < 20000 && (dev[5] & 1); i++) {}
}
#endif

/* ------------------------------------------------------------ two cores */
static TaskHandle_t par_task, par_caller;
static void (*volatile par_fn)(void *, int);
static void *volatile par_ctx;

static void par_worker(void *arg)
{
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        par_fn(par_ctx, 1);
        xTaskNotifyGive(par_caller);
    }
}

void sb_plat_par(void (*fn)(void *ctx, int part), void *ctx)
{
    par_fn = fn; par_ctx = ctx;
    par_caller = xTaskGetCurrentTaskHandle();
    xTaskNotifyGive(par_task);
    fn(ctx, 0);
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
}

/* ----------------------------------------------------------------- main */
void app_main(void)
{
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        nvs_flash_init();
    }
    if (nvs_open("roast", NVS_READWRITE, &nvs) != ESP_OK) nvs = 0;

    xTaskCreatePinnedToCore(par_worker, "par", 4096, NULL, 5, &par_task, 1);
    display_init();
    uart_config_t uc = {
        .baud_rate = 9600, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM, 4096, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_NUM, &uc));
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM, UART_PIN_NO_CHANGE, RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    sb_init(ms());
    ESP_LOGI(TAG, "display up: %d x %d, free heap %u", SW, SH, (unsigned)esp_get_free_heap_size());
    uint32_t baud = 9600, frames = 0, t_stat = ms(), draw_us = 0, push_us = 0;
    const char *last_scene = "";
    uint8_t rx[256];
    for (;;) {
        vTaskDelay(1);                              /* let the idle task (watchdog) run */
        int n = uart_read_bytes(UART_NUM, rx, sizeof rx, 0);
        uint32_t now = ms();
        for (int i = 0; i < n; i++) sb_rx(rx[i], now);
        uint32_t want = sb_baud(now);
        if (want != baud) {
            baud = want;
            uart_set_baudrate(UART_NUM, baud);
            ESP_LOGI(TAG, "serial %u baud", (unsigned)baud);
        }
        int64_t t0 = esp_timer_get_time();
        if (sb_frame(now)) {
            int64_t t1 = esp_timer_get_time();
            present();
            frames++;
            draw_us += (uint32_t)(t1 - t0);
            push_us += (uint32_t)(esp_timer_get_time() - t1);
        }
        if (strcmp(sb_scene(), last_scene)) {
            last_scene = sb_scene();
            ESP_LOGI(TAG, "scene %s", last_scene);
        }
        if (now - t_stat >= 5000) {
            unsigned f = frames ? frames : 1;
            ESP_LOGI(TAG, "%u fps, draw %u.%u ms, push %u.%u ms", (unsigned)(frames / 5), (unsigned)(draw_us / f / 1000),
                     (unsigned)(draw_us / f / 100 % 10), (unsigned)(push_us / f / 1000), (unsigned)(push_us / f / 100 % 10));
            frames = 0; draw_us = 0; push_us = 0; t_stat = now;
        }
    }
}
