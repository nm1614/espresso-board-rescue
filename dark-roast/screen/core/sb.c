/* SPDX-License-Identifier: GPL-3.0-or-later */
/* sb.c - serial protocol, scene selection and the shared scenes.
 *
 * Board 2 sends ANSI APC strings, ESC _ <kind><args> ESC \ (a terminal
 * ignores them). "H2" starts the game; it then sends "B7" and switches its
 * UART to 76,800 baud, so we follow. With no good message for 3 s at 76,800 we
 * drop back to 9,600, and if 9,600 only gives garbage for 3 s we try 76,800
 * (the display was reset mid-game). */
#include "sb.h"
#include "gfx.h"
#include "mathx.h"

__attribute__((weak)) void sb_plat_par(void (*fn)(void *ctx, int part), void *ctx)
{
    fn(ctx, 0);
    fn(ctx, 1);
}

uint32_t sb_rng = 0x2545F491;

enum { SC_BOOT, SC_IDLE, SC_ROAST };
static int scene;
static uint32_t boot_t, last_valid, last_frame, nframes, baud_t, junk, baud = 9600;
static char buf[72];
static int st, n;                                 /* parser: 0 text, 1 ESC, 2 APC, 3 APC+ESC */

uint32_t sb_frames(void) { return nframes; }

const char *sb_scene(void)
{
    static const char *names[] = {"boot", "idle", "roast"};
    return names[scene];
}

void sb_init(uint32_t now)
{
    scene = SC_BOOT;
    boot_t = now;
    last_valid = now - 100000;
    last_frame = now - 1000;
    baud_t = now;
    nframes = 0;
    st = 0;
    baud = 9600;
    roast_reset(now);
}

static void dispatch(uint32_t now)
{
    char k = buf[0];
    const char *a = buf + 1;
    last_valid = now;
    junk = 0;
    if (k == 'H') {
        roast_reset(now);
        scene = SC_ROAST;
        return;
    }
    if (k == 'B' && a[0] == '7') {
        baud = 76800;
        baud_t = now;
        return;
    }
    scene = SC_ROAST;                              /* also when we joined mid-game */
    roast_msg(k, a, now);
}

void sb_rx(uint8_t c, uint32_t now)
{
    switch (st) {
    case 0:
        if (c == 0x1B) st = 1;
        else junk++;
        break;
    case 1:
        if (c == '_') { st = 2; n = 0; }
        else { st = c == 0x1B ? 1 : 0; junk++; }
        break;
    case 2:
        if (c == 0x1B) st = 3;
        else if (c < 0x20 || c > 0x7E || n >= (int)sizeof buf - 1) { st = 0; junk++; }
        else buf[n++] = (char)c;
        break;
    case 3:
        st = 0;
        if (c == '\\' && n > 0) {
            buf[n] = 0;
            dispatch(now);
        } else {
            junk++;
        }
        break;
    }
}

uint32_t sb_baud(uint32_t now)
{
    if (baud == 76800 && now - last_valid > 3000 && now - baud_t > 3000) {
        baud = 9600;
        baud_t = now;
        junk = 0;
    } else if (baud == 9600 && junk > 40 && now - last_valid > 3000 && now - baud_t > 3000) {
        baud = 76800;
        baud_t = now;
        junk = 0;
    }
    return baud;
}

/* ------------------------------------------------------------ shared art */
void sb_bg(void)
{
    g_vgrad(0, 0, SW, SH, C_BG1, C_BG0);
}

/* espresso cup on a saucer; fill 0..1, steam 0..1 */
void sb_cup(float cx, float by, float w, float fill, uint32_t now, float steam)
{
    float h = w * 0.62f, x = cx - w / 2, y = by - h;
    g_ellipse(cx, by + 3, w * 0.72f, 5, 0xE9E2D8, 255);
    g_fill((int)(cx - w * 0.72f), (int)by + 3, (int)(w * 1.44f), 1, 0xB8AFA4);
    g_arc(x + w + 2, y + h * 0.42f, h * 0.24f, -1.3f, 1.3f, 3, 0xEFE9E0, 255);
    float ly = by - (h - 3) * fill;
    for (int yy = (int)y; yy < (int)by; yy++) {
        float t = ((float)yy + 0.5f - y) / h;
        float xl = x + w * 0.12f * t, xr = x + w - w * 0.12f * t;
        for (int xx = (int)(xl + 0.5f); xx < (int)(xr + 0.5f); xx++) {
            if (xx < 0 || xx >= SW || yy < 0 || yy >= SH) continue;
            uint32_t c;
            if (fill > 0 && yy >= (int)ly) {
                if (yy < (int)ly + 3) c = (xx > x + w * 0.3f && xx < x + w * 0.5f && yy == (int)ly) ? 0xE8BF8A : C_CREMA;
                else c = 0x4A2612;
            } else {
                float u = ((float)xx - x) / w;          /* body: light from the left */
                c = u < 0.35f ? mixc(0xD8D0C5, 0xFFFFFF, (int)(u / 0.35f * 256)) : mixc(0xFFFFFF, 0xC9C0B4, (int)((u - 0.35f) / 0.65f * 256));
            }
            fb[yy][xx] = c565(c);
        }
    }
    g_fill_a((int)x, (int)y, (int)w, 2, 0, 31);
    if (steam > 0) {
        for (int i = 0; i < 3; i++) {
            float sx = cx - w * 0.22f + (float)i * w * 0.22f;
            float px = 0, py = 0;
            for (int k = 0; k <= 14; k++) {
                float yy = y - 3 - (float)k * 2.2f;
                float xx = sx + m_sin((float)now / 260.0f + (float)k * 0.55f + (float)i * 2) * 3;
                if (k) g_line(px, py, xx, yy, 2, 0xFFFFFF, (int)(90 * steam * (1 - (float)k / 18)));
                px = xx; py = yy;
            }
        }
    }
}

