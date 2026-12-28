/* SPDX-License-Identifier: GPL-3.0-or-later */
/* gfx.c - see gfx.h */
#include "gfx.h"
#include "mathx.h"

uint16_t *fb[SH];
clip_t g_clip = {0, 0, SW, SH};

uint32_t mixc(uint32_t c, uint32_t to, int k)
{
    int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
    int R = (to >> 16) & 255, G = (to >> 8) & 255, B = to & 255;
    r += ((R - r) * k) >> 8;
    g += ((G - g) * k) >> 8;
    b += ((B - b) * k) >> 8;
    return (uint32_t)(r << 16 | g << 8 | b);
}

void g_clip_set(int x, int y, int w, int h)
{
    g_clip.x0 = x < 0 ? 0 : x;
    g_clip.y0 = y < 0 ? 0 : y;
    g_clip.x1 = x + w > SW ? SW : x + w;
    g_clip.y1 = y + h > SH ? SH : y + h;
}

void g_clip_reset(void)
{
    g_clip.x0 = 0; g_clip.y0 = 0; g_clip.x1 = SW; g_clip.y1 = SH;
}

static inline int a32(int a) { return a >= 255 ? 32 : a <= 0 ? 0 : (a + 4) >> 3; }

/* one horizontal run, already in y range */
static void span(int y, int x0, int x1, uint16_t c, int a)
{
    if (y < g_clip.y0 || y >= g_clip.y1) return;
    if (x0 < g_clip.x0) x0 = g_clip.x0;
    if (x1 > g_clip.x1) x1 = g_clip.x1;
    uint16_t *p = fb[y];
    if (a >= 32)
        for (int x = x0; x < x1; x++) p[x] = c;
    else if (a > 0)
        for (int x = x0; x < x1; x++) p[x] = blend565(p[x], c, (uint32_t)a);
}

void g_fill(int x, int y, int w, int h, uint32_t c)
{
    uint16_t v = c565(c);
    for (int j = y; j < y + h; j++) span(j, x, x + w, v, 32);
}

void g_fill_a(int x, int y, int w, int h, uint32_t c, int a)
{
    uint16_t v = c565(c);
    int k = a32(a);
    for (int j = y; j < y + h; j++) span(j, x, x + w, v, k);
}

void g_vgrad(int x, int y, int w, int h, uint32_t top, uint32_t bot)
{
    for (int j = 0; j < h; j++)
        span(y + j, x, x + w, c565(mixc(top, bot, h > 1 ? j * 256 / (h - 1) : 0)), 32);
}

static int rr_inset(int j, int h, int r)       /* columns cut at row j of a rounded box */
{
    int d = j < r ? r - j : (j >= h - r ? j - (h - r) + 1 : 0);
    if (!d) return 0;
    float dy = (float)d - 0.5f, dx = (float)r - m_sqrt((float)(r * r) - dy * dy);
    return (int)(dx + 0.5f);
}

void g_rrect(int x, int y, int w, int h, int r, uint32_t c, int a)
{
    uint16_t v = c565(c);
    int k = a32(a);
    for (int j = 0; j < h; j++) {
        int in = rr_inset(j, h, r);
        span(y + j, x + in, x + w - in, v, k);
    }
}

void g_rrect_line(int x, int y, int w, int h, int r, uint32_t c)
{
    uint16_t v = c565(c);
    int prev = rr_inset(0, h, r);
    for (int j = 0; j < h; j++) {
        int in = rr_inset(j, h, r);
        if (j == 0 || j == h - 1) {
            span(y + j, x + in, x + w - in, v, 32);
        } else {
            int nxt = rr_inset(j + 1 < h ? j + 1 : j, h, r);
            int lo = in, hi = in + 1;
            if (prev > in) hi = prev;                       /* join the curve */
            if (nxt > in && nxt > hi) hi = nxt;
            span(y + j, x + lo, x + (hi > lo ? hi : lo + 1), v, 32);
            span(y + j, x + w - (hi > lo ? hi : lo + 1), x + w - lo, v, 32);
        }
        prev = in;
    }
}

void g_ellipse(float cx, float cy, float rx, float ry, uint32_t c, int a)
{
    uint16_t v = c565(c);
    int k = a32(a);
    int y0 = m_floor(cy - ry), y1 = m_floor(cy + ry) + 1;
    for (int y = y0; y <= y1; y++) {
        float dy = ((float)y + 0.5f - cy) / ry;
        if (dy <= -1 || dy >= 1) continue;
        float dx = rx * m_sqrt(1 - dy * dy);
        span(y, (int)(cx - dx + 0.5f + 1000) - 1000, (int)(cx + dx + 0.5f + 1000) - 1000, v, k);
    }
}

