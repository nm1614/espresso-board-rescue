# DARK ROAST

A DOOM-style shooter for an espresso machine: seven levels of angry coffee beans, mugs and portafilters.

![Four frames from the game](../docs/images/22_dark_roast.png)

The machine's own 8-bit processor (a Motorola 68HC08 from 2003) runs the whole game: map, movement, enemies, shots and score. It can't draw, so it sends the state over one serial wire to an ESP32 display, which renders the 3D view. No DOOM code is used.

## Read this first

- **This is a complete program for its own chip.** It holds none of the machine maker's code. With it in the EPROM socket the machine is a game console and **makes no coffee**. Put the original EPROM back to get your espresso machine back.
- **The game runs on the real machine. This repackaged copy hasn't been on one yet.** The version in the photos is built into the machine's own firmware, which can't be shared. This copy has been tested in the emulator. It replaces the two things it borrowed from that firmware: the restart and the keypad reading. The display firmware here compiles, and was checked with recorded games on a PC. This trimmed version hasn't been on a real display yet.
- **Known issue:** on the real machine the earlier version sometimes froze for a while and then carried on by itself. The cause hasn't been found, and it may still be here.
- It is written for one board: La Cimbali 445.257.040, with an MC68HC08AZ0 processor and a 27C010 EPROM in a socket. On any other board, pins mean different things. Don't try it.
- While it runs, the heater is held off, and all valve and pump outputs are held at zero and rewritten every half second.

## Build the board program

Needs [SDCC](https://sdcc.sourceforge.net) 4.x and Python 3. On Windows it uses SDCC inside WSL.

```
python dark-roast/board/build.py               # -> board/build/dark_roast.bin (128 KB)
python dark-roast/board/test_dark_roast.py     # a bot plays all seven levels in the emulator; takes many minutes
```

Write the image to an SST39SF010A flash chip (`minipro -p SST39SF010A -w dark_roast.bin`) or a 27C010 EPROM. The flash chip works in the EPROM's socket only if the board ties pin 31 to 5 V. Board 2 does; check yours. The same program is in all four banks, so the DIP switch position doesn't matter.

## Build the display

The display is a 3.2" "Cheap Yellow Display" (LCDWIKI E32R32P, ESP32 with an ST7789 panel). Needs [ESP-IDF](https://docs.espressif.com/projects/esp-idf/) 5.3.

```
cd dark-roast/screen/esp32
idf.py build
idf.py -p /dev/ttyUSB0 flash
```

`idf.py menuconfig`, "Game display", has settings for other panels and pins, and for the look: Freedoom walls and weapon (the default), or art drawn entirely for this game.

### Wiring

| Display | Board |
|---|---|
| UART connector pin 1 (5 V) | 5 V output of the regulator |
| UART connector pin 2 (GND) | ground (middle leg) of the regulator |
| GPIO21 (SPI connector pin 4) | the processor's serial output: pin 4 (DI) of the 8-pin 75176 chip, taken at the chip end of the first `102` resistor beside it |

Also fit a **2k resistor from the GPIO21 wire to ground**. With the board's own 1k resistor it brings the 5 V signal down to about 3.3 V. Without it you can damage the ESP32. Check the voltage with a meter before you connect the display.

![The regulator and the data point on the front of board 2](../docs/images/27_board2_regulator_front.jpg)

![Where to solder on board 2](../docs/images/25_board2_screen_taps.jpg)

![The resistor at the back of the screen](../docs/images/26_screen_resistor.jpg)

## Controls

Three buttons on each side of the screen, left to right:

| | Left of the screen | | | Right of the screen | | |
|---|---|---|---|---|---|---|
| Label | B | ▲ | ◀ | ▶ | ▼ | A |
| Does | nothing | walk | turn | turn | back | fire |

The two buttons to the left of B step sideways. Hold turn left and turn right together for three seconds to start over. Walk into doors to open them.

## Try it without a machine

This records a bot playing in the emulator, then draws the pictures on a PC (Linux or WSL, needs gcc):

```
python dark-roast/board/record_stream.py dark-roast/screen/build/roast.txt 45
cd dark-roast/screen
sh native/build.sh
build/roast build/roast.txt build/frame 4500 8500 30000     # PNG frames at these times in ms
```

`screen/tools/replay_serial.py` plays the same recording into a real display through a 3.3 V USB serial adapter.

## Change the art or the levels

- `board/levels.txt` holds the maps. `board/build.py` turns them into code.
- `screen/tools/make_assets.py` draws the fonts, textures and sprites for both looks. Run it after changing levels.
- `screen/tools/make_freedoom.py freedoom2.wad` makes `assets_fb.c` from Freedoom 0.13.0. You only need it to change that art.
