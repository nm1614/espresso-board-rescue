/* SPDX-License-Identifier: GPL-3.0-or-later */
/*
 * rtc_bb.c - read, check and set a DS12887 / DS12C887 / M48T86 real-time
 * clock module (DIP-24) on an XGecu T48, bit-banging its bus through
 * libminipro's pin-level API.
 *
 * Why: new chips ship with the oscillator off, and some equipment never turns
 * it on. Setting the chip up here first avoids that. Reading an old chip shows
 * whether its battery is flat (register D bit 7, VRT = 0).
 *
 * Bus: Intel timing. MOT (pin 1) is tied to a T48 GND driver.
 *   AS (14) high then low latches the register address from AD0-7 (4-11);
 *   then CS# (13) low with RD# (17, the DS pin) or WR# (15, the R/W pin).
 *   AS is also driven by a GND driver (on = low, off = pulled high), because
 *   every T48 direction change briefly turns all I/O pins into pulled-up
 *   inputs: an I/O-driven AS would glitch high and re-open the address latch.
 * RESET# (18) is left as a pulled-up input (high). VCC on 24, GND on 12.
 *
 * The chip sits at the pin-1 end of the 40-pin ZIF (the end away from the
 * lever), notch away from the lever: chip pins 1-12 -> socket 1-12,
 * 13-24 -> socket 29-40.
 *
 * Usage:
 *   rtc_bb probe                           is a chip there and answering?
 *   rtc_bb pwrtest                         power up in stages (for finding shorts)
 *   rtc_bb read                            registers, battery flag, memory
 *   rtc_bb set YYYY-MM-DD HH:MM:SS DOW     (DOW 1-7, 1 = Sunday)
 *
 * "set" writes: B = 0x82 (SET, 24 h, BCD), A = 0x20 (oscillator on),
 * time and date in BCD, then B = 0x02, and checks that the seconds advance.
 * It leaves the chip's 114 bytes of memory alone. If your equipment expects
 * another format in register B (12 h, binary), change it here.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "minipro.h"
#include "bitbang.h"

#define PKG 24

static uint8_t ad_pins[] = { 4, 5, 6, 7, 8, 9, 10, 11, 0 };	/* AD0-AD7 */
static uint8_t cs_pin[] = { 13, 0 };
static uint8_t as_pin[] = { 14, 0 };
static uint8_t wr_pin[] = { 15, 0 };	/* R/W# pin = WR# in Intel mode */
static uint8_t rd_pin[] = { 17, 0 };	/* DS pin   = RD# in Intel mode */
static uint8_t gnd_pins[] = { 12, 1, 0 };	/* GND, MOT */
static uint8_t vcc_pins[] = { 24, 0 };

static minipro_handle_t *h;
static uint8_t zdir[64], zst[64], zin[64];
static unsigned settle = 20;

#define CHK(x) do { if (x) { fprintf(stderr, "T48 error at %s\n", #x); return -1; } } while (0)

static int push(void) { return minipro_set_zif_state(h, zst); }
static void pin(uint8_t *p, int v) { set_io_pins(zst, p, v, PKG); }

static int bus_out(int out)
{
	set_io_pins(zdir, ad_pins, out ? MP_PIN_DIRECTION_OUT
				      : (MP_PIN_DIRECTION_IN | MP_PIN_PULLUP), PKG);
	return minipro_set_zif_direction(h, zdir);
}

static pin_driver_t drv[64];

static int set_as(int high)
{
	memset(drv, 0, sizeof(drv));
	set_pwr_pins(drv, gnd_pins, 1, PKG, GND_PIN);
	set_pwr_pins(drv, vcc_pins, 1, PKG, VCC_PIN);
	if (!high)
		set_pwr_pins(drv, as_pin, 1, PKG, GND_PIN);
	return minipro_set_pin_drivers(h, drv);
}

static int latch_addr(uint8_t reg)
{
	CHK(bus_out(1));
	set_bits(zst, ad_pins, reg, PKG);
	pin(cs_pin, 1); pin(rd_pin, 1); pin(wr_pin, 1);
	CHK(push());
	CHK(set_as(1));
	CHK(set_as(0));		/* falling edge latches the address */
	return 0;
}

static int rd(uint8_t reg)
{
	if (latch_addr(reg)) return -1;
	CHK(bus_out(0));
	pin(cs_pin, 0); pin(rd_pin, 0); CHK(push());
	if (settle) usleep(settle);
	CHK(minipro_get_zif_state(h, zin));
	int v = (int)get_bits(zin, ad_pins, PKG) & 0xff;
	pin(rd_pin, 1); CHK(push());
	pin(cs_pin, 1); CHK(push());
	return v;
}

