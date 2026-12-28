/* SPDX-License-Identifier: GPL-3.0-or-later */
/* roast.c - DARK ROAST on the screen board (protocol 2).
 *
 * Board 2 runs the game (../../board/game.c) and sends its state;
 * this draws it: a textured raycaster (walls, floor and ceiling), sliding
 * doors, depth-sorted sprites (enemies and pickups), the weapon, a minimap
 * and the status bar. Messages:
 *   M<mode>  0 title 1 play 3 dead 4 quit 5 level done 6 won
 *   L<n>     level            W<r><16 hex>  map row (tile codes)
 *   V<x4><y4><a2>   player, 1/256 tile and 1/256 turn
 *   E<i><x2><y2><s> enemy, 1/16 tile, state 0 idle 1 walk 2 shoot 3 hurt 4 dead
 *   T<j><t2><k><g>  item j at tile t2 (y<<4|x), kind 1 health 2 ammo 3 beans, g taken
 *   U<hp>,<ammo>,<score>,<level>    X<events>: f fire n empty h hurt k kill p pickup o door
 */
#include "sb.h"
#include "gfx.h"
#include "mathx.h"

#ifdef SB_FREEDOOM                            /* art from Freedoom: 8-bit pixels, a light table */
#include "assets_fd.h"
typedef uint8_t texel;
#define TEXW 128
#define TEXSH 7
#define FLATSH 9                              /* a 64 x 64 flat covers half a tile */
#define FLOOR_ART (fd_flats + fd_theme[theme][5] * 4096)
#define CEIL_ART (fd_flats + fd_theme[theme][6] * 4096)
#define WALL_ART(t) (fd_walls + fd_theme[theme][t] * 16384)
#define SHADE(p, k) light[k][p]
#define LEVEL_NAME(n) fd_names[(n) % FD_NNAMES]
#define UNIT (1 / 78.0f)                      /* tiles per sprite pixel */
static uint16_t light[33][256];
#else
typedef uint16_t texel;
#define TEXW 64
#define TEXSH 6
#define FLATSH 10
#define FLOOR_ART art_floor
#define CEIL_ART art_ceil
#define WALL_ART(t) (art_walls + (t) * 4096)
#define SHADE(p, k) shade565(p, k)
#define LEVEL_NAME(n) level_names[(n) < level_count ? (n) : 0]
#endif
#ifdef SB_FREEDOOM
static int theme;
#endif
static texel ram_floor[4096], ram_ceil[4096];  /* read for every pixel: too slow from flash */

#define VIEW_H 200
#define HOR 100
#define KPROJ 242.0f                          /* px per unit at distance 1: SW / 2 / PLANE */
#define PLANE 0.66f
#define NE 8
#define NI 16

static uint8_t map[16][16];
static uint32_t door_t[16][16];
static float ppx, ppy, pang;
static int have_view;
static uint32_t move_t;
static float bob, cam_h = 0.5f;
static struct { int known; float x, y, tx, ty; int st; uint32_t st_t, move_t; } en[NE];
static struct { int known, x, y, kind, taken; } it[NI];
static int hp = 100, ammo, score, lvl = -1, mode = -1, level = -1;
static uint32_t mode_t, level_t, fire_t, hurt_t, pick_t, kill_t, msg_t, title_t;
static char msg[28];
static uint32_t best;
static int new_best;
static float zbuf[SW];

#ifdef SB_FREEDOOM
#define TREASURE "GOLDEN CUP  +50 POINTS"
static const char *const ITEM_MSG[4] = {"", "MEDIKIT  +25 HEALTH", "BOX OF SHELLS  +10", TREASURE};
static const char *const KILL_MSG[3][3] = {
    {"BEAN THERE, SHOT THAT", "GROUNDED!", "HAS BEAN"},
    {"MUGGED!", "CUP-UT!", "LATTE LOSER"},
    {"UNPLUGGED PORTAFILTER", "KNOCKED OUT THE PUCK", "BASKET CASE"}};
static uint32_t kills_seen;
#define MSG_EMPTY "OUT OF SHELLS!"
#define MSG_KILL "KILL  +100"
#else
static const char *const ITEM_MSG[4] = {"", "ESPRESSO  +25 HEALTH", "COFFEE BEANS  +10", "BEAN BAG  +50 POINTS"};
#define MSG_EMPTY "OUT OF BEANS!"
#define MSG_KILL "BEAN ROASTED  +100"
#endif

#ifdef SB_FREEDOOM
static int monster(int i);
#endif

static void set_msg(const char *s, uint32_t now)
{
    int i = 0;
    for (; s[i] && i < 27; i++) msg[i] = s[i];
    msg[i] = 0;
    msg_t = now;
}

static void load_flats(void)
{
    for (int i = 0; i < 4096; i++) { ram_floor[i] = FLOOR_ART[i]; ram_ceil[i] = CEIL_ART[i]; }
}

