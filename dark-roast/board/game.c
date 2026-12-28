/*
 * DARK ROAST - a small first-person shooter for an espresso machine controller
 * board with a Motorola MC68HC08AZ0 (board 2 in ../../README.md).
 * Copyright (C) 2026 the espresso-board-rescue authors
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * This is a complete, stand-alone program: with it in the EPROM socket the
 * board is a game console and nothing else. It holds no code from the machine's
 * maker, and the machine makes no coffee until its own EPROM is back in.
 *
 * The board runs the whole game: map, movement, collisions, doors, enemies
 * (line of sight, chase, shoot), shots, pickups, health, ammo, score, levels.
 * It draws nothing: it streams the state over its serial port to an ESP32
 * display, which renders the 3D view (../screen).
 *
 * SAFETY. While this runs the machine is a dead appliance:
 *   - the output latches OUT0/OUT1 (valves, pump, relays) are held at $00 and
 *     written again every 0.5 s;
 *   - PTH1 (heater enable) is held low.
 *
 * Serial: starts at 9600 baud, announces itself (H2) and a speed change (B7),
 * then runs at 76,800 baud (SCBR = 0: bus / 64).
 * Messages (ESC _ ... ESC \):
 *   H2             DARK ROAST started (protocol 2)
 *   B7             switching to 76,800 baud now
 *   M<d>           mode: 0 title, 1 play, 3 dead, 4 quit, 5 level done, 6 won
 *   L<n>           level n (0-6) starts: forget the old world
 *   W<r><16 hex>   map row r (hex digit), one tile per hex digit:
 *                  0 floor, 1 stone, 2 sacks, 3 pipes, 4 door, 5 exit, 6 open door
 *   V<x4><y4><a2>  player: x, y in 1/256 tile (hex), angle 0-255 (0 = east,
 *                  64 = south)
 *   E<i><x2><y2><s> enemy i: position in 1/16 tile (hex), state 0 idle
 *                  1 walk 2 shoot 3 hurt 4 dead
 *   T<j><t2><k><g> item j at tile t2 (hex), kind k (1 health 2 ammo 3 beans),
 *                  g = 1 when taken
 *   U<hp>,<ammo>,<score>,<level>
 *   X<chars>       events: f shot, n click (no ammo), h hurt, k kill,
 *                  p pickup, o door, d died, w level done, v victory
 * The whole world is re-sent every 2 s, so a screen that missed something
 * (or was switched on late) catches up.
 */
#include <stdint.h>

/* ------------------------------------------------------------ registers */
#define R8(a) (*(volatile uint8_t *)(a))
#define PTA   R8(0x00)
#define PTB   R8(0x01)
#define PTC   R8(0x02)
#define PTD   R8(0x03)
#define DDRA  R8(0x04)
#define DDRB  R8(0x05)
#define DDRC  R8(0x06)
#define DDRD  R8(0x07)
#define PTE   R8(0x08)
#define PTF   R8(0x09)
#define PTG   R8(0x0A)
#define PTH   R8(0x0B)
#define DDRE  R8(0x0C)
#define DDRF  R8(0x0D)
#define DDRG  R8(0x0E)
#define DDRH  R8(0x0F)
#define SCC1  R8(0x13)
#define SCC2  R8(0x14)
#define SCC3  R8(0x15)
#define SCS1  R8(0x16)
#define SCDR  R8(0x18)
#define SCBR  R8(0x19)
#define PCTL  R8(0x1C)
#define PPG   R8(0x1E)
#define TASC  R8(0x20)
#define TAMODH R8(0x24)
#define TAMODL R8(0x25)
#define TASC1 R8(0x29)
#define TACH1H R8(0x2A)
#define TACH1L R8(0x2B)
#define TBSC  R8(0x40)
#define TBCNTH R8(0x41)
#define TBCNTL R8(0x42)
#define TBMOD (*(volatile uint16_t *)0x43)
#define TBSC1 R8(0x48)
#define TBCH1 (*(volatile uint16_t *)0x49)
#define PSC   R8(0x4B)
#define PCNTH R8(0x4C)
#define PCNTL R8(0x4D)
#define PMODH R8(0x4E)
#define PMODL R8(0x4F)
#define COPCTL R8(0xFFFF)

#define NOP() __asm nop __endasm
#define SEI() __asm sei __endasm
#define CLI() __asm cli __endasm

#include "levels.h"