static int wr(uint8_t reg, uint8_t val)
{
	if (latch_addr(reg)) return -1;
	set_bits(zst, ad_pins, val, PKG); CHK(push());
	pin(cs_pin, 0); CHK(push());
	pin(wr_pin, 0); CHK(push());
	if (settle) usleep(settle);
	pin(wr_pin, 1); CHK(push());	/* rising edge latches the data */
	pin(cs_pin, 1); CHK(push());
	return 0;
}

static unsigned bcd(unsigned v) { return ((v / 10) << 4) | (v % 10); }

static int dump(void)
{
	int r[128];
	for (int i = 0; i < 128; i++)
		if ((r[i] = rd(i)) < 0) return -1;

	printf("registers 0-13:");
	for (int i = 0; i < 14; i++) printf(" %02X", r[i]);
	printf("\n");
	int B = r[11], D = r[13], A = r[10];
	const char *fmt = (B & 0x04) ? "binary" : "BCD";
	printf("time  %02X:%02X:%02X  weekday %02X  date %02X-%02X-%02X  (as stored, %s, %s)\n",
	       r[4], r[2], r[0], r[6], r[7], r[8], r[9], fmt, (B & 0x02) ? "24 h" : "12 h");
	printf("reg A %02X: divider bits %d%d%d -> %s\n", A, (A >> 6) & 1, (A >> 5) & 1, (A >> 4) & 1,
	       ((A >> 4) & 7) == 2 ? "oscillator ON, counting" :
	       ((A >> 4) & 7) == 0 ? "000: oscillator off" : "oscillator off / held in reset");
	printf("reg B %02X: SET=%d\n", B, (B >> 7) & 1);
	printf("reg D %02X: VRT=%d -> %s\n", D, (D >> 7) & 1,
	       (D & 0x80) ? "battery OK" : "BATTERY FLAT (contents not trustworthy)");
	int wd = r[6];
	printf("weekday register %d %s\n", wd, (wd >= 1 && wd <= 7) ? "(valid)" :
	       "(INVALID)");
	printf("NVRAM 14-127:\n");
	for (int i = 14; i < 128; i++)
		printf("%02X%s", r[i], ((i - 13) % 16 == 0) ? "\n" : " ");
	printf("\n");

	int s0 = r[0];
	sleep(2);
	int s1 = rd(0);
	if (s1 < 0) return -1;
	printf("seconds %02X -> %02X after 2 s: clock %s\n", s0, s1,
	       s0 == s1 ? "NOT running" : "running");
	return 0;
}

static int set_time(int argc, char **argv)
{
	int Y, Mo, Dd, hh, mm, ss, dow;
	if (argc < 5 || sscanf(argv[2], "%d-%d-%d", &Y, &Mo, &Dd) != 3 ||
	    sscanf(argv[3], "%d:%d:%d", &hh, &mm, &ss) != 3 ||
	    (dow = atoi(argv[4])) < 1 || dow > 7) {
		fprintf(stderr, "usage: rtc_bb set YYYY-MM-DD HH:MM:SS DOW(1-7, 1=Sunday)\n");
		return -1;
	}
	if (wr(11, 0x82) || wr(10, 0x20)) return -1;
	if (wr(0, bcd(ss)) || wr(2, bcd(mm)) || wr(4, bcd(hh)) || wr(6, dow) ||
	    wr(7, bcd(Dd)) || wr(8, bcd(Mo)) || wr(9, bcd(Y % 100)))
		return -1;
	if (wr(11, 0x02)) return -1;
	printf("written: %04d-%02d-%02d %02d:%02d:%02d weekday %d\n", Y, Mo, Dd, hh, mm, ss, dow);
	return dump();
}