static void load_level_map(int n)
{
#ifdef SB_FREEDOOM
    if (n >= 0) theme = n * FD_NTHEME / (n < level_count ? level_count : n + 1);
#endif
    load_flats();
    if (n < 0 || n >= level_count) return;
    for (int y = 0; y < 16; y++)
        for (int x = 0; x < 16; x++) {
            map[y][x] = level_maps[n * 256 + y * 16 + x];
            door_t[y][x] = 0;
        }
}

void roast_reset(uint32_t now)
{
#ifdef SB_FREEDOOM
    for (int k = 0; k < 33; k++)
        for (int i = 0; i < 256; i++) light[k][i] = shade565(fd_pal[i], (uint32_t)k);
#endif
    best = sb_plat_load(0);
    mode = -1;
    level = -1;
    have_view = 0;
    cam_h = 0.5f;
    for (int i = 0; i < NE; i++) en[i].known = 0;
    for (int i = 0; i < NI; i++) it[i].known = 0;
    hp = 100; ammo = 0; score = 0; lvl = 0;
    fire_t = hurt_t = pick_t = kill_t = msg_t = level_t = now - 100000;
    mode_t = title_t = now;
    msg[0] = 0;
    load_level_map(0);
}

static int hx(char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }
static int hex2(const char *s) { return hx(s[0]) << 4 | hx(s[1]); }

static int num(const char **s)
{
    int v = 0;
    while (**s >= '0' && **s <= '9') v = v * 10 + (*(*s)++ - '0');
    if (**s == ',') (*s)++;
    return v;
}

static void check_best(void)
{
    if ((uint32_t)score > best) {
        best = (uint32_t)score;
        new_best = 1;
        sb_plat_save(0, best);
    }
}

void roast_msg(char k, const char *a, uint32_t now)
{
    int i;
    switch (k) {
    case 'M': {
        int m = a[0] - '0';
        if (m != mode) {
            mode_t = now;
            if (m == 3 || m == 6) { new_best = 0; check_best(); }
            if (m == 0) title_t = now;
            if (m == 1) cam_h = 0.5f;
        }
        mode = m;
        break;
    }
    case 'L':
        i = a[0] - '0';
        if (i != level) {
            level = i;
            load_level_map(i);
            for (int j = 0; j < NE; j++) en[j].known = 0;
            for (int j = 0; j < NI; j++) it[j].known = 0;
            level_t = now;
        }
        break;
    case 'W': {
        int r = hx(a[0]);
        if (r < 0 || r > 15) break;
        for (int x = 0; x < 16 && a[1 + x]; x++) {
            int t = hx(a[1 + x]);
            if (map[r][x] == 4 && t == 6) door_t[r][x] = now ? now : 1;
            map[r][x] = (uint8_t)t;
        }
        break;
    }
    case 'V': {
        float nx = (float)(hex2(a) << 8 | hex2(a + 2)) / 256.0f;
        float ny = (float)(hex2(a + 4) << 8 | hex2(a + 6)) / 256.0f;
        float na = (float)hex2(a + 8) * (M_2PIf / 256.0f);
        if (have_view) {
            float d = m_sqrt((nx - ppx) * (nx - ppx) + (ny - ppy) * (ny - ppy));
            if (d > 0.001f && d < 1) { bob += d * 9; move_t = now; }
        }
        ppx = nx; ppy = ny; pang = na;
        have_view = 1;
        break;
    }
    case 'E':
        i = a[0] - '0';
        if (i < 0 || i >= NE) break;
        {
            float x = (float)hex2(a + 1) / 16.0f, y = (float)hex2(a + 3) / 16.0f;
            int s = a[5] - '0';
            if (!en[i].known) { en[i].x = x; en[i].y = y; en[i].st = s; en[i].st_t = now; }
            if (x != en[i].tx || y != en[i].ty) en[i].move_t = now;
            en[i].tx = x; en[i].ty = y;
            if (s != en[i].st) en[i].st_t = now;
#ifdef SB_FREEDOOM
            if (en[i].known && s == 4 && en[i].st != 4) set_msg(KILL_MSG[monster(i) % 3][kills_seen++ % 3], now);
#endif
            en[i].st = s;
            en[i].known = 1;
        }
        break;
    case 'T':
        i = hx(a[0]);
        if (i < 0 || i >= NI) break;
        {
            int t = hex2(a + 1), kind = a[3] - '0', taken = a[4] == '1';
            if (it[i].known && !it[i].taken && taken && kind >= 1 && kind <= 3) set_msg(ITEM_MSG[kind], now);
            it[i].x = t & 15; it[i].y = t >> 4; it[i].kind = kind; it[i].taken = taken; it[i].known = 1;
        }
        break;
    case 'U': {
        const char *p = a;
        int nhp = num(&p), nam = num(&p), nsc = num(&p), nlv = num(&p);
        hp = nhp; ammo = nam; score = nsc; lvl = nlv;
        break;
    }
    case 'X':
        for (; *a; a++) {
            if (*a == 'f') fire_t = now;
            else if (*a == 'n') set_msg(MSG_EMPTY, now);
            else if (*a == 'h') hurt_t = now;
            else if (*a == 'p') pick_t = now;
            else if (*a == 'k') {
                kill_t = now;
#ifndef SB_FREEDOOM
                set_msg(MSG_KILL, now);
#endif
            }
        }
        break;
    }
}