/* The six buttons as they sit on the machine, three on each side of the
 * screen: B, up, left | right, down, A. lab: a word under each, or 0. */
void sb_keys(int x, int y, int w, const char *const *lab)
{
    int gap = w / 14, bw = (w - gap) / 6, h = lab ? 26 : 20;
    for (int i = 0; i < 6; i++) {
        int bx = x + i * bw + (i > 2 ? gap : 0) + 1, cw = bw - 2;
        float cx = (float)bx + (float)cw / 2, cy = (float)(y + h / 2 - 1), k = lab ? 1.3f : 1;
        uint32_t c = 0xC21C27;
        g_rrect(bx, y, cw, h, 4, 0xD9DCDF, 255);
        g_fill(bx + 2, y + h - 2, cw - 4, 2, 0x8D9399);
        if (i == 0) g_text(lab ? &f_sans12 : &f_sans8, "B", bx + cw / 2, y + h / 2 + (lab ? 4 : 2), c, 255, AL_CENTER);
        if (i == 1) g_tri(cx - 4 * k, cy + 3 * k, cx + 4 * k, cy + 3 * k, cx, cy - 4 * k, c, 255);
        if (i == 2) g_tri(cx + 3 * k, cy - 4 * k, cx + 3 * k, cy + 4 * k, cx - 4 * k, cy, c, 255);
        if (i == 3) g_tri(cx - 3 * k, cy - 4 * k, cx - 3 * k, cy + 4 * k, cx + 4 * k, cy, c, 255);
        if (i == 4) g_tri(cx - 4 * k, cy - 3 * k, cx + 4 * k, cy - 3 * k, cx, cy + 4 * k, c, 255);
        if (i == 5) g_text(lab ? &f_sans12 : &f_sans8, "A", bx + cw / 2, y + h / 2 + (lab ? 4 : 2), c, 255, AL_CENTER);
        if (lab) g_text(&f_sans10, lab[i], bx + cw / 2, y + h + 13, 0xBFA68C, 255, AL_CENTER);
    }
}

/* ---------------------------------------------------------------- scenes */
static void boot_scene(uint32_t now)
{
    g_fill(0, 0, SW, SH, 0);
    float p = m_clamp((float)(now - boot_t) / 1100.0f, 0, 1);
    g_text(&f_sans22, "GAME SCREEN", SW / 2, 112, C_CREAM, 255, AL_CENTER);
    g_text(&f_sans10, "320x240 - listening for the game board", SW / 2, 132, 0x9A8A7C, 255, AL_CENTER);
    g_fill(100, 150, 120, 4, 0x33261D);
    g_fill(100, 150, (int)(120 * p), 4, C_CREMA);
}

static void idle_scene(uint32_t now)
{
    char t[16];
    uint32_t best = sb_plat_load(0);
    sb_bg();
    sb_cup(160, 128, 64, 0.8f, now, 1);
    g_text(&f_sans34, "DARK ROAST", SW / 2, 48, 0xFF7A3D, 255, AL_CENTER);
    g_text(&f_sans12, "Waiting for the game board", SW / 2, 170, C_CREAM, 255, AL_CENTER);
    g_text(&f_sans10, "Switch the machine on to start", SW / 2, 190, 0xBFA68C, 255, AL_CENTER);
    if (best) {
        g_text(&f_sans10, "BEST", SW / 2 - 6, 222, 0x8F7D6E, 255, AL_RIGHT);
        g_text(&f_sans10, fmt_u(t, best), SW / 2 + 6, 222, 0x8F7D6E, 255, AL_LEFT);
    }
}

int sb_frame(uint32_t now)
{
    if (now - last_frame < 33) return 0;               /* 30 frames a second at most */
    float dt = (float)(now - last_frame) / 1000.0f;
    if (dt > 0.1f) dt = 0.1f;
    last_frame = now;
    nframes++;
    g_clip_reset();
    if (scene == SC_ROAST && now - last_valid > 3500)
        scene = SC_IDLE;                               /* the game re-sends everything every 2 s */
    if (scene == SC_BOOT && now - boot_t > 1400) scene = SC_IDLE;
    if (scene == SC_BOOT) boot_scene(now);
    else if (scene == SC_IDLE) idle_scene(now);
    else roast_frame(now, dt);
    g_clip_reset();
    return 1;
}