void g_poly(const float *xy, int n, uint32_t c, int a)
{
    uint16_t v = c565(c);
    int k = a32(a);
    float miny = xy[1], maxy = xy[1];
    for (int i = 1; i < n; i++) {
        if (xy[2 * i + 1] < miny) miny = xy[2 * i + 1];
        if (xy[2 * i + 1] > maxy) maxy = xy[2 * i + 1];
    }
    for (int y = m_floor(miny); y <= m_floor(maxy); y++) {
        float sy = (float)y + 0.5f, lo = 1e9f, hi = -1e9f;
        for (int i = 0; i < n; i++) {
            float x0 = xy[2 * i], y0 = xy[2 * i + 1];
            float x1 = xy[2 * ((i + 1) % n)], y1 = xy[2 * ((i + 1) % n) + 1];
            if ((y0 <= sy && y1 > sy) || (y1 <= sy && y0 > sy)) {
                float x = x0 + (sy - y0) * (x1 - x0) / (y1 - y0);
                if (x < lo) lo = x;
                if (x > hi) hi = x;
            }
        }
        if (hi >= lo)
            span(y, m_floor(lo + 0.5f), m_floor(hi + 0.5f), v, k);
    }
}

void g_tri(float x0, float y0, float x1, float y1, float x2, float y2, uint32_t c, int a)
{
    float p[6] = {x0, y0, x1, y1, x2, y2};
    g_poly(p, 3, c, a);
}

void g_dot(float x, float y, float r, uint32_t c, int a)
{
    g_ellipse(x, y, r, r, c, a);
}

void g_line(float x0, float y0, float x1, float y1, float w, uint32_t c, int a)
{
    float dx = x1 - x0, dy = y1 - y0, l = m_sqrt(dx * dx + dy * dy);
    if (l < 0.01f) { g_dot(x0, y0, w / 2, c, a); return; }
    float nx = -dy / l * w / 2, ny = dx / l * w / 2;
    float p[8] = {x0 + nx, y0 + ny, x1 + nx, y1 + ny, x1 - nx, y1 - ny, x0 - nx, y0 - ny};
    g_poly(p, 4, c, a);
}

void g_arc(float cx, float cy, float r, float a0, float a1, float w, uint32_t c, int a)
{
    int n = (int)(m_abs(a1 - a0) * r / 2) + 2;
    float px = cx + r * m_cos(a0), py = cy + r * m_sin(a0);
    for (int i = 1; i <= n; i++) {
        float t = a0 + (a1 - a0) * (float)i / (float)n;
        float x = cx + r * m_cos(t), y = cy + r * m_sin(t);
        g_line(px, py, x, y, w, c, a);
        px = x; py = y;
    }
}

/* ------------------------------------------------------------------ text */
int g_text_w(const font_t *f, const char *s)
{
    int w = 0;
    for (; *s; s++) {
        unsigned ch = (unsigned char)*s;
        if (ch < 32 || ch > 126) ch = '?';
        w += f->g[ch - 32].adv;
    }
    return w;
}

int g_text(const font_t *f, const char *s, int x, int y, uint32_t c, int a, int align)
{
    int w = g_text_w(f, s);
    if (align == AL_CENTER) x -= w / 2;
    else if (align == AL_RIGHT) x -= w;
    uint16_t v = c565(c);
    int ka = a32(a);
    if (!ka) return w;
    int top = y - f->ascent;
    for (; *s; s++) {
        unsigned ch = (unsigned char)*s;
        if (ch < 32 || ch > 126) ch = '?';
        const glyph_t *g = &f->g[ch - 32];
        const uint8_t *bits = f->bits + g->off;
        int gx = x + g->xo, gy = top + g->yo;
        for (int j = 0; j < g->h; j++) {
            int yy = gy + j;
            if (yy < g_clip.y0 || yy >= g_clip.y1) continue;
            uint16_t *row = fb[yy];
            for (int i = 0; i < g->w; i++) {
                int n = j * g->w + i;
                int al = (n & 1) ? bits[n >> 1] & 15 : bits[n >> 1] >> 4;
                int xx = gx + i;
                if (!al || xx < g_clip.x0 || xx >= g_clip.x1) continue;
                int k = (al * ka + 7) / 15;
                row[xx] = k >= 32 ? v : blend565(row[xx], v, (uint32_t)k);
            }
        }
        x += g->adv;
    }
    return w;
}

/* ------------------------------------------------------------------ blit */
void g_blit(const uint16_t *src, int w, int h, int colmajor, int x, int y, int dw, int dh, int key, int a)
{
    int ka = a32(a);
    if (dw <= 0 || dh <= 0 || !ka) return;
    int sx = (w << 16) / dw, sy = (h << 16) / dh;
    int i0 = x < g_clip.x0 ? g_clip.x0 - x : 0, i1 = x + dw > g_clip.x1 ? g_clip.x1 - x : dw;
    int j0 = y < g_clip.y0 ? g_clip.y0 - y : 0, j1 = y + dh > g_clip.y1 ? g_clip.y1 - y : dh;
    for (int j = j0; j < j1; j++) {
        int ty = (j * sy) >> 16;
        uint16_t *row = fb[y + j];
        for (int i = i0; i < i1; i++) {
            int tx = (i * sx) >> 16;
            uint16_t p = colmajor ? src[tx * h + ty] : src[ty * w + tx];
            if ((int)p == key) continue;
            row[x + i] = ka >= 32 ? p : blend565(row[x + i], p, (uint32_t)ka);
        }
    }
}

char *fmt_u(char *buf, uint32_t v)
{
    char t[12];
    int n = 0;
    do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    for (int i = 0; i < n; i++) buf[i] = t[n - 1 - i];
    buf[n] = 0;
    return buf;
}