/* ------------------------------------------------------------- the view */
static inline int tile(int x, int y)
{
    return (x < 0 || y < 0 || x > 15 || y > 15) ? 1 : map[y][x];
}

static inline uint32_t fog(float d)                  /* 0..32 light by distance */
{
    float k = 1.15f - d * 0.11f;
    if (k > 1) k = 1;
    if (k < 0.12f) k = 0.12f;
    return (uint32_t)(k * 32);
}

typedef struct { float px, py, ang, camh; uint32_t now; int sprites; } view_t;

#ifdef SB_FREEDOOM
/* which monster enemy i is: all three kinds everywhere; the fancy ones creep in */
static int monster(int i)
{
    int n = level < 0 ? 0 : level, last = level_count > 1 ? level_count - 1 : 1;
    return (i + n) % 3 + ((i * 5 + 3) % 8 < n * 8 / last ? 3 : 0);
}

/* a sprite at its own size, top left at (x, y), clipped to the view or bar */
static void fd_draw(int id, int x, int y, int y_end)
{
    const fd_spr_t *s = fd_spr + id;
    for (int c = 0; c < s->w; c++) {
        if (x + c < 0 || x + c >= SW) continue;
        const uint8_t *col = fd_pix + s->off + c * s->h;
        for (int r = 0; r < s->h && y + r < y_end; r++)
            if (y + r >= 0 && col[r] != FD_KEY) fb[y + r][x + c] = fd_pal[col[r]];
    }
}

/* red status-bar digits, right-aligned */
static void fd_num(uint32_t v, int right, int y, int percent)
{
    char t[12];
    int n = 0;
    fmt_u(t, v);
    while (t[n]) n++;
    if (percent) fd_draw(fd_digit[10], right, y, SH);
    while (n--) {
        const int id = fd_digit[t[n] - '0'];
        right -= fd_spr[id].w;
        fd_draw(id, right, y, SH);
    }
}
#endif

/* One vertical half of the view (part 0 left, 1 right). The halves share
 * nothing they write, so the ESP32 draws them on its two cores at once. */
