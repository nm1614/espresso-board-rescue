/* SPDX-License-Identifier: GPL-3.0-or-later */
/* sb.h - the display core: everything the ESP32 display does apart from
 * talking to its own hardware. Shared, unchanged, by every build:
 *   esp32/      ESP-IDF firmware for the real display (ILI9341 or ST7789) and QEMU
 *   native/     a PC build that replays recorded serial streams to PNG files
 *
 * The platform feeds received serial bytes to sb_rx(), calls sb_frame()
 * often, pushes the frame when it returns 1, and sets its UART to sb_baud(). */
#ifndef SB_H
#define SB_H
#include <stdint.h>

/* platform hooks (each build provides them) */
uint32_t sb_plat_load(int slot);                  /* best scores, kept in flash */
void sb_plat_save(int slot, uint32_t value);
/* run fn(ctx, 0) and fn(ctx, 1), at the same time if there are two cores.
 * sb.c has a plain default; the ESP32 build replaces it. */
void sb_plat_par(void (*fn)(void *ctx, int part), void *ctx);

void sb_init(uint32_t now_ms);
void sb_rx(uint8_t byte, uint32_t now_ms);
int sb_frame(uint32_t now_ms);                    /* 1 = a new frame was drawn */
uint32_t sb_baud(uint32_t now_ms);                /* 9600 or 76800 */
uint32_t sb_frames(void);
const char *sb_scene(void);                       /* for tests: boot idle roast */

/* internal: shared by the views */
extern uint32_t sb_rng;
static inline uint32_t sb_rand(void)
{
    sb_rng ^= sb_rng << 13;
    sb_rng ^= sb_rng >> 17;
    sb_rng ^= sb_rng << 5;
    return sb_rng;
}
static inline float sb_randf(void) { return (float)(sb_rand() & 0xFFFFFF) / 16777216.0f; }

void roast_reset(uint32_t now);
void roast_msg(char kind, const char *arg, uint32_t now);
void roast_frame(uint32_t now, float dt);

/* shared drawing used by several scenes */
void sb_bg(void);
void sb_cup(float cx, float by, float w, float fill, uint32_t now, float steam);
void sb_keys(int x, int y, int w, const char *const *lab);

#define C_CREMA 0xD9A066
#define C_CREAM 0xF3E2C7
#define C_BG0 0x120C09
#define C_BG1 0x24170F

#endif
