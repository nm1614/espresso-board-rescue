/* SPDX-License-Identifier: GPL-3.0-or-later */
/* native/main.c - run the display core on a PC: replay a serial stream
 * recorded from board 2 (../board/record_stream.py) and save frames.
 *
 *   build/roast <stream.txt> <out_prefix> <ms> [<ms> ...]
 *
 * stream.txt has one byte per line: "<ms> <hex byte>". Frames are rendered
 * every 33 ms of stream time as on the board; at each requested time the
 * frame is written to <out_prefix>_<ms>.png. Prints the render time. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include "../core/sb.h"
#include "../core/gfx.h"

static uint32_t slots[4];
uint32_t sb_plat_load(int slot) { return slots[slot & 3]; }
void sb_plat_save(int slot, uint32_t v) { slots[slot & 3] = v; }

static uint32_t crc_tab[256];
static void crc_init(void)
{
    for (uint32_t n = 0; n < 256; n++) {
        uint32_t c = n;
        for (int k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
        crc_tab[n] = c;
    }
}
static uint32_t crc(const uint8_t *p, size_t n, uint32_t c)
{
    c = ~c;
    while (n--) c = crc_tab[(c ^ *p++) & 255] ^ (c >> 8);
    return ~c;
}
static void be32(uint8_t *p, uint32_t v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }
static void chunk(FILE *f, const char *type, const uint8_t *d, uint32_t n)
{
    uint8_t h[8];
    be32(h, n);
    memcpy(h + 4, type, 4);
    fwrite(h, 1, 8, f);
    if (n) fwrite(d, 1, n, f);
    uint32_t c = crc((const uint8_t *)type, 4, 0);
    c = crc(d, n, c);
    be32(h, c);
    fwrite(h, 1, 4, f);
}

/* PNG with stored (uncompressed) deflate blocks: simple and dependency-free */
static void write_png(const char *path)
{
    size_t raw_n = (size_t)SH * (1 + SW * 3);
    uint8_t *raw = malloc(raw_n), *z = malloc(raw_n + raw_n / 65535 * 5 + 64);
    size_t k = 0;
    for (int y = 0; y < SH; y++) {
        raw[k++] = 0;
        for (int x = 0; x < SW; x++) {
            uint16_t c = fb[y][x];
            uint8_t r = (c >> 11) & 31, g = (c >> 5) & 63, b = c & 31;
            raw[k++] = (uint8_t)(r << 3 | r >> 2);
            raw[k++] = (uint8_t)(g << 2 | g >> 4);
            raw[k++] = (uint8_t)(b << 3 | b >> 2);
        }
    }
    size_t zn = 0, pos = 0;
    z[zn++] = 0x78; z[zn++] = 0x01;
    while (pos < raw_n) {
        size_t len = raw_n - pos > 65535 ? 65535 : raw_n - pos;
        z[zn++] = pos + len >= raw_n;
        z[zn++] = len & 255; z[zn++] = len >> 8; z[zn++] = ~len & 255; z[zn++] = (~len >> 8) & 255;
        memcpy(z + zn, raw + pos, len);
        zn += len; pos += len;
    }
    uint32_t a = 1, b = 0;
    for (size_t i = 0; i < raw_n; i++) { a = (a + raw[i]) % 65521; b = (b + a) % 65521; }
    be32(z + zn, b << 16 | a); zn += 4;
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); exit(1); }
    static const uint8_t sig[8] = {137, 80, 78, 71, 13, 10, 26, 10};
    fwrite(sig, 1, 8, f);
    uint8_t ih[13];
    be32(ih, SW); be32(ih + 4, SH);
    ih[8] = 8; ih[9] = 2; ih[10] = 0; ih[11] = 0; ih[12] = 0;
    chunk(f, "IHDR", ih, 13);
    chunk(f, "IDAT", z, (uint32_t)zn);
    chunk(f, "IEND", 0, 0);
    fclose(f);
    free(raw); free(z);
}

static double now_s(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + t.tv_nsec * 1e-9;
}

int main(int argc, char **argv)
{
    if (argc < 4) {
        fprintf(stderr, "usage: %s stream.txt out_prefix ms [ms ...]\n", argv[0]);
        return 2;
    }
    crc_init();
    static uint16_t frame[SW * SH];
    for (int y = 0; y < SH; y++) fb[y] = frame + y * SW;
    FILE *in = fopen(argv[1], "r");
    if (!in) { perror(argv[1]); return 1; }
    int nt = argc - 3;
    uint32_t *times = calloc((size_t)nt, sizeof *times);
    for (int i = 0; i < nt; i++) times[i] = (uint32_t)strtoul(argv[3 + i], 0, 10);
    uint32_t t_end = 0;
    for (int i = 0; i < nt; i++) if (times[i] > t_end) t_end = times[i];

    sb_init(0);
    uint32_t next_ms = 0, ms = 0;
    unsigned byte;
    int have = fscanf(in, "%u %x", &next_ms, &byte) == 2;
    double worst = 0, total = 0;
    int frames = 0, saved = 0;
    uint32_t baud_changes = 0, last_baud = 9600;
    for (ms = 0; ms <= t_end; ms++) {
        while (have && next_ms <= ms) {
            sb_rx((uint8_t)byte, ms);
            have = fscanf(in, "%u %x", &next_ms, &byte) == 2;
        }
        uint32_t b = sb_baud(ms);
        if (b != last_baud) { baud_changes++; last_baud = b; }
        double t0 = now_s();
        if (sb_frame(ms)) {
            double d = now_s() - t0;
            total += d;
            if (d > worst) worst = d;
            frames++;
        }
        for (int i = 0; i < nt; i++)
            if (times[i] == ms) {
                char path[512];
                snprintf(path, sizeof path, "%s_%u.png", argv[2], ms);
                write_png(path);
                printf("%s  scene=%s baud=%u\n", path, sb_scene(), b);
                saved++;
            }
    }
    printf("frames %d, render avg %.2f ms, worst %.2f ms (PC), baud changes %u\n",
           frames, frames ? total / frames * 1000 : 0, worst * 1000, baud_changes);
    return saved == nt ? 0 : 1;
}