static void view_part(void *ctx, int part)
{
    const view_t *v = ctx;
    const float px = v->px, py = v->py, ang = v->ang, camh = v->camh;
    const uint32_t now = v->now;
    const int X0 = part * (SW / 2), X1 = X0 + SW / 2;
    float dx = m_cos(ang), dy = m_sin(ang), plx = -dy * PLANE, ply = dx * PLANE;
    /* floor and ceiling, a row at a time (fixed point along the row) */
    for (int y = HOR + 1; y < VIEW_H; y++) {
        float rd = KPROJ * camh / ((float)(y - HOR) + 0.5f);
        float rd_c = KPROJ * (1 - camh) / ((float)(y - HOR) + 0.5f);
        int yc = 2 * HOR - y;
        uint16_t *rf = fb[y], *rc = (yc >= 0) ? fb[yc] : 0;
        float lx = dx - plx, ly = dy - ply;
        int32_t fx = (int32_t)((px + rd * lx) * 65536), fy = (int32_t)((py + rd * ly) * 65536);
        int32_t sx = (int32_t)(rd * 2 * plx / SW * 65536), sy = (int32_t)(rd * 2 * ply / SW * 65536);
        int32_t cx = (int32_t)((px + rd_c * lx) * 65536), cy = (int32_t)((py + rd_c * ly) * 65536);
        int32_t csx = (int32_t)(rd_c * 2 * plx / SW * 65536), csy = (int32_t)(rd_c * 2 * ply / SW * 65536);
        uint32_t kf = fog(rd), kc = fog(rd_c) * 3 / 4;
        fx += sx * X0; fy += sy * X0; cx += csx * X0; cy += csy * X0;
        for (int x = X0; x < X1; x++) {
            rf[x] = SHADE(ram_floor[((fy >> FLATSH) & 63) * 64 + ((fx >> FLATSH) & 63)], kf);
            if (rc) rc[x] = SHADE(ram_ceil[((cy >> FLATSH) & 63) * 64 + ((cx >> FLATSH) & 63)], kc);
            fx += sx; fy += sy; cx += csx; cy += csy;
        }
    }
    for (int x = X0; x < X1; x++) fb[HOR][x] = 0;
    /* walls */
    for (int x = X0; x < X1; x++) {
        float cam = 2.0f * ((float)x + 0.5f) / SW - 1;
        float rdx = dx + plx * cam, rdy = dy + ply * cam;
        int mx = (int)px, my = (int)py, stx, sty, side = 0, t = 1;
        float ddx = rdx == 0 ? 1e30f : m_abs(1 / rdx), ddy = rdy == 0 ? 1e30f : m_abs(1 / rdy);
        float sdx, sdy, perp = 30, wx = 0, slide = 0;
        if (rdx < 0) { stx = -1; sdx = (px - (float)mx) * ddx; } else { stx = 1; sdx = ((float)mx + 1 - px) * ddx; }
        if (rdy < 0) { sty = -1; sdy = (py - (float)my) * ddy; } else { sty = 1; sdy = ((float)my + 1 - py) * ddy; }
        for (int i = 0; i < 48; i++) {
            if (sdx < sdy) { sdx += ddx; mx += stx; side = 0; } else { sdy += ddy; my += sty; side = 1; }
            t = tile(mx, my);
            if (t == 0) continue;
            perp = side == 0 ? sdx - ddx : sdy - ddy;
            wx = side == 0 ? py + perp * rdy : px + perp * rdx;
            wx -= (float)m_floor(wx);
            if (t == 6) {                              /* an open door; still sliding? */
                uint32_t dt = door_t[my & 15][mx & 15];
                if (!dt || now - dt >= 450) continue;
                slide = (float)(now - dt) / 450.0f;
                if (wx < slide) continue;
                t = 4;
            }
            break;
        }
        if (perp < 0.05f) perp = 0.05f;
        zbuf[x] = perp;
        int tex = (t >= 1 && t <= 5 ? t : 1) - 1;
        int tx = (int)((wx - slide) * TEXW);
        if (tx < 0) tx = 0;
        if (tx > TEXW - 1) tx = TEXW - 1;
        if ((side == 0 && rdx < 0) || (side == 1 && rdy > 0)) tx = TEXW - 1 - tx;
        const texel *col = WALL_ART(tex) + (tx << TEXSH);
        float top = HOR - KPROJ * (1 - camh) / perp, bot = HOR + KPROJ * camh / perp;
        int y0 = (int)top, y1 = (int)bot;
        uint32_t step = (uint32_t)(TEXW * 65536.0f / (bot - top));
        uint32_t ty = (uint32_t)(((float)y0 + 0.5f - top) * TEXW * 65536.0f / (bot - top));
        if (y0 < 0) { ty += step * (uint32_t)(-y0); y0 = 0; }
        if (y1 > VIEW_H) y1 = VIEW_H;
        uint32_t k = fog(perp);
        if (side) k = k * 3 / 4;
        for (int y = y0; y < y1; y++) {
            fb[y][x] = SHADE(col[(ty >> 16) & (TEXW - 1)], k);
            ty += step;
        }
    }
    if (!v->sprites) return;
    /* sprites, far to near */
    int n = 0;
#ifdef SB_FREEDOOM
    struct { float d, x, y; const fd_spr_t *s; } sp[NE + NI];
    for (int i = 0; i < NE; i++) {
        if (!en[i].known) continue;
        int fr;
        uint32_t t = now - en[i].st_t;
        if (en[i].st == 4) fr = t < 480 ? 5 + (int)(t / 120) : 9;
        else if (en[i].st == 2) fr = 4;
        else if (now - en[i].move_t < 350) fr = (now / 140 + (uint32_t)i) & 3;
        else fr = 0;
        sp[n].x = en[i].x; sp[n].y = en[i].y;
        sp[n].s = fd_spr + fd_mon[monster(i)][fr]; n++;
    }
    for (int i = 0; i < NI; i++) {
        if (!it[i].known || it[i].taken || it[i].kind < 1 || it[i].kind > 3) continue;
        sp[n].x = (float)it[i].x + 0.5f; sp[n].y = (float)it[i].y + 0.5f;
        sp[n].s = fd_spr + fd_item[it[i].kind - 1]; n++;
    }
#else
    struct { float d, x, y, size; const uint16_t *src; int w; } sp[NE + NI];
    for (int i = 0; i < NE; i++) {
        if (!en[i].known) continue;
        int fr;
        if (en[i].st == 4) fr = now - en[i].st_t < 260 ? 4 : 5;
        else if (en[i].st == 3) fr = 3;
        else if (en[i].st == 2) fr = 2;
        else if (now - en[i].move_t < 350) fr = (now / 170) & 1;
        else fr = 0;
        sp[n].x = en[i].x; sp[n].y = en[i].y; sp[n].size = 0.78f;
        sp[n].src = art_enemy + fr * 4096; sp[n].w = 64; n++;
    }
    for (int i = 0; i < NI; i++) {
        if (!it[i].known || it[i].taken || it[i].kind < 1 || it[i].kind > 3) continue;
        sp[n].x = (float)it[i].x + 0.5f; sp[n].y = (float)it[i].y + 0.5f; sp[n].size = 0.34f;
        sp[n].src = art_items + (it[i].kind - 1) * 1024; sp[n].w = 32; n++;
    }
#endif
    for (int i = 0; i < n; i++) {
        float rx = sp[i].x - px, ry = sp[i].y - py;
        sp[i].d = rx * dx + ry * dy;
    }
    for (int i = 1; i < n; i++)                        /* insertion sort, far first */
        for (int j = i; j > 0 && sp[j].d > sp[j - 1].d; j--) {
            __typeof__(sp[0]) tmp = sp[j]; sp[j] = sp[j - 1]; sp[j - 1] = tmp;
        }
    for (int i = 0; i < n; i++) {
        float depth = sp[i].d;
        if (depth < 0.2f) continue;
        float rx = sp[i].x - px, ry = sp[i].y - py;
        float lat = rx * -dy + ry * dx;
        float sxc = SW / 2.0f * (1 + lat / (depth * PLANE));
#ifdef SB_FREEDOOM
        const fd_spr_t *s = sp[i].s;
        float sc = KPROJ * UNIT / depth;              /* screen pixels per sprite pixel */
        float bot = HOR + KPROJ * camh / depth, top = bot - (float)s->h * sc;
        int x0 = (int)(sxc - (float)s->left * sc), x1 = x0 + (int)((float)s->w * sc);
        int y0 = (int)top, y1 = (int)bot;
        if (x1 <= x0 || y1 <= y0) continue;
        uint32_t k = fog(depth), step = (uint32_t)(65536 / sc);
        for (int x = x0 < X0 ? X0 : x0; x < x1 && x < X1; x++) {
            if (depth >= zbuf[x]) continue;
            uint32_t tx = ((uint32_t)(x - x0) * step) >> 16;
            if (tx >= s->w) tx = s->w - 1u;
            const uint8_t *col = fd_pix + s->off + tx * s->h;
            int y = y0 < 0 ? 0 : y0;
            uint32_t v16 = (uint32_t)(y - y0) * step;
            for (; y < y1 && y < VIEW_H; y++, v16 += step) {
                uint32_t ty = v16 >> 16;
                uint8_t p = col[ty < s->h ? ty : s->h - 1u];
                if (p != FD_KEY) fb[y][x] = light[k][p];
            }
        }
#else
        float hpx = KPROJ * sp[i].size / depth;
        float bot = HOR + KPROJ * camh / depth, top = bot - hpx;
        int x0 = (int)(sxc - hpx / 2), x1 = (int)(sxc + hpx / 2);
        int y0 = (int)top, y1 = (int)bot;
        uint32_t k = fog(depth);
        int w = sp[i].w;
        for (int x = x0 < X0 ? X0 : x0; x < x1 && x < X1; x++) {
            if (depth >= zbuf[x]) continue;
            int tx = (int)((float)(x - x0) * (float)w / (float)(x1 - x0));
            if (tx >= w) tx = w - 1;
            const uint16_t *col = sp[i].src + tx * w;
            for (int y = y0 < 0 ? 0 : y0; y < y1 && y < VIEW_H; y++) {
                int ty = (int)((float)(y - y0) * (float)w / (float)(y1 - y0));
                uint16_t p = col[ty < w ? ty : w - 1];
                if (p != ART_KEY) fb[y][x] = shade565(p, k);
            }
        }
#endif
    }
}

