/* the tables in assets_fb.c (tools/make_freedoom.py) */
#ifndef ASSETS_FD_H
#define ASSETS_FD_H
#include <stdint.h>
#define FD_KEY 255
#define FD_NMON 6
#define FD_NTHEME 4
#define FD_NNAMES 24
typedef struct { uint8_t w, h; int16_t left, top; uint32_t off; } fd_spr_t;   /* pixels at fd_pix + off, by columns */
extern const uint16_t fd_pal[256];
extern const uint8_t fd_pix[];
extern const fd_spr_t fd_spr[];
extern const uint8_t fd_mon[][10];      /* 4 walk, attack, 5 dying (the last stays) */
extern const uint8_t fd_item[], fd_gun[], fd_face[], fd_digit[];   /* health ammo cup; 4 gun 2 flash; 5 x (3 looks, ouch, grin) + dead; 0-9 % */
extern const uint8_t fd_walls[];        /* 128 x 128, by columns */
extern const uint8_t fd_flats[];        /* 64 x 64, by rows */
extern const uint8_t fd_theme[][7];     /* walls 1-3, door, exit; floor, ceiling */
extern const uint8_t fd_title[320 * 200], fd_bar[320 * 40];
extern const char *const fd_names[];
#endif