/* PTD: bits 0-2 clock chip AS/RD/WR (idle high), 3-5 device select, 6 strobe
 * (active low) */
#define SEL_OUT0   0
#define SEL_OUT1   1
#define SEL_PANEL  3                /* PTB0-2 pick one of six LED latches; */
                                    /* with PTB0-3 = 1111 it reads the keypad */

/* The buttons used, as keypad/button on this machine:
 *     2/5  2/4  2/3  2/2  2/1  [screen]  6/1  6/2  6/3
 *     (sidestep)  -  fwd  left           right back fire */
#define F_TL   0x01
#define F_FW   0x02
#define F_TR   0x04
#define F_BK   0x08
#define F_FIRE 0x10
#define F_SR   0x40                 /* sidestep */
#define F_SL   0x80

/* PIT at /64 with the bus at 4.9152 MHz: 76800 Hz */
#define TICK_COUNTS 768             /* 10 ms */

/* ------------------------------------------------------ low-level board */
static void cop_feed(void)
{
    COPCTL = 0;
}

static void strobe(void)
{
    PTD &= (uint8_t)~0x40;
    NOP();
    NOP();
    PTD |= 0x40;
}

/* Write a latch on the parallel bus. */
static void latch_write(uint8_t code, uint8_t sub, uint8_t v)
{
    SEI();                          /* the keypad interrupt uses the same bus */
    PTD = 0xC7 | (uint8_t)(code << 3);
    PTB = (PTB & 0xF0) | sub;
    PTA = v;
    strobe();
    PTB |= 0x0F;
    PTD = 0xFF;
    CLI();
}

static void bus_idle(void)
{
    PTB |= 0x0F;
    PTD = 0xFF;
    PTA = 0xFF;
}

static uint8_t __data panel_shadow[6];  /* one bit per keypad LED */

static void outputs_off(void)
{
    uint8_t i;
    latch_write(SEL_OUT0, 0, 0x00);
    latch_write(SEL_OUT1, 0, 0x00);
    for (i = 0; i < 6; i++)
        latch_write(SEL_PANEL, i, panel_shadow[i]);
    bus_idle();
    PTH &= (uint8_t)~0x02;          /* heater enable off */
    DDRH = 0x02;
}

/* ------------------------------------------------------------- keypads
 * The keypad scanner has no address lines: a 1 kHz square wave on PTF5/TBCH1
 * steps it from row to row, and a bus read returns the row's number (1-6) in
 * bits 7-5 and its keys in bits 4-0 (1 = down). TIMB makes the square wave and
 * interrupts once per period, and each interrupt reads one row.
 *
 * Measured on the board: the row number moves on a little after the step, but
 * the keys do not yet. A read 19 us after the step gives matching number and
 * keys; one after 60 us gives the next row's number with this row's keys. So a
 * read that comes too late (the main loop had interrupts off) is thrown away;
 * the row comes round again 6 ms later. */
#define SCAN_LATE 108               /* bus cycles, 22 us */

static volatile uint8_t __data keyrow[8];

void keypad_isr(void) __interrupt
{
    uint8_t v, h, l;
    DDRA = 0x00;                    /* data bus: input */
    PTD = 0x9F;                     /* select code 3 with the strobe low */
    h = TBCNTH;                     /* (reading the high byte latches the low one) */
    l = TBCNTL;
    v = PTA;
    PTD = 0xFF;
    DDRA = 0xFF;
    TBSC &= (uint8_t)~0x80;         /* clear the overflow flag */
    if (h == 0 && l < SCAN_LATE)
        keyrow[v >> 5] = v & 0x1F;
}

static uint8_t pad_last;

static void keypad_start(void)
{
    TBSC = 0x30;                    /* stop + reset */
    TBMOD = 4915;                   /* 4.9152 MHz / 1 kHz */
    TBCH1 = 2458;
    TBSC1 = 0x1E;                   /* PWM on TBCH1, toggle on overflow */
    TBSC = 0x40;                    /* run, overflow interrupt on */
    CLI();
}

/* The buttons as F_* bits. Call every 10 ms: it also makes the slow "alive"
 * square wave on PTF4. A key counts as released after two calls, against
 * contact bounce. */
static uint8_t pad_read(void)
{
    uint8_t v = keyrow[2], now;
    now = (uint8_t)((v & 0x03) | (uint8_t)((v & 0x1C) << 3) | (uint8_t)((keyrow[6] & 0x07) << 2));
    v = now | pad_last;
    pad_last = now;
    PTF ^= 0x10;
    return v;
}