static void draw_view(float px, float py, float ang, float camh, uint32_t now, int sprites)
{
    view_t v = {px, py, ang, camh, now, sprites};
    sb_plat_par(view_part, &v);
}

/* -------------------------------------------------------------- overlays */
static void minimap(void)
{
    const int S = 3, X = SW - 16 * S - 6, Y = 6;
    g_fill_a(X - 2, Y - 2, 16 * S + 4, 16 * S + 4, 0, 130);
    for (int y = 0; y < 16; y++)
        for (int x = 0; x < 16; x++) {
            int t = map[y][x];
            if (t == 0 || t == 6) continue;
            uint32_t c = t == 4 ? 0xD08A30 : t == 5 ? 0x40E060 : t == 2 ? 0x8A6440 : t == 3 ? 0x9A6A40 : 0x7A7680;
            g_fill_a(X + x * S, Y + y * S, S, S, c, 200);
        }
    float ax = m_cos(pang), ay = m_sin(pang);
    float cx = (float)X + ppx * S, cy = (float)Y + ppy * S;
    g_line(cx, cy, cx + ax * 5, cy + ay * 5, 1.4f, 0xFFE0A0, 255);
    g_dot(cx, cy, 1.6f, 0xFFFFFF, 255);
}

static void hud(uint32_t now)
{
#ifdef SB_FREEDOOM
    for (int y = 0; y < SH - VIEW_H; y++)
        for (int x = 0; x < SW; x++) fb[VIEW_H + y][x] = fd_pal[fd_bar[y * SW + x]];
    fd_num((uint32_t)ammo, 43, VIEW_H + 6, 0);
    fd_num((uint32_t)hp, 90, VIEW_H + 6, 1);
    fd_num((uint32_t)lvl + 1, 137, VIEW_H + 6, 0);
    fd_num((uint32_t)score, 306, VIEW_H + 6, 0);
    g_text(&f_sans8, "LEVEL", 124, VIEW_H + 37, 0xB0B0B0, 255, AL_CENTER);
    g_text(&f_sans8, "SCORE", 248, VIEW_H + 37, 0xB0B0B0, 255, AL_CENTER);
    int row = hp > 80 ? 0 : hp > 60 ? 1 : hp > 40 ? 2 : hp > 20 ? 3 : 4;
    int look = now - hurt_t < 600 ? 3 : now - pick_t < 900 || now - kill_t < 700 ? 4 : (int)(now / 900 * 7 % 3);
    int id = hp <= 0 || mode == 3 ? fd_face[25] : fd_face[row * 5 + look];
    fd_draw(id, 161 - fd_spr[id].w / 2, SH - 3 - fd_spr[id].h, SH);
    return;
#endif
    char t[16];
    g_vgrad(0, VIEW_H, SW, SH - VIEW_H, 0x3A2A20, 0x1A120D);
    g_fill(0, VIEW_H, SW, 1, 0x6B5040);
    g_fill(0, VIEW_H + 1, SW, 1, 0x120C08);
    /* health */
    g_rrect(4, VIEW_H + 4, 86, 33, 4, 0, 110);
    g_text(&f_sans8, "HEALTH", 10, VIEW_H + 14, 0xC9A57C, 255, AL_LEFT);
    uint32_t hc = hp > 50 ? 0x9BE07A : hp > 25 ? 0xFFD75A : 0xFF5A4A;
    if (now - hurt_t < 300) hc = 0xFFFFFF;
    fmt_u(t, (uint32_t)hp);
    int w = g_text(&f_sans22, t, 72, VIEW_H + 34, hc, 255, AL_RIGHT);
    (void)w;
    g_text(&f_sans12, "%", 84, VIEW_H + 34, hc, 255, AL_RIGHT);
    /* ammo */
    g_rrect(94, VIEW_H + 4, 76, 33, 4, 0, 110);
    g_text(&f_sans8, "BEANS", 100, VIEW_H + 14, 0xC9A57C, 255, AL_LEFT);
    g_blit(art_items + 1024, 32, 32, 1, 98, VIEW_H + 16, 18, 18, ART_KEY, 255);
    g_text(&f_sans22, fmt_u(t, (uint32_t)ammo), 164, VIEW_H + 34, ammo ? 0xFFFFFF : 0xFF5A4A, 255, AL_RIGHT);
    /* the cup: your health, as coffee */
    g_rrect(174, VIEW_H + 4, 44, 33, 4, 0, 110);
    sb_cup(194, VIEW_H + 31, 22, (float)hp / 100.0f, now, hp > 60 ? 0.7f : 0);
    /* level and score */
    g_rrect(222, VIEW_H + 4, 94, 33, 4, 0, 110);
    {
        char s[20] = "LEVEL ";
        fmt_u(s + 6, (uint32_t)lvl + 1);
        int l = 0; while (s[l]) l++;
        s[l] = '/'; fmt_u(s + l + 1, level_count);
        g_text(&f_sans8, s, 228, VIEW_H + 14, 0xC9A57C, 255, AL_LEFT);
    }
    g_text(&f_mono16, fmt_u(t, (uint32_t)score), 310, VIEW_H + 33, 0xFFFFFF, 255, AL_RIGHT);
}

