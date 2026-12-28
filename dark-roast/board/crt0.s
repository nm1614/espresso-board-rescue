; crt0.s - reset entry and the unused-interrupt stub for DARK ROAST.
; build.py puts the addresses of __entry, _keypad_isr and __spurious into the
; vector table at $FFCC-$FFFF.
;
; No C global has an initialiser, so RAM is simply cleared; there is no
; initialised-data copy.

	.module crt0
	.globl	_game_main
	.globl	__entry
	.globl	__spurious

	; same area order as SDCC's own hc08 crt0
	.area HOME    (CODE)
	.area GSINIT0 (CODE)
	.area GSINIT  (CODE)
	.area GSFINAL (CODE)
	.area CSEG    (CODE)
	.area XINIT   (CODE)
	.area CONST   (CODE)
	.area DSEG    (PAG)
	.area OSEG    (PAG, OVR)
	.area XSEG
	.area XISEG

	.area HOME    (CODE)
__entry:
	sei
	clra
	sta	0xffff		; feed the COP watchdog
	ldhx	#0x0450
	txs			; SP = $044F, top of the MC68HC08AZ0's RAM
	ldhx	#0x0050		; clear RAM $0050-$044F
00001$:
	clr	,x
	aix	#1
	cphx	#0x0450
	bne	00001$
	sta	0xffff
	jsr	_game_main	; never returns
__spurious:			; an interrupt nobody enabled: stop here, and the
	sei			; watchdog resets the board
00002$:
	bra	00002$