/* Every port to a safe state, every latch cleared. */
static void board_safe(void)
{
    uint8_t i;
    PTA = 0x00;  DDRA = 0xFF;
    PTB = 0x00;  DDRB = 0x9F;       /* PTB7 = RS-485 DE, off (receive) */
    PTC = 0x00;  DDRC = 0x30;
    PTD = 0xC7;  DDRD = 0xFF;
    for (i = 0; i < 6; i++)
        panel_shadow[i] = 0;
    outputs_off();
    PTE = 0xF1;  DDRE = 0xFD;       /* PTE2 low */
    PTF = 0x50;  DDRF = 0x70;
    DDRG = 0x00;
    PTH = 0x00;  DDRH = 0x02;
}

static uint16_t pit_now(void)
{
    uint8_t h = PCNTH;
    uint8_t l = PCNTL;
    return ((uint16_t)h << 8) | l;
}

static void pll_on(void)            /* bus = 4.9152 MHz, from the crystal of the same frequency */
{
    PCTL &= (uint8_t)~0x20;
    PPG = 0x44;
    PCTL |= 0x20;
    NOP(); NOP(); NOP(); NOP(); NOP(); NOP(); NOP(); NOP(); NOP(); NOP();
    PCTL |= 0x10;
}

static void pit_free_run(void)
{
    PMODH = 0xFF;
    PMODL = 0xFF;
    PSC = 0x16;                     /* PRST, prescaler /64, running */
}

/* ------------------------------------------------------------- state */
#define NE 8                        /* enemies per level (one bit each in f_edirty); items follow them in lv_obj */

static uint8_t __xdata txbuf[256];
static uint8_t txh, txt;
static uint16_t rng;
static uint8_t beep_t, refresh_t;

/* ------------------------------------------------------------- serial */
static void tx_pump(void)
{
    if (txh != txt) {
        if (SCS1 & 0x80) {          /* SCTE: data register empty */
            PTB |= 0x80;            /* RS-485 driver on */
            SCDR = txbuf[txt];
            txt++;
        }
    } else if (PTB & 0x80) {
        if (SCS1 & 0x40)            /* TC: last stop bit gone */
            PTB &= (uint8_t)~0x80;  /* back to receive */
    }
}

static void out(char c)
{
    while ((uint8_t)(txh + 1) == txt) {
        tx_pump();
        cop_feed();
    }
    txbuf[txh] = (uint8_t)c;
    txh++;
}

/* free space in the transmit buffer: f_send() only sends what fits,
 * so the game never waits for the serial line */
static uint8_t room(void)
{
    return (uint8_t)(txt - txh - 1);
}

/* Decimal output by subtracting powers of ten: this 8-bit CPU has no
 * divide wider than 16/8, and SDCC's 32-bit division is slow. */
static const uint32_t pow10[9] = {
    1000000000UL, 100000000UL, 10000000UL, 1000000UL, 100000UL,
    10000UL, 1000UL, 100UL, 10UL
};

static void out_u32(uint32_t v, uint8_t width)
{
    char b[10];
    uint8_t i, n = 0, d;
    for (i = 0; i < 9; i++) {
        d = '0';
        while (v >= pow10[i]) {
            v -= pow10[i];
            d++;
        }
        if (n || d != '0')
            b[n++] = (char)d;
    }
    b[n++] = (char)('0' + (uint8_t)v);
    while (width > n) {
        out(' ');
        width--;
    }
    for (i = 0; i < n; i++)
        out(b[i]);
}

static void sci_init(void)
{
    SCBR = 0x03;                    /* 9600 baud from the 4.9152 MHz crystal */
    SCC1 = 0x40;                    /* ENSCI, 8 data bits, no parity */
    SCC2 = 0x0C;                    /* TE, RE, no interrupts */
    SCC3 = 0x00;
}

/* -------------------------------------------------------------- sound */
static void beep(uint16_t mod, uint8_t ticks)
{
    TASC = 0x30;                    /* stop + reset, prescaler 1 */
    TAMODH = (uint8_t)(mod >> 8);
    TAMODL = (uint8_t)mod;
    TACH1H = (uint8_t)(mod >> 9);
    TACH1L = (uint8_t)(mod >> 1);
    TASC1 = 0x1E;                   /* unbuffered PWM on PTE3/TACH1 */
    TASC = 0x00;
    beep_t = ticks;
}