static void weapon(uint32_t now)
{
    int moving = now - move_t < 160;
    float bx = moving ? m_sin(bob) * 7 : 0, by = moving ? m_abs(m_cos(bob)) * 6 : 0;
    uint32_t since = now - fire_t;
#ifdef SB_FREEDOOM
    static const uint8_t pump[6] = {0, 0, 1, 2, 1, 0};       /* 60 ms each: flash, then rack it */
    int fr = since < 360 ? pump[since / 60] : 0;
    int ox = (int)bx, oy = (int)by + 32;
    if (since < 120) {
        const fd_spr_t *f = fd_spr + fd_gun[since < 60 ? 5 : 4];
        fd_draw(fd_gun[since < 60 ? 5 : 4], ox - f->left, oy - f->top, VIEW_H);
    }
    const fd_spr_t *g = fd_spr + fd_gun[fr];
    fd_draw(fd_gun[fr], ox - g->left, oy - g->top, VIEW_H);
    return;
#endif
    int frame = since < 90 ? 1 : 0;
    float kick = since < 220 ? 10 * (1 - (float)since / 220.0f) : 0;
    g_clip_set(0, 0, SW, VIEW_H);
    g_blit(art_weapon + frame * 96 * 72, 96, 72, 0, (int)(SW / 2 - 72 + bx), (int)(VIEW_H - 104 + by + kick), 144, 108, ART_KEY, 255);
    g_clip_reset();
}

static void crosshair(void)
{
    uint32_t c = 0xF3E2C7;
    g_fill_a(SW / 2 - 6, HOR, 4, 1, c, 170);
    g_fill_a(SW / 2 + 3, HOR, 4, 1, c, 170);
    g_fill_a(SW / 2, HOR - 6, 1, 4, c, 170);
    g_fill_a(SW / 2, HOR + 3, 1, 4, c, 170);
}

static void shadow_text(const font_t *f, const char *s, int x, int y, uint32_t c, int a)
{
    g_text(f, s, x + 2, y + 2, 0, a * 3 / 4, AL_CENTER);
    g_text(f, s, x, y, c, a, AL_CENTER);
}

#ifdef SB_FREEDOOM
#define SUBTITLE "with art from Freedoom - freedoom.github.io"
#define WON_LABEL "YOU BEAT THE BREW"
#else
#define SUBTITLE "a shooter on an espresso machine's own processor"
#define WON_LABEL "THE ROAST IS DONE"
#endif