int main(int argc, char **argv)
{
	if (argc < 2 || (strcmp(argv[1], "read") && strcmp(argv[1], "set") && strcmp(argv[1], "probe") && strcmp(argv[1], "pwrtest"))) {
		fprintf(stderr, "usage: %s probe | pwrtest | read | set YYYY-MM-DD HH:MM:SS DOW\n", argv[0]);
		return 2;
	}
	int rc = 1;

	h = minipro_open(0);
	if (!h) { fprintf(stderr, "no programmer found\n"); return 1; }
	if (h->version != MP_T48) { fprintf(stderr, "this tool is only for the T48\n"); goto out; }
	if (minipro_reset_state(h)) goto out;

	/* Directions and idle levels before power: CS#/RD#/WR# outputs high,
	 * AD lines and RESET# pulled-up inputs; MOT and AS on GND drivers. */
	memset(zdir, MP_PIN_DIRECTION_IN | MP_PIN_PULLUP, sizeof(zdir));
	memset(zst, 0, sizeof(zst));
	set_io_pins(zdir, cs_pin, MP_PIN_DIRECTION_OUT, PKG);
	set_io_pins(zdir, rd_pin, MP_PIN_DIRECTION_OUT, PKG);
	set_io_pins(zdir, wr_pin, MP_PIN_DIRECTION_OUT, PKG);
	pin(cs_pin, 1); pin(wr_pin, 1); pin(rd_pin, 1);
	if (minipro_set_zif_direction(h, zdir) || push()) goto out;
	int staged = !strcmp(argv[1], "pwrtest");
	if (!staged) {
		if (set_as(0)) goto out;
		if (minipro_set_voltages(h, 9, 0)) goto out;	/* ~5 V, as for the EPROM */
		usleep(1500000);
	}	/* chip ignores the bus for up to 200 ms after power-up */

	if (!strcmp(argv[1], "pwrtest")) {
		/* Staged power-up: which GND driver, if any, makes the T48 drop out. */
		static uint8_t g12[] = { 12, 0 }, g1[] = { 1, 0 };
		if (minipro_get_zif_state(h, zin)) goto out;
		printf("%-28s pins 1-24: ", "nothing powered");
		for (int p = 1; p <= 24; p++) printf("%d", zin[(p <= 12 ? p : p + 16) - 1]);
		printf("\n");
		for (int stage = 0; stage < 3; stage++) {
			memset(drv, 0, sizeof(drv));
			set_pwr_pins(drv, vcc_pins, 1, PKG, VCC_PIN);
			set_pwr_pins(drv, g12, 1, PKG, GND_PIN);
			if (stage >= 1) set_pwr_pins(drv, g1, 1, PKG, GND_PIN);
			if (stage >= 2) set_pwr_pins(drv, as_pin, 1, PKG, GND_PIN);
			if (minipro_set_pin_drivers(h, drv)) goto out;
			if (stage == 0 && minipro_set_voltages(h, 9, 0)) goto out;
			usleep(300000);
			if (minipro_get_zif_state(h, zin)) goto out;
			printf("%-28s pins 1-24: ", stage == 0 ? "GND 12 + VCC 24" :
			       stage == 1 ? "+ GND on 1 (MOT)" : "+ GND on 14 (AS)");
			for (int p = 1; p <= 24; p++) printf("%d", zin[(p <= 12 ? p : p + 16) - 1]);
			printf("   (pin 12 must read 0)\n");
		}
		rc = 0;
	} else if (!strcmp(argv[1], "probe")) {
		/* Idle snapshot: chip deselected, AD0-7 (pins 4-11) should float high. */
		if (minipro_get_zif_state(h, zin)) goto out;
		printf("idle levels, chip pins 1-24:");
		for (int p = 1; p <= 24; p++)
			printf(" %d:%d", p, zin[(p <= 12 ? p : p + 16) - 1]);
		printf("\n");
		/* Bus test: NVRAM byte 127 must hold 55/AA while powered. */
		int old = rd(127), a, b;
		if (old < 0 || wr(127, 0x55) || (a = rd(127)) < 0 ||
		    wr(127, 0xAA) || (b = rd(127)) < 0 || wr(127, old))
			goto out;
		printf("NVRAM[127]: was %02X, wrote 55 read %02X, wrote AA read %02X -> %s\n",
		       old, a, b, (a == 0x55 && b == 0xAA) ? "BUS OK, chip responds" :
		       "NO RESPONSE (chip unpowered, misplaced or dead)");
		rc = 0;
	} else if (!strcmp(argv[1], "read"))
		rc = dump() ? 1 : 0;
	else
		rc = set_time(argc, argv) ? 1 : 0;

out:
	if (h) {
		pin(cs_pin, 1); pin(rd_pin, 1); pin(wr_pin, 1);
		minipro_set_zif_state(h, zst);
		minipro_reset_state(h);
		minipro_close(h);
	}
	if (rc) fprintf(stderr, "rtc_bb: FAILED\n");
	return rc;
}