static void beep_off(void)
{
    TASC = 0x30;
    TASC1 = 0x00;                   /* pin back to PTE3 = 0 */
}

static void apc_begin(char kind)
{
    out(27);
    out('_');
    out(kind);
}

static void apc_end(void)
{
    out(27);
    out('\\');
}

static void apc_hex(uint8_t v)
{
    v &= 0x0F;
    out((char)(v < 10 ? '0' + v : 'A' - 10 + v));
}

/* Send what is left, wait until no button is down, then let the watchdog
 * reset the board: the game starts again from power-on. */
static void flush(void)
{
    while (txh != txt || (PTB & 0x80)) {
        tx_pump();
        cop_feed();
    }
}

static void leave(void)
{
    flush();
    while (pad_read())
        cop_feed();
    for (;;)
        ;                           /* no COP feed: watchdog reset in ~53 ms */
}

static void ticks(uint8_t n)        /* n x 10 ms */
{
    uint16_t t;
    while (n--) {
        t = pit_now();
        while ((uint16_t)(pit_now() - t) < TICK_COUNTS) {
            cop_feed();
            tx_pump();
        }
    }
}

/* The player moves in 1/256 tile; collisions, enemies and sight lines work
 * in 1/16 tile so they fit 8-bit arithmetic (the map is 16 x 16 tiles). */
static __xdata uint8_t fmap[128];
static __xdata uint8_t e_x[NE];
static __xdata uint8_t e_y[NE];
static __xdata uint8_t e_st[NE];
static uint8_t __data e_t[NE], e_cd[NE];
static uint16_t f_x, f_y, s_x, s_y, f_a, f_score, f_quit_t, f_timer;
static uint16_t f_rowdirty, f_taken, f_itemdirty;
static uint8_t s_a, f_hp, f_ammo, f_lv, f_mode, f_cd, f_ne, f_no, f_edirty;
static uint8_t f_prev, f_ai, f_sync_t, f_mode_sent, f_lv_sent, f_hud_dirty, f_armed, f_exit;
static uint8_t __data f_ev[6];
static uint8_t f_nev;
static const uint8_t *__data ob;         /* this level's object tiles: enemies, health, ammo, bean bags */
static uint8_t __data f_flip;             /* $FF: this level is a map turned 180 degrees (tile t is at $FF - t) */
static uint8_t f_nh, f_na;          /* where the ammo and the bean bags start in ob */

static uint8_t ob_at(uint8_t i)     /* the tile object i is on */
{
    return ob[i] ^ f_flip;
}

static uint8_t ob_kind(uint8_t i)
{
    return i < f_ne ? 0 : i < f_nh ? 1 : i < f_na ? 2 : 3;
}

static const int8_t sin_q[65] = {
    0, 3, 6, 9, 12, 16, 19, 22, 25, 28, 31, 34, 37, 40, 43, 46,
    49, 51, 54, 57, 60, 63, 65, 68, 71, 73, 76, 78, 81, 83, 85, 88,
    90, 92, 94, 96, 98, 100, 102, 104, 106, 107, 109, 111, 112, 113, 115, 116,
    117, 118, 120, 121, 122, 122, 123, 124, 125, 125, 126, 126, 126, 127, 127, 127,
    127
};

static int8_t sin8(uint8_t a)
{
    uint8_t i = a & 63;
    int8_t v = (a & 64) ? sin_q[64 - i] : sin_q[i];
    return (a & 128) ? (int8_t)-v : v;
}

#define cos8(a) sin8((uint8_t)((a) + 64))

static uint8_t rnd8(void)
{
    rng ^= rng << 7;
    rng ^= rng >> 9;
    rng ^= rng << 8;
    return (uint8_t)rng;
}

static void f_event(char c)
{
    if (f_nev < sizeof f_ev)
        f_ev[f_nev++] = (uint8_t)c;
}

/* ------------------------------------------------------------------ map */
static uint8_t tile(uint8_t tx, uint8_t ty)
{
    uint8_t b = fmap[(uint8_t)(ty << 3) | (tx >> 1)];
    return (tx & 1) ? (b & 0x0F) : (b >> 4);
}

static void put_tile(uint8_t pos, uint8_t t)
{
    if (pos & 1) {
        pos >>= 1;
        fmap[pos] = (fmap[pos] & 0xF0) | t;
    } else {
        pos >>= 1;
        fmap[pos] = (fmap[pos] & 0x0F) | (uint8_t)(t << 4);
    }
}

