# Board 2 processor pins

MC68HC08AZ0, 100 pins. Look at the component side with the triacs on the right. Pin 1 is at the dimple, at the bottom left, and the numbers run anticlockwise.

Pin names are from Motorola's data sheet. The last column has what each pin does on this board, where I know it.

| Pin | Name | Position | On this board |
|---|---|---|---|
| 1 | PTC4 | bottom row, 1 from left | I2C data (SDA), serial EEPROM |
| 2 | IRQ | bottom row, 2 from left |  |
| 3 | RST | bottom row, 3 from left |  |
| 4 | PTF0/TACH2 | bottom row, 4 from left | flow meter |
| 5 | PTF1/TACH3 | bottom row, 5 from left | flow meter |
| 6 | PTF2 | bottom row, 6 from left | flow meter |
| 7 | PTF3 | bottom row, 7 from left | flow meter |
| 8 | PTF4/TBCH0 | bottom row, 8 from left |  |
| 9 | EVDD1 | bottom row, 9 from left |  |
| 10 | EDB7 | bottom row, 10 from left | EPROM data bus |
| 11 | EAB0 | bottom row, 11 from left | EPROM address bus |
| 12 | EAB1 | bottom row, 12 from left | EPROM address bus |
| 13 | EAB2 | bottom row, 13 from left | EPROM address bus |
| 14 | EAB3 | bottom row, 14 from left | EPROM address bus |
| 15 | EAB4 | bottom row, 15 from left | EPROM address bus |
| 16 | EAB5 | bottom row, 16 from left | EPROM address bus |
| 17 | EVSS1 | bottom row, 17 from left |  |
| 18 | CANRx | bottom row, 18 from left |  |
| 19 | CANTx | bottom row, 19 from left |  |
| 20 | PTF5/TBCH1 | bottom row, 20 from left | keypad scan clock |
| 21 | PTF6 | bottom row, 21 from left |  |
| 22 | PTE0/TxD | bottom row, 22 from left | serial out, to the RS-485 chip |
| 23 | PTE1/RxD | bottom row, 23 from left | serial in, from the RS-485 chip |
| 24 | PTE2/TACH0 | bottom row, 24 from left |  |
| 25 | PTE3/TACH1 | bottom row, 25 from left | beeper |
| 26 | PTE4/SS | right side, 1 from bottom |  |
| 27 | PTE5/MISO | right side, 2 from bottom |  |
| 28 | PTE6/MOSI | right side, 3 from bottom |  |
| 29 | PTE7/SPSCK | right side, 4 from bottom |  |
| 30 | VSS | right side, 5 from bottom |  |
| 31 | VDD | right side, 6 from bottom |  |
| 32 | PTG0/KBD0 | right side, 7 from bottom | key |
| 33 | PTG1/KBD1 | right side, 8 from bottom | key |
| 34 | PTG2/KBD2 | right side, 9 from bottom | key |
| 35 | EVDD2 | right side, 10 from bottom |  |
| 36 | EAB6 | right side, 11 from bottom | EPROM address bus |
| 37 | EAB7 | right side, 12 from bottom | EPROM address bus |
| 38 | EAB8 | right side, 13 from bottom | EPROM address bus |
| 39 | EAB9 | right side, 14 from bottom | EPROM address bus |
| 40 | EAB10 | right side, 15 from bottom | EPROM address bus |
| 41 | EAB11 | right side, 16 from bottom | EPROM address bus |
| 42 | EAB12 | right side, 17 from bottom | EPROM address bus |
| 43 | EVSS2 | right side, 18 from bottom |  |
| 44 | PTA0 | right side, 19 from bottom | data bus: clock chip, latches, keypad |
| 45 | PTA1 | right side, 20 from bottom | data bus: clock chip, latches, keypad |
| 46 | PTA2 | right side, 21 from bottom | data bus: clock chip, latches, keypad |
| 47 | PTA3 | right side, 22 from bottom | data bus: clock chip, latches, keypad |
| 48 | PTA4 | right side, 23 from bottom | data bus: clock chip, latches, keypad |
| 49 | PTA5 | right side, 24 from bottom | data bus: clock chip, latches, keypad |
| 50 | PTA6 | right side, 25 from bottom | data bus: clock chip, latches, keypad |
| 51 | PTA7 | top row, 1 from right | data bus: clock chip, latches, keypad |
| 52 | PTB0/ATD0 | top row, 2 from right |  |
| 53 | PTB1/ATD1 | top row, 3 from right |  |
| 54 | PTB2/ATD2 | top row, 4 from right |  |
| 55 | PTB3/ATD3 | top row, 5 from right |  |
| 56 | PTB4/ATD4 | top row, 6 from right |  |
| 57 | PTB5/ATD5 | top row, 7 from right |  |
| 58 | PTB6/ATD6 | top row, 8 from right |  |
| 59 | PTB7/ATD7 | top row, 9 from right |  |
| 60 | EVSS3 | top row, 10 from right |  |
| 61 | EAB13 | top row, 11 from right | EPROM address bus |
| 62 | EAB14 | top row, 12 from right | EPROM address bus |
| 63 | EAB15 | top row, 13 from right |  |
| 64 | CS0 | top row, 14 from right |  |
| 65 | CS1 | top row, 15 from right |  |
| 66 | REB | top row, 16 from right |  |
| 67 | WEB | top row, 17 from right |  |
| 68 | WSCLK | top row, 18 from right |  |
| 69 | PTD0 | top row, 19 from right | clock chip AS |
| 70 | PTD1 | top row, 20 from right | clock chip RD |
| 71 | VDDAREF | top row, 21 from right |  |
| 72 | AVSS/VREFL | top row, 22 from right |  |
| 73 | PTD2 | top row, 23 from right | clock chip WR |
| 74 | PTD3 | top row, 24 from right | device select |
| 75 | PTH0/KBD3 | top row, 25 from right | key |
| 76 | PTH1/KBD4 | left side, 1 from top | **heater enable** |
| 77 | PTD4/TBLCK | left side, 2 from top | device select |
| 78 | PTD5 | left side, 3 from top | device select |
| 79 | PTD6/TACLK | left side, 4 from top | device strobe |
| 80 | PTD7 | left side, 5 from top |  |
| 81 | VREFH | left side, 6 from top |  |
| 82 | EVSS4 | left side, 7 from top |  |
| 83 | EDB0 | left side, 8 from top | EPROM data bus |
| 84 | EDB1 | left side, 9 from top | EPROM data bus |
| 85 | EDB2 | left side, 10 from top | EPROM data bus |
| 86 | EDB3 | left side, 11 from top | EPROM data bus |
| 87 | EDB4 | left side, 12 from top | EPROM data bus |
| 88 | EDB5 | left side, 13 from top | EPROM data bus |
| 89 | EDB6 | left side, 14 from top | EPROM data bus |
| 90 | EVDD3 | left side, 15 from top |  |
| 91 | VDDA | left side, 16 from top |  |
| 92 | VSSA | left side, 17 from top |  |
| 93 | CGMXFC | left side, 18 from top |  |
| 94 | OSC2 | left side, 19 from top |  |
| 95 | OSC1 | left side, 20 from top |  |
| 96 | PTC0 | left side, 21 from top | configuration input |
| 97 | PTC1 | left side, 22 from top | configuration input |
| 98 | PTC2/MCLK | left side, 23 from top | configuration input |
| 99 | PTC3 | left side, 24 from top | configuration input |
| 100 | PTC5 | left side, 25 from top | I2C clock (SCL) |
