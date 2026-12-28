/* SPDX-License-Identifier: GPL-3.0-or-later */
/* gfx.h - drawing into the screen board's 320x240 RGB565 frame.
 *
 * The frame is reached through row pointers, so the platform can put it in
 * several smaller blocks of memory (the ESP32 has no 150 KB contiguous
 * block). Colours in the API are 0xRRGGBB; alpha is 0-255. Everything clips
 * to g_clip. No libc, no floats needed by callers (a few helpers use them). */
#ifndef GFX_H
#define GFX_H
#include <stdint.h>
#include "assets.h"

#define SW 320
#define SH 240

extern uint16_t *fb[SH];
typedef struct { int x0, y0, x1, y1; } clip_t;       /* x1, y1 exclusive */
extern clip_t g_clip;

static inline uint16_t c565(uint32_t c)
{
    return (uint16_t)(((c >> 8) & 0xF800) | ((c >> 5) & 0x07E0) | ((c >> 3) & 0x001F));
}

/* a = 0..32 */
static inline uint16_t blend565(uint16_t d, uint16_t s, uint32_t a)
{
    uint32_t bg = (d | ((uint32_t)d << 16)) & 0x07E0F81F;
    uint32_t fg = (s | ((uint32_t)s << 16)) & 0x07E0F81F;
    uint32_t r = ((((fg - bg) * a) >> 5) + bg) & 0x07E0F81F;
    return (uint16_t)(r | (r >> 16));
}

/* k = 0..32: darken */
static inline uint16_t shade565(uint16_t c, uint32_t k)
{
    uint32_t v = (c | ((uint32_t)c << 16)) & 0x07E0F81F;
    v = ((v * k) >> 5) & 0x07E0F81F;
    return (uint16_t)(v | (v >> 16));
}

uint32_t mixc(uint32_t c, uint32_t to, int k256);   /* blend 0xRRGGBB toward another */

void g_clip_set(int x, int y, int w, int h);
void g_clip_reset(void);
void g_fill(int x, int y, int w, int h, uint32_t c);
void g_fill_a(int x, int y, int w, int h, uint32_t c, int a);
void g_vgrad(int x, int y, int w, int h, uint32_t top, uint32_t bot);
void g_rrect(int x, int y, int w, int h, int r, uint32_t c, int a);
void g_rrect_line(int x, int y, int w, int h, int r, uint32_t c);
void g_ellipse(float cx, float cy, float rx, float ry, uint32_t c, int a);
void g_poly(const float *xy, int n, uint32_t c, int a);      /* convex */
void g_dot(float x, float y, float r, uint32_t c, int a);    /* round dot */
void g_line(float x0, float y0, float x1, float y1, float w, uint32_t c, int a);
void g_arc(float cx, float cy, float r, float a0, float a1, float w, uint32_t c, int a);
void g_tri(float x0, float y0, float x1, float y1, float x2, float y2, uint32_t c, int a);

enum { AL_LEFT, AL_CENTER, AL_RIGHT };
int g_text_w(const font_t *f, const char *s);
int g_text(const font_t *f, const char *s, int x, int y, uint32_t c, int a, int align);   /* y = baseline */

/* src RGB565, w x h, drawn scaled to dw x dh at (x, y); colmajor if stored by
 * columns; key = ART_KEY skips that colour (or -1); a = alpha 0-255 */
void g_blit(const uint16_t *src, int w, int h, int colmajor, int x, int y, int dw, int dh, int key, int a);

/* number to text */
char *fmt_u(char *buf, uint32_t v);

#endif