/* x, y in 1/16 tile; the border is wall, so nothing ever leaves the map */
static uint8_t solid(uint8_t x, uint8_t y)
{
    uint8_t t = tile(x >> 4, y >> 4);
    return t && t != 6;
}

/* the player walked into (x, y): doors open, the exit ends the level */
static void bump(uint8_t x, uint8_t y)
{
    uint8_t tx = x >> 4, ty = y >> 4, t = tile(tx, ty);
    if (t == 4) {
        put_tile((y & 0xF0) | tx, 6);
        f_rowdirty |= (uint16_t)1 << ty;
        f_event('o');
        beep(11170, 4);
    } else if (t == 5) {
        f_exit = 1;
    }
}

/* any corner of a box of half-size 4/16 tile in a wall? */
static uint8_t box_hits(uint8_t x, uint8_t y, uint8_t player)
{
    uint8_t k, cx, cy;
    for (k = 0; k < 4; k++) {
        cx = (k & 1) ? x + 4 : x - 4;
        cy = (k & 2) ? y + 4 : y - 4;
        if (solid(cx, cy)) {
            if (player)
                bump(cx, cy);
            return 1;
        }
    }
    return 0;
}

/* true when no wall lies between the two points (quarter-tile steps) */
static uint8_t los(uint8_t x0, uint8_t y0, uint8_t x1, uint8_t y1)
{
    int16_t dx = (int16_t)x1 - x0, dy = (int16_t)y1 - y0, sx, sy;
    uint16_t x = (uint16_t)x0 << 7, y = (uint16_t)y0 << 7;
    uint8_t ax = (uint8_t)(dx < 0 ? -dx : dx), ay = (uint8_t)(dy < 0 ? -dy : dy), n, i;
    n = ((ax > ay ? ax : ay) >> 2) + 1;
    sx = (dx << 7) / n;
    sy = (dy << 7) / n;
    for (i = 1; i < n; i++) {
        x += sx;
        y += sy;
        if (solid((uint8_t)(x >> 7), (uint8_t)(y >> 7)))
            return 0;
    }
    return 1;
}

/* --------------------------------------------------------------- levels */
static void level_start(void)
{
    uint8_t i, k, v = 0, w;
    const uint8_t *m = lv_ptr[f_lv & 3];    /* levels 5-7 are maps 1-3 turned round */
    f_flip = f_lv & 4 ? 0xFF : 0;
    /* record: walls (B << 4 | A), start tile, exit tile, start angle | enemies,
     * health << 4 | ammo, bean bags, 49 bytes of map, object tiles.
     * The map is the 14 x 14 inside, 2 bits a tile: floor, wall A, wall B, door. */
    w = m[0];
    k = (uint8_t)(w << 4) | (w & 0x0F);
    for (i = 0; i < 128; i++)
        fmap[i] = k;                /* the border is wall A */
    put_tile(m[2] ^ f_flip, 5);
    ob = m + 6;
    f_no = 0;
    for (k = 0x11; k < 0xEF; k++) {
        i = k & 15;
        if (i == 0 || i == 15)
            continue;
        if (!(f_no++ & 3))
            v = *ob++;
        i = v >> 6;
        v <<= 2;
        i = i == 0 ? 0 : i == 1 ? w & 0x0F : i == 2 ? w >> 4 : 4;
        put_tile(k ^ f_flip, i);
    }
    k = m[1] ^ f_flip;
    f_x = ((uint16_t)(k & 15) << 8) | 128;
    f_y = ((uint16_t)(k >> 4) << 8) | 128;
    f_a = (uint16_t)((m[3] & 0xC0) ^ (f_flip & 0x80)) << 8;
    v = m[3] & 0x3F;
    f_nh = v + (m[4] >> 4);
    f_na = f_nh + (m[4] & 0x0F);
    f_no = f_na + m[5];
    f_ne = 0;
    while (f_ne < v) {
        k = ob_at(f_ne);
        e_x[f_ne] = (uint8_t)(k << 4) | 8;
        e_y[f_ne] = (k & 0xF0) | 8;
        e_st[f_ne] = 0;
        e_cd[f_ne] = 0;
        f_ne++;
    }
    f_taken = 0;
    f_exit = 0;
    f_cd = 50;                      /* the fire press that started the level is not a shot */
    f_mode = 1;
    f_lv_sent = 0xFF;               /* L, then the whole world */
    f_rowdirty = 0xFFFF;
    f_edirty = 0xFF;
    f_itemdirty = 0xFFFF;
    f_hud_dirty = 1;
    s_a = (uint8_t)~(f_a >> 8);     /* force a V */
}

