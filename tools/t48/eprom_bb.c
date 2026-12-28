/* SPDX-License-Identifier: GPL-3.0-or-later */
/*
 * eprom_bb.c - slow, bit-banged reader for a 27C010 (128K x 8, DIP32) EPROM
 * on an XGecu T48, using libminipro's pin-level API.
 *
 * Why: the T48's built-in 27C010 read routine returned all 0xFF for a
 * Fairchild FM27C010Q90 that worked fine in its own board. This reader
 * drives every pin itself with generous settling time:
 *   - VCC (pin 32), VPP (pin 1) and PGM (pin 31) all on the VCC rail (~5 V),
 *     the way many boards wire them
 *   - GND on pin 16
 *   - A0..A16, CE, OE as logic outputs; D0..D7 as inputs with pull-ups
 *   - CE and OE held low for the whole read
 *
 * The chip sits at the pin-1 end of the 40-pin ZIF socket (the end away
 * from the lever on the T48): chip pins 1-16 -> socket 1-16, 17-32 -> 25-40.
 *
 * Usage: eprom_bb <out.bin> [start_addr] [length] [settle_us]
 *   defaults: start 0, length 0x20000, settle 50 us
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>

#include "minipro.h"
#include "bitbang.h"

#define PKG 32

/* 27C010 DIP32 pinout (chip pin numbers) */
static uint8_t addr_pins[] = { 12, 11, 10, 9, 8, 7, 6, 5,	/* A0-A7  */
			       27, 26, 23, 25, 4, 28, 29, 3,	/* A8-A15 */
			       2, 0 };				/* A16    */
static uint8_t data_pins[] = { 13, 14, 15, 17, 18, 19, 20, 21, 0 }; /* D0-D7 */
static uint8_t ctrl_pins[] = { 22, 24, 0 };	/* CE, OE */
static uint8_t gnd_pins[] = { 16, 0 };
static uint8_t vcc_pins[] = { 32, 1, 31, 0 };	/* VCC, VPP, PGM */

static double now(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "usage: %s out.bin [start] [length] [settle_us]\n", argv[0]);
		return 2;
	}
	uint32_t start = argc > 2 ? strtoul(argv[2], NULL, 0) : 0;
	uint32_t len = argc > 3 ? strtoul(argv[3], NULL, 0) : 0x20000;
	unsigned settle = argc > 4 ? strtoul(argv[4], NULL, 0) : 50;
	if (start + len > 0x20000) {
		fprintf(stderr, "range past end of 27C010\n");
		return 2;
	}

	uint8_t *buf = malloc(len);
	uint8_t zif_dir[64], zif_state[64], zif[64];
	pin_driver_t drv[64];
	int rc = 1;

	minipro_handle_t *h = minipro_open(0);
	if (!h) {
		fprintf(stderr, "no programmer found\n");
		return 1;
	}
	if (h->version != MP_T48) {
		fprintf(stderr, "this tool is only for the T48\n");
		goto out;
	}
	if (minipro_reset_state(h))
		goto out;

	/* 1. Directions: address + CE/OE out, everything else in.
	 *    Control lines start high (chip disabled) before power is applied. */
	memset(zif_dir, MP_PIN_DIRECTION_IN, sizeof(zif_dir));
	memset(zif_state, 0, sizeof(zif_state));
	set_io_pins(zif_dir, addr_pins, MP_PIN_DIRECTION_OUT, PKG);
	set_io_pins(zif_dir, ctrl_pins, MP_PIN_DIRECTION_OUT, PKG);
	set_io_pins(zif_dir, data_pins, MP_PIN_DIRECTION_IN | MP_PIN_PULLUP, PKG);
	set_io_pins(zif_state, ctrl_pins, 1, PKG);
	if (minipro_set_zif_direction(h, zif_dir) || minipro_set_zif_state(h, zif_state))
		goto out;

	/* 2. Power: GND on 16; VCC rail on 32 (VCC), 1 (VPP), 31 (PGM). */
	memset(drv, 0, sizeof(drv));
	set_pwr_pins(drv, gnd_pins, 1, PKG, GND_PIN);
	set_pwr_pins(drv, vcc_pins, 1, PKG, VCC_PIN);
	if (minipro_set_pin_drivers(h, drv))
		goto out;
	/* index 9 -> firmware VCC code 40 (~4.97 V); VPP rail unused */
	if (minipro_set_voltages(h, 9, 0))
		goto out;
	usleep(200000);

	/* 3. Enable the chip: CE and OE low. */
	set_io_pins(zif_state, ctrl_pins, 0, PKG);
	if (minipro_set_zif_state(h, zif_state))
		goto out;
	usleep(10000);

	/* 4. Read. */
	double t0 = now();
	for (uint32_t i = 0; i < len; i++) {
		set_bits(zif_state, addr_pins, start + i, PKG);
		if (minipro_set_zif_state(h, zif_state))
			goto out;
		if (settle)
			usleep(settle);
		if (minipro_get_zif_state(h, zif))
			goto out;
		buf[i] = (uint8_t)get_bits(zif, data_pins, PKG);
		if ((i & 0xfff) == 0xfff || i + 1 == len) {
			double el = now() - t0;
			fprintf(stderr, "\r%6u / %u bytes  %.0f s elapsed  ~%.0f s left   ",
				i + 1, len, el, el / (i + 1) * (len - i - 1));
		}
	}
	fprintf(stderr, "\n");

	FILE *f = fopen(argv[1], "wb");
	if (!f || fwrite(buf, 1, len, f) != len) {
		perror(argv[1]);
		goto out;
	}
	fclose(f);
	rc = 0;

out:
	/* Disable chip, drop all power and pin drivers. */
	if (h) {
		set_io_pins(zif_state, ctrl_pins, 1, PKG);
		minipro_set_zif_state(h, zif_state);
		minipro_reset_state(h);
		minipro_close(h);
	}
	free(buf);
	if (rc)
		fprintf(stderr, "eprom_bb: FAILED\n");
	return rc;
}