static void logo(int y, int a)
{
    shadow_text(&f_sans34, "DARK ROAST", SW / 2, y, 0xFF6A2A, a);
    g_clip_set(0, y - 12, SW, 14);                     /* a hotter band through the letters */
    g_text(&f_sans34, "DARK ROAST", SW / 2, y, 0xFFC060, a, AL_CENTER);
    g_clip_reset();
}

#ifdef SB_FREEDOOM
#define KILLS_LABEL "Coffee spilled"
#define DEAD_LABEL "DECAFFEINATED"
#define HURT_RGB 0xE09030                     /* coffee colours, not blood red */
#define HURT_A 80
#define DEAD_RGB 0x2A1A10
#define DEAD_TEXT 0xFFC060
#else
#define KILLS_LABEL "Beans roasted"
#define DEAD_LABEL "ROASTED"
#endif
#ifndef HURT_RGB
#define HURT_RGB 0xC01010
#define HURT_A 120
#define DEAD_RGB 0x500000
#define DEAD_TEXT 0xFF4A3A
#endif

static void play(uint32_t now, float dt)
{
    float want = mode == 3 ? 0.14f : 0.5f;              /* dying: the view sinks to the floor */
    cam_h += (want - cam_h) * m_clamp(dt * 4, 0, 1);
    for (int i = 0; i < NE; i++) {
        if (!en[i].known) continue;
        float k = m_clamp(dt * 14, 0, 1);
        en[i].x += (en[i].tx - en[i].x) * k;
        en[i].y += (en[i].ty - en[i].y) * k;
    }
    draw_view(ppx, ppy, pang, cam_h, now, 1);
    if (now - fire_t < 60) g_fill_a(0, 0, SW, VIEW_H, 0xFFF0C0, 40);
    if (mode == 1 || mode == 5) {
        weapon(now);
        crosshair();
    }
    if (now - hurt_t < 450) g_fill_a(0, 0, SW, VIEW_H, HURT_RGB, (int)(HURT_A * (1 - (float)(now - hurt_t) / 450.0f)));
    if (now - pick_t < 350) g_fill_a(0, 0, SW, VIEW_H, 0xFFD060, (int)(70 * (1 - (float)(now - pick_t) / 350.0f)));
    if (mode == 1) minimap();
    if (msg[0] && now - msg_t < 2200) {
        int a = now - msg_t < 1700 ? 255 : (int)(255 * (1 - (float)(now - msg_t - 1700) / 500.0f));
        g_text(&f_sans10, msg, 9, 19, 0, a, AL_LEFT);
        g_text(&f_sans10, msg, 8, 18, 0xFFE6B0, a, AL_LEFT);
    }
    if (level >= 0 && now - level_t < 2600 && mode == 1) {
        float k = (float)(now - level_t);
        int a = k < 2000 ? 255 : (int)(255 * (1 - (k - 2000) / 600.0f));
        char s[12] = "LEVEL ";
        fmt_u(s + 6, (uint32_t)level + 1);
        g_fill_a(0, 58, SW, 52, 0, a / 2);
        g_text(&f_sans12, s, SW / 2, 78, C_CREMA, a, AL_CENTER);
        shadow_text(&f_sans22, LEVEL_NAME(level), SW / 2, 102, C_CREAM, a);
    }
    hud(now);
    uint32_t since = now - mode_t;
    if (mode == 3) {
        int a = (int)m_clamp((float)since / 800.0f * 150, 0, 150);
        g_fill_a(0, 0, SW, VIEW_H, DEAD_RGB, a);
        if (since > 500) shadow_text(&f_sans34, DEAD_LABEL, SW / 2, 96, DEAD_TEXT, 255);
        if (since > 1500 && (now / 450) % 2) shadow_text(&f_sans12, "PRESS A TO TRY AGAIN", SW / 2, 124, C_CREAM, 255);
    }
    if (mode == 5) {
        int ke = 0, ne = 0, ki = 0, ni = 0;
        for (int i = 0; i < NE; i++) if (en[i].known) { ne++; if (en[i].st == 4) ke++; }
        for (int i = 0; i < NI; i++) if (it[i].known) { ni++; if (it[i].taken) ki++; }
        float p = m_clamp((float)since / 900.0f, 0, 1);
        char s[24], t[12];
        g_fill_a(0, 0, SW, VIEW_H, 0x0A0604, 170);
        g_rrect(50, 30, 220, 140, 8, 0x1E140E, 230);
        g_rrect_line(50, 30, 220, 140, 8, 0x6B5040);
        shadow_text(&f_sans22, "LEVEL COMPLETE", SW / 2, 60, C_CREAM, 255);
        g_text(&f_sans10, LEVEL_NAME(level >= 0 ? level : 0), SW / 2, 76, C_CREMA, 255, AL_CENTER);
        g_text(&f_sans12, KILLS_LABEL, 66, 104, 0xD8CABB, 255, AL_LEFT);
        fmt_u(s, (uint32_t)((float)ke * p + 0.5f));
        { int l = 0; while (s[l]) l++; s[l++] = ' '; s[l++] = '/'; s[l++] = ' '; fmt_u(s + l, (uint32_t)ne); }
        g_text(&f_mono12, s, 254, 104, 0xFFFFFF, 255, AL_RIGHT);
        g_text(&f_sans12, "Supplies found", 66, 124, 0xD8CABB, 255, AL_LEFT);
        fmt_u(s, (uint32_t)((float)ki * p + 0.5f));
        { int l = 0; while (s[l]) l++; s[l++] = ' '; s[l++] = '/'; s[l++] = ' '; fmt_u(s + l, (uint32_t)ni); }
        g_text(&f_mono12, s, 254, 124, 0xFFFFFF, 255, AL_RIGHT);
        g_text(&f_sans12, "Score", 66, 144, 0xD8CABB, 255, AL_LEFT);
        g_text(&f_mono12, fmt_u(t, (uint32_t)score), 254, 144, 0xFFD75A, 255, AL_RIGHT);
        if (since > 1500 && (now / 450) % 2) g_text(&f_sans10, "PRESS A FOR THE NEXT LEVEL", SW / 2, 162, C_CREAM, 255, AL_CENTER);
    }
}