static void hurt(uint8_t dmg)
{
    f_hp = f_hp > dmg ? f_hp - dmg : 0;
    f_hud_dirty = 1;
    f_event('h');
    beep(22341, 8);                 /* 220 Hz */
    if (!f_hp) {
        f_mode = 3;
        f_timer = 0;
        f_event('d');
        beep(44682, 60);            /* 110 Hz */
    }
}

/* ---------------------------------------------------------------- shots */
static void fire(void)
{
    uint8_t a = (uint8_t)(f_a >> 8), px = (uint8_t)(f_x >> 4), py = (uint8_t)(f_y >> 4);
    int8_t c = cos8(a), s = sin8(a);
    int16_t rx, ry, f, l, bestf = 0x7FFF;
    uint8_t i, best = 0xFF;
    if (!f_ammo) {
        f_event('n');
        beep(1638, 2);              /* 3 kHz click */
        f_cd = 30;
        return;
    }
    f_ammo--;
    f_cd = 35;
    f_hud_dirty = 1;
    f_event('f');
    beep(3724, 3);                  /* 1320 Hz */
    for (i = 0; i < f_ne; i++) {
        if (e_st[i] == 4)
            continue;
        rx = ((int16_t)e_x[i] - px) >> 1;          /* 1/8 tile */
        ry = ((int16_t)e_y[i] - py) >> 1;
        f = rx * c + ry * s;
        l = ry * c - rx * s;
        if (f <= 0 || l > 320 || l < -320)          /* 0.31 tile either side */
            continue;
        if (f < bestf && los(px, py, e_x[i], e_y[i])) {
            bestf = f;
            best = i;
        }
    }
    if (best == 0xFF)
        return;
    e_st[best] = 4;                 /* one shot roasts a bean */
    f_score += 100;
    f_event('k');
    beep(7447, 10);                 /* 660 Hz */
    f_edirty |= (uint8_t)(1 << best);
}

/* -------------------------------------------------------------- enemies */
static void enemies(void)
{
    uint8_t i, px = (uint8_t)(f_x >> 4), py = (uint8_t)(f_y >> 4), ax, ay, ad, bit;
    int16_t dx, dy;
    for (i = 0; i < f_ne; i++) {
        if (e_st[i] == 4)
            continue;
        bit = (uint8_t)(1 << i);
        dx = (int16_t)px - e_x[i];
        dy = (int16_t)py - e_y[i];
        ax = (uint8_t)(dx < 0 ? -dx : dx);
        ay = (uint8_t)(dy < 0 ? -dy : dy);
        ad = ax > ay ? ax : ay;
        if (e_st[i] == 0) {         /* idle until it sees you */
            if (ad < 144 && los(e_x[i], e_y[i], px, py)) {
                e_st[i] = 1;
                e_cd[i] = 15 + (rnd8() & 15);
                f_edirty |= bit;
            }
            continue;
        }
        if (e_st[i] >= 2) {         /* shooting or hurt: wait it out */
            if (!--e_t[i]) {
                e_st[i] = 1;
                f_edirty |= bit;
            }
            continue;
        }
        if (ad > 19) {              /* chase, one axis at a time */
            if (ax > 2 && !box_hits(dx > 0 ? e_x[i] + 1 : e_x[i] - 1, e_y[i], 0))
                e_x[i] += dx > 0 ? 1 : -1;
            if (ay > 2 && !box_hits(e_x[i], dy > 0 ? e_y[i] + 1 : e_y[i] - 1, 0))
                e_y[i] += dy > 0 ? 1 : -1;
            f_edirty |= bit;
        }
        if (e_cd[i]) {
            e_cd[i]--;
        } else if (ad < 128) {
            e_cd[i] = 25 + (rnd8() & 31);
            if (los(e_x[i], e_y[i], px, py)) {
                e_st[i] = 2;
                e_t[i] = 6;
                f_edirty |= bit;
                hurt(3 + (rnd8() & 7));
            }
        }
    }
}

/* -------------------------------------------------------------- pickups */
static void pickups(void)
{
    uint8_t j, k, pt = (uint8_t)(f_y >> 8) << 4 | (uint8_t)(f_x >> 8);
    uint16_t bit;
    for (j = f_ne; j < f_no; j++) {
        bit = (uint16_t)1 << j;
        if ((f_taken & bit) || ob_at(j) != pt)
            continue;
        k = ob_kind(j);
        if (k == 1) {
            if (f_hp >= 100)
                continue;           /* leave it for later */
            f_hp = f_hp > 75 ? 100 : f_hp + 25;
        } else if (k == 2) {
            f_ammo = f_ammo > 89 ? 99 : f_ammo + 10;
        } else {
            f_score += 50;
        }
        f_taken |= bit;
        f_itemdirty |= bit;
        f_hud_dirty = 1;
        f_event('p');
        beep(2792, 5);              /* 1760 Hz */
    }
}

/* ----------------------------------------------------------------- tick */
static void f_leds(void)
{
    uint8_t b, on;
    for (b = 0; b < 5; b++) {       /* keypad 1 LEDs: health in fifths */
        on = f_mode == 1 && f_hp > (uint8_t)(b * 20) ? 1 : 0;
        if ((panel_shadow[b] & 1) != on) {
            panel_shadow[b] = (panel_shadow[b] & 0xFE) | on;
            latch_write(SEL_PANEL, b, panel_shadow[b]);
            bus_idle();
        }
    }
}

static void f_tick(void)
{
    uint8_t held = pad_read(), pressed = held & (uint8_t)~f_prev, a;
    int8_t c, s, fw, st;
    int16_t dx, dy;
    f_prev = held;

    if (beep_t && !--beep_t)
        beep_off();
    if (++refresh_t >= 50) {
        refresh_t = 0;
        outputs_off();
    }
    if (++f_sync_t >= 200) {        /* 2 s: re-send the whole world */
        f_sync_t = 0;
        f_rowdirty = 0xFFFF;
        f_edirty = 0xFF;
        f_itemdirty = 0xFFFF;
        f_hud_dirty = 1;
        f_mode_sent = 0xFF;
    }
    if ((held & (F_TL | F_TR)) == (F_TL | F_TR)) {
        if (++f_quit_t >= 300)
            f_mode = 4;
    } else {
        f_quit_t = 0;
    }
    if (!held)
        f_armed = 1;                /* no key held over from power-on */
    if (f_timer < 1000)
        f_timer++;

    if (f_mode != 1) {
        if (f_mode == 0) {
            rng ^= pit_now();
            if (!(f_armed && pressed))
                return;
            if (!rng)
                rng = 0xACE1;
            f_lv = 0;
            f_hp = 100;
            f_ammo = 30;
            f_score = 0;
        } else if (f_mode == 4 || f_timer < 150 || !(pressed & F_FIRE)) {
            return;
        } else if (f_mode == 6) {   /* won: back to the title */
            f_mode = 0;
            return;
        } else if (f_mode == 3) {   /* died: same level again */
            f_hp = 100;
            if (f_ammo < 20)
                f_ammo = 20;
        } else {
            f_lv++;                 /* level done: next */
        }
        level_start();
        return;
    }

    a = (uint8_t)(f_a >> 8);
    if (held & F_TL)
        f_a -= 300;
    if (held & F_TR)
        f_a += 300;
    fw = (held & F_FW) ? 6 : (held & F_BK) ? -5 : 0;
    st = (held & F_SL) ? -5 : (held & F_SR) ? 5 : 0;
    if (fw || st) {
        c = cos8(a);
        s = sin8(a);
        dx = ((int16_t)c * fw - (int16_t)s * st) >> 7;
        dy = ((int16_t)s * fw + (int16_t)c * st) >> 7;
        if (dx && !box_hits((uint8_t)((f_x + dx) >> 4), (uint8_t)(f_y >> 4), 1))
            f_x += dx;
        if (dy && !box_hits((uint8_t)(f_x >> 4), (uint8_t)((f_y + dy) >> 4), 1))
            f_y += dy;
    }
    if (f_cd)
        f_cd--;
    else if (held & F_FIRE)
        fire();
    pickups();
    if (++f_ai >= 4) {              /* enemies think 25 times a second */
        f_ai = 0;
        enemies();
    }
    if (f_exit && f_mode == 1) {
        f_score += 500 + f_hp;
        f_hud_dirty = 1;
        f_timer = 0;
        f_mode = f_lv + 1 >= NLEVELS ? 6 : 5;
        f_event(f_mode == 6 ? 'v' : 'w');
        beep(5585, 30);             /* 880 Hz */
    }
}