static void title(uint32_t now)
{
#ifdef SB_FREEDOOM
    if ((now - title_t) % 12000 < 7000) {              /* the title picture, then the controls */
        for (int y = 0; y < 200; y++)
            for (int x = 0; x < SW; x++) fb[y][x] = fd_pal[fd_title[y * SW + x]];
        g_fill(0, 200, SW, 40, 0);
        if ((now / 500) % 2) shadow_text(&f_sans12, "PRESS ANY BUTTON", SW / 2, 225, 0xFFFFFF, 255);
        return;
    }
#endif
    float a = (float)(now - title_t) / 5000.0f;
    int sx = level_starts[0], sy = level_starts[1];
    draw_view((float)sx + 0.5f + m_cos(a * 0.7f) * 0.2f, (float)sy + 0.5f, a, 0.5f, now, 0);
    g_fill(0, VIEW_H, SW, SH - VIEW_H, 0x0E0907);
    for (int y = 0; y < SH; y++)
        g_fill_a(0, y, SW, 1, 0x0A0604, y < 120 ? 200 - y : 80 + (y - 120));
    logo(72, 255);
    g_text(&f_sans10, SUBTITLE, SW / 2, 92, 0xBFA68C, 255, AL_CENTER);
    if ((now / 500) % 2) shadow_text(&f_sans12, "PRESS ANY BUTTON", SW / 2, 128, 0xFFFFFF, 255);
    static const char *const lab[6] = {"-", "walk", "turn", "turn", "back", "fire"};
    sb_keys(20, 158, 280, lab);
    g_text(&f_sans10, "Left of the screen", 85, 214, 0x8F7D6E, 255, AL_CENTER);
    g_text(&f_sans10, "Right of the screen", 235, 214, 0x8F7D6E, 255, AL_CENTER);
    if (best) {
        char t[12];
        g_text(&f_sans8, "BEST", SW - 52, 14, 0x8F7D6E, 255, AL_RIGHT);
        g_text(&f_mono12, fmt_u(t, best), SW - 8, 14, 0x8F7D6E, 255, AL_RIGHT);
    }
}

static void victory(uint32_t now)
{
    char t[12];
    uint32_t since = now - mode_t;
    sb_bg();
    for (int i = 0; i < 40; i++) {                       /* drifting embers */
        float x = (float)((i * 97 + (int)(now / 40) * (1 + i % 3)) % SW);
        float y = (float)SH - (float)(((int)(now / 25) * (1 + i % 4) + i * 53) % SH);
        g_dot(x, y, 1.2f, i % 2 ? 0xFF8A3A : 0xFFC060, 120);
    }
    sb_cup(160, 168, 64, 1, now, 1);
    logo(46, 255);
    shadow_text(&f_sans16, WON_LABEL, SW / 2, 70, C_CREAM, 255);
    g_text(&f_sans10, "every level cleared", SW / 2, 86, 0xBFA68C, 255, AL_CENTER);
    shadow_text(&f_mono16, fmt_u(t, (uint32_t)score), SW / 2, 200, 0xFFFFFF, 255);
    if (new_best && (now / 300) % 2) g_text(&f_sans10, "NEW BEST!", SW / 2, 214, 0xFFD75A, 255, AL_CENTER);
    if (since > 1500 && (now / 450) % 2) g_text(&f_sans10, "PRESS A FOR THE TITLE", SW / 2, 232, C_CREAM, 255, AL_CENTER);
}

static void quit_scene(uint32_t now)
{
    sb_bg();
    sb_cup(160, 140, 64, 0.9f, now, 1);
    g_text(&f_sans16, "Starting over", SW / 2, 186, C_CREAM, 255, AL_CENTER);
    g_text(&f_sans10, "release the buttons", SW / 2, 204, 0xBFA68C, 255, AL_CENTER);
}

void roast_frame(uint32_t now, float dt)
{
    if (mode == 4) quit_scene(now);
    else if (mode == 6) victory(now);
    else if (mode <= 0 || !have_view) title(now);
    else play(now, dt);
}