/* ----------------------------------------------------------------- send */
static void apc_hex8(uint8_t v)
{
    apc_hex(v >> 4);
    apc_hex(v);
}

static void f_send(void)
{
    uint8_t i, r;
    uint16_t bit;
    if (f_mode != f_mode_sent && room() >= 8) {
        f_mode_sent = f_mode;
        apc_begin('M');
        out((char)('0' + f_mode));
        apc_end();
    }
    if (f_mode == 0 || f_mode == 4)
        return;
    if (f_lv != f_lv_sent && room() >= 8) {
        f_lv_sent = f_lv;
        apc_begin('L');
        out((char)('0' + f_lv));
        apc_end();
    }
    if (f_nev && room() >= 12) {
        apc_begin('X');
        for (i = 0; i < f_nev; i++)
            out((char)f_ev[i]);
        apc_end();
        f_nev = 0;
    }
    if ((f_x != s_x || f_y != s_y || (uint8_t)(f_a >> 8) != s_a) && room() >= 16) {
        s_x = f_x;
        s_y = f_y;
        s_a = (uint8_t)(f_a >> 8);
        apc_begin('V');
        apc_hex8((uint8_t)(f_x >> 8));
        apc_hex8((uint8_t)f_x);
        apc_hex8((uint8_t)(f_y >> 8));
        apc_hex8((uint8_t)f_y);
        apc_hex8(s_a);
        apc_end();
    }
    for (r = 0; r < 16 && f_rowdirty && room() >= 24; r++) {
        bit = (uint16_t)1 << r;
        if (!(f_rowdirty & bit))
            continue;
        f_rowdirty &= ~bit;
        apc_begin('W');
        apc_hex(r);
        for (i = 0; i < 8; i++)
            apc_hex8(fmap[(uint8_t)(r << 3) | i]);
        apc_end();
    }
    for (i = 0; i < f_ne && f_edirty && room() >= 12; i++) {
        r = (uint8_t)(1 << i);
        if (!(f_edirty & r))
            continue;
        f_edirty &= (uint8_t)~r;
        apc_begin('E');
        out((char)('0' + i));
        apc_hex8(e_x[i]);
        apc_hex8(e_y[i]);
        out((char)('0' + e_st[i]));
        apc_end();
    }
    for (i = f_ne; i < f_no && f_itemdirty && room() >= 12; i++) {
        bit = (uint16_t)1 << i;
        if (!(f_itemdirty & bit))
            continue;
        f_itemdirty &= ~bit;
        apc_begin('T');
        apc_hex((uint8_t)(i - f_ne));
        apc_hex8(ob_at(i));
        out((char)('0' + ob_kind(i)));
        out((f_taken & bit) ? '1' : '0');
        apc_end();
    }
    if (f_hud_dirty && room() >= 28) {
        f_hud_dirty = 0;
        apc_begin('U');
        out_u32(f_hp, 0);
        out(',');
        out_u32(f_ammo, 0);
        out(',');
        out_u32(f_score, 0);
        out(',');
        out_u32(f_lv, 0);
        apc_end();
    }
}

void game_main(void)
{
    uint16_t last, now, el;
    uint8_t n;

    pll_on();
    board_safe();
    keypad_start();
    pit_free_run();
    sci_init();
    rng = 0xACE1;
    ticks(250);                     /* the screen board starts more slowly: it must hear this */
    apc_begin('H');                 /* at 9600 baud: who we are, then the speed change */
    out('2');
    apc_end();
    apc_begin('B');
    out('7');
    apc_end();
    flush();
    SCBR = 0x00;                    /* 76,800 baud */
    f_mode_sent = 0xFF;
    last = pit_now();
    for (;;) {
        cop_feed();
        tx_pump();
        now = pit_now();
        el = now - last;
        if (el < TICK_COUNTS)
            continue;
        n = 0;
        while (el >= TICK_COUNTS && n < 10) {
            el -= TICK_COUNTS;
            last += TICK_COUNTS;
            n++;
            f_tick();
            cop_feed();
        }
        if (el >= TICK_COUNTS)
            last = now;
        f_leds();
        f_send();
        if (f_mode == 4) {          /* quit: wait for the keys, then start over */
            beep_off();
            leave();
        }
    }
}
