# La Cimbali M29 Selectron no-heat fault fixed by reverse engineering the firmware, and now it plays a DOOM clone

*This is the full story of the repair. The tools, board maps and game that came out of it are in this repository too: see [what's here](#whats-in-this-repository), and read the [safety notes](#safety) before you open a machine.*

## The short version

**My espresso machine now plays a DOOM clone, on a logic board from 2003, with the brew buttons as the controls.**

It started as a repair. I bought two non-working La Cimbali M29 Selectrons and made one working machine out of them, so there are two logic boards in this story. **Board 1** (2005) came with the machine I kept. **Board 2** (2003) came out of the other one, which I use for parts.

With board 2 installed, the machine worked for several years. Then the failures started: it would run for days, then refuse to heat for anywhere from a day to a week, then recover on its own. The cause was a dead battery inside board 2's real-time clock chip. The firmware trusts that clock for its automatic on/off timer. With the clock wrong, it put the machine in standby: no heat, dead buttons, no fill, and no message, because this model has no display.

**If your M29 Selectron does this and its board has a clock chip, unplug the machine, pull the chip out of its socket, and try again.** On board 2's firmware (5348.002, version 3.0.0.0) the machine runs fine with that socket empty.

This may be a very niche problem. Of my two logic boards, only board 2 has a clock chip. Board 1 was built without it, so it can't fail this way. The method should still be useful for other faults.

I was quoted $1,800 for a replacement board. Instead it took eight months, two logic boards and a firmware dump to find a flat battery. After that I had a readable copy of the firmware, so I also added a shot timer screen and the game.

I did the bench work. Claude Code, an AI coding assistant, did the disassembly, the emulator and the programming. Section 12 explains how that worked, because I think it puts this kind of repair within reach of a lot more people. Some of the prompts are in [claude-prompts.md](docs/claude-prompts.md).

## 1. The machine and the symptoms

It's an M29 Selectron, which isn't the same machine as the plain M29. Mine is a two-group electric heat exchanger machine with a 3,500 W element, on an external power timer. The knob has three positions: off, 1 (controls and fill) and 2 (adds heat).

![The machine, before I added the screen](docs/images/01_machine.jpg)

*The machine, before I added the screen.*

**The two logic boards.** I use the same names for them all the way through:

- **Board 1** is from 2005 and came with the machine I kept. It couldn't run the machine when I got it. I had another board that worked, so I swapped that one in, wrote board 1 off and didn't look back.
- **Board 2** is from 2003 and came out of the parts machine. It ran the machine for several years before the random no-heat fault started.

They're nearly the same board, but the differences matter here:

![Board 1 on the left, board 2 on the right](docs/images/02_board1_vs_board2.jpg)

*Board 1 on the left, board 2 on the right. The numbers match the table.*

```
                  BOARD 1                    BOARD 2
Date              2005                       2003
1  Part number    445.257.050                445.257.040
2  Processor      64-pin, holds its own      100-pin, no program
                  program                    memory of its own
3  Firmware       3.0.0.2, locked inside     3.0.0.0, on a socketed
                  the processor              EPROM I could read
4  Clock chip     none, socket is empty      M48T86
5  Fault          broken trace               flat clock chip battery
   Fix            jumper wire                new clock chip
   Buzzer         dead                       works
   Now            repaired spare             in the machine, runs the
                                             screen and game
```

The first failure, on board 2, was in April. The pattern never changed after that:

- Normal beep at power-up, and lights on board 2.
- No heat, all keypad buttons dead, and the fill pump won't start.
- Restarting makes no difference.
- Some days later it works again, with nothing changed.
- It could quit after hours of running, or within minutes of a cold start with nobody near it.

## 2. Following the heat signal

All the readings in this section are from board 2. It has a red LED that follows the pressostat. In a failure that LED was *on*, so the machine knew it wanted heat. The pressostat, the safety thermostat (0 ohms) and the element all checked out.

There is no heating relay on this machine. The element is switched by triacs on a separate heater board (part 484167000). It has four channels, each with an LM317, a red LED and a TLP3063 optocoupler. The click you hear is the pressostat. In a failure I had about 240 V sitting across all three heater triacs, so mains was present and nothing was firing them.

The heater board shows you what it's doing. The small red LEDs light when the logic board tells the elements to heat, and the orange bulbs light when they're idle. In the failure the red LEDs stayed off, even with the logic board's own heat LED on. These lights are on the mains side of the machine, so look but don't touch.

![The heater board](docs/images/24_heater_board_lights.jpg)

*The heater board. While it heats, three of the red LEDs are on. When it's idle, the orange bulbs are on.*

A heater board from the parts machine behaved the same way, which pointed back to the command wires:

```
pressostat closes --> RED wire, 15.7 V --> heater board inputs
                                                 |
                                            BLACK wire
                                                 |
                              transistor on logic board 2 --> ground
                                                 ^
                                      processor pin 76 (heat enable)

                        Working      Failed
Red wire to ground      15.7 V       15.7 V
Black wire to ground     0.8 V       12 V
Processor pin 76         high         0 V
```

Heat needs both sides. The red side worked. I traced the black wire from the heater board back to logic board 2, where it ends at a transistor that switches it to ground. From that transistor I followed the trace to the pin that controls it: pin 76 of the processor. In a failure the processor was holding that pin low, so the transistor stayed off and the black wire never reached ground. Grounding that wire by hand lit the LEDs on the heater board, so everything downstream was good. Don't run a machine that way: it bypasses whatever protection the processor provides.

So the machine wasn't broken in the usual sense. **The processor was deciding not to heat.** I needed to know why, and that one connection told me where to look. Without it, I wouldn't have known where to point Claude Code in the firmware.

![Board 2 (2003, 445.257.040), the one with the random fault](docs/images/03_board2_labelled.jpg)

*Board 2 (2003, 445.257.040), the one with the random fault.*

## 3. Wrong turns

These cost me most of the eight months, so here they are:

- **Water level probe.** I cleaned it, swapped it, and briefly bypassed it with a jumper. The jumper was only a test, and I never ran the machine that way: with the probe bypassed, the board can't tell if the boiler is low on water. None of it helped, and board 2's level input read 5 V (water present) during a failure, so it wasn't that.
- **Moisture.** I found a drop of water on the heater board and a weeping group joint. I resealed the group with new 0155 O-rings, which was worth doing, but the fault came back about a day later.
- **Measuring one wire to ground.** I read 15.7 V on the red wire and decided the command was arriving. Only about 3.7 V was actually across the input. Measure across the two wires.
- **Swapping in board 1.** It showed the same symptoms as board 2, so I concluded the cause was off the board. Board 1 had its own, different fault (section 8).

**How the level sensor works.** The board sends a small AC signal to a metal probe in the boiler. It uses AC because a steady DC current would polarize the probe: charge builds up where the metal meets the water, adds resistance of its own and throws off the reading. When the water is high enough to touch the probe, the signal is sunk to ground through the water and the boiler wall. When the level drops, the probe hangs in steam, nothing sinks the signal, and it stays on the line. A circuit on the board detects whether the AC signal is there and turns that into a simple high or low on one of the processor's pins. If the reading says low, the board fills the boiler.

That is also why a DC ohmmeter can't test a probe in water: plain and salted boiler water both read hundreds of kilohms to a megohm on mine.

![Board 1's water level probe signal on a handheld scope: a square wave of about 0.66 kHz](docs/images/04_board1_probe_scope.jpg)

*Board 1's water level probe signal on a handheld scope: a square wave of about 0.66 kHz.*

## 4. Tracing the boards from photos

I had no schematic, so I needed my own map of what connects to what. I did it by dumping my photos into a folder and handing them to Claude Code. I started with board 1, and this was my opening request:

*"The board_pics folder contains pics of my espresso machine computer board. Use the pictures to map the entire board in an open source electronics library. Use the pictures of the front and the back of the board to identify how the traces match up. Use the close up pics to identify and label the components."*

**The photos.** I took straight-on shots of the front and back, close-ups of every area, and a set with the board backlit. For those, put a bright light behind the board in a dark room. The fiberglass glows and the copper blocks the light, so the traces on both sides show up as dark shapes, even where the coating or glare hides them in a normal photo. You can also do this by eye. It's how I followed board 2's heat-enable trace to the processor.

![Board 1, backlit](docs/images/05_board1_backlit.jpg)

*Board 1, backlit. Front on the left, back on the right.*

**The method.** Tracing took a few attempts on board 1. This is what worked on board 2:

1. Straighten the front and back photos onto the same millimeter grid. Mirror the back, as if you were looking through the board, so the holes line up with the front.
2. Identify the parts from the close-ups and place them in KiCad, a free circuit board design program, on top of the photos.
3. Cut the board into 12 overlapping tiles.
4. For each tile, Claude Code looks at the photo and draws over every trace it can see: magenta for the front, cyan for the back, yellow for the holes that join them. Then it compares the drawing with the photo and corrects it.
5. A small program follows the colored lines, joins the tiles together and lists which pins are connected.

Drawing first is what makes this work. If software looks for copper straight in the photos, neighboring traces merge into one blob wherever the picture is soft.

![One tile from the back of board 2, before and after tracing](docs/images/06_board2_tracing_example.jpg)

*One tile from the back of board 2, before and after tracing. Cyan lines are traces and yellow circles are holes.*

The result is a [file of board 2](boards) where you can click a trace and see everything on it. It showed, for example, that the DIP switch is wired to the firmware chip's address lines. It isn't perfect. The back came out nearly complete, but the front is partial because traces disappear under chips and coating. Treat a map like this as a guide, and check any connection that matters with a meter.

## 5. Dumping board 2's firmware

Board 2 has a Motorola 68HC08AZ processor with no program memory of its own. The whole program sits in a socketed 27C010 EPROM, so it can be read. Board 1's program is locked inside its processor, so everything from here to section 7 is about board 2.

![Board 2's firmware EPROM](docs/images/07_board2_firmware_eprom.jpg)

*Board 2's firmware EPROM. The label covers the erase window, so leave it on.*

I used an XGecu T48 programmer. Its normal 27C010 read returned all FF, as if the chip were blank, even though the chip ran the machine. The programmer, the USB port, the pin mapping and the power at the chip all tested good. What worked was a small custom reader ([tools/t48/eprom_bb.c](tools/t48/eprom_bb.c)) that held VPP (pin 1) and PGM (pin 31) at 5 V, the way board 2 wires them, and read slowly. Two full reads matched byte for byte.

![Board 2's original EPROM in the T48 programmer](docs/images/08_board2_eprom_in_programmer.jpg)

*Board 2's original EPROM in the T48 programmer.*

If your programmer says one of these chips is blank, don't believe it straight away, and don't erase anything.

The chip holds four 32 KB banks: a small second program that looks like a service tool, and three nearly identical copies of the main firmware. The firmware is Cimbali's, so neither the dump nor anything taken from it is in this repository.

## 6. What the code said

With the program on my PC, Claude Code disassembled it into readable instructions. Pin 76 is written in exactly one place. For the heater to be enabled:

1. the machine must not be in timer standby, and
2. the water level must not have been low for too long.

There is also an inactivity cut-off, but it's disabled in this firmware.

![The processor, with the heat-enable pin marked](docs/images/09_board2_processor_pin76.jpg)

*The processor, with the heat-enable pin marked.*

The level input had already tested good, which left standby. Standby is decided by an automatic on/off schedule with a weekly closing day. The schedule reads the hour, minute and weekday from an ST M48T86 clock chip, and the code never checks whether those values make sense. The boot code does check the chip's low-battery flag, but only to raise a warning, probably on a display I don't have.

That fits all the symptoms:

- **Restarting doesn't help** because the same bad clock is read again at every start.
- **Buttons and pump are dead** because that's what standby is.
- **It beeps** because the processor is running normally.
- **It recovers by itself** once the clock reads a time or day the schedule accepts.

To test this without risking board 2, Claude Code wrote an emulator for the processor ([tools/hc08emu](tools/hc08emu)) and ran the real firmware on my PC. A bad weekday in the clock reproduced the whole pattern, including surviving a restart. It also suggested a check on the real machine: with the level probe unplugged, a healthy machine calls for water after about 4 seconds, and one in standby never does. In the failed state, board 2 lit its low-water LED and the pump never started.

## 7. The fix for board 2

The M48T86 has a lithium cell sealed inside the package. Board 2's is from around 2003, and the chip itself reported its battery as flat. I tested it in the machine during a failure:

```
Old clock chip fitted    failed
Socket empty             works
New clock chip fitted    works
```

![Board 2's original clock chip](docs/images/10_board2_clock_chip.jpg)

*Board 2's original clock chip. "Contains lithium cell" is the clue.*

![A DS12887+ replacement in board 2's clock socket](docs/images/11_board2_new_clock_chip.jpg)

*A DS12887+ replacement in board 2's clock socket. The firmware EPROM is at lower right.*

Notes if you're replacing one:

- The M48T86 is a 24-pin part in the DS12887 / DS12C887 family.
- **Check the battery on whatever you buy.** The first replacement I bought was also flat.
- New chips usually ship with the clock stopped, and this firmware doesn't reliably start it. I set mine on the programmer first: oscillator on (register A = 20 hex), 24-hour BCD mode (register B = 02 hex), then time and weekday.
- The chip also stores the drink counters, so those go with it.
- If you can't set a chip, leave the socket empty. The firmware sees that there's no clock and skips the timer. You lose the counters and auto on/off.

The machine has worked well since the new chip went in on December 22, and it now runs on either board. I keep board 2 in it because that's the one with the custom firmware for the screen.

One caveat: I can't fully explain each failure and recovery. When I read the old chip on the programmer, its clock was stopped and held nonsense. In the emulator, those values cause standby only if an on/off schedule is stored in board 2's settings. I suspect one is, left over from the parts machine's previous life, but I haven't read that memory.

## 8. Board 1 and its broken trace

Board 1 had never worked for me, and I'd left it alone since swapping in board 2. Its LEDs lit up and nothing else happened. In the machine that looked just like board 2's intermittent failure, which is why it misled me.

I found this one myself, with a thermal camera and a multimeter. The thermal images of board 2, while it was working, showed a small surface-mount resistor (marked 750R) near the buzzer glowing brightly, with about 9 V across it. It looked like a fault, so I removed it and measured it. It was fine, and I soldered it back on.

![The same spot in three thermal images](docs/images/12_thermal_both_boards.jpg)

*The same spot in three thermal images. Left: board 2, working, with the 750R resistor and the traces around it glowing. Middle: board 1 before the repair, with that resistor cold. Right: board 1 after the repair, hot like board 2, with the new jumper wire showing as a bright arc. The other warm spot is just the 8-pin serial chip.*

Then I put board 1 in the machine and checked the same resistor with the meter. It had no voltage at all. From there:

1. I traced the line back from the resistor to its 15 V source, the transistor with the heatsink in the corner of board 1.
2. I narrowed it down to the broken part of the trace, between the small capacitor beside connector Y8 and the 2-pin jumper next to it.
3. I soldered a jumper wire from the source straight to the resistor, bypassing the broken trace.

That brought board 1 back, and now its resistor heats up in the same spot as on board 2. The heat was normal all along. The hot resistor wasn't the fault, but it showed me where to measure.

![Board 1](docs/images/13_board1_broken_trace.jpg)

*Board 1. The broken trace is inside the red circle.*

![Board 1 with the red jumper wire in place, running in the machine](docs/images/14_board1_jumper_wire.jpg)

*Board 1 with the red jumper wire in place, running in the machine.*

Board 1's buzzer still doesn't work, but the board runs.

Board 1 has no clock chip. The 24-pin socket is there, but it's empty, so the fault in section 7 can't happen on it. It also keeps its program inside a locked processor, so I can't dump it.

## 9. Quick checks if you have the same symptoms

There is mains on the heater board and on the output side of the logic board, so unplug the machine before moving chips or connectors.

1. **Beep at power-up?** A beep means the firmware is running. Silence doesn't prove much: my board 1 works with a dead buzzer.
2. **Heat LED on with the knob at 2 and the boiler cold?** If not, look at the pressostat side.
3. **Look at the lights on the heater board.** Red LEDs on means it's being told to heat. Orange bulbs on means it's idle. Heat LED on, boiler cold and orange bulbs on means the command isn't getting through.
4. **Black heater command wire to ground.** About 0.8 V means the logic board is asking for heat, so look at the heater board and element. About 12 V means the logic board is refusing.
5. **If it's refusing, look for a clock chip:** a large 24-pin black block, marked M48T86 on my board 2. If there is one, pull it and restart. If the heat comes back, you've found it. If the socket is empty, like on my board 1, your problem is something else.

I've only tested this on board 2, 445.257.040 with firmware 3.0.0.0. I'd like to hear from anyone with another version.

## 10. Adding a screen

The modified firmware described in this section contains Cimbali's code, so it isn't in this repository. The case is in [case/](case), and the game has been rewritten to run on its own (section 11).

With board 2's firmware readable, the next step was hard to resist. Each copy of the main program has about 11 KB of unused space, and board 2's processor has a serial port that nothing in my machine uses.

The original EPROM is safely put away. The modified code runs from an SST39SF010A flash chip, which works in the EPROM's place because board 2 ties pin 31 to 5 V (check yours). My flash chip came in a small square package, and the ready-made adapter I had was too narrow for board 2's socket. So I built my own, and it's booger-soldered, but it works. The new code sits in the empty space, and only a handful of bytes in the original program changed so that it calls the additions.

![My booger-soldered adapter in board 2's EPROM socket, with the new flash chip on top](docs/images/15_board2_flash_adapter.jpg)

*My booger-soldered adapter in board 2's EPROM socket, with the new flash chip on top. The black block to its left is the new clock chip.*

The display is a 3.2" ESP32 "Cheap Yellow Display" (LCDWIKI E32R32P). It only listens, and it shows:

- **Shot timers** for both groups, started and stopped by the machine itself.
- **Hot water time.**
- **Steam wand temperature** and its automatic stop point.

The wand part may interest other TurboSteam owners. The firmware already supports stopping the steam at a set milk temperature, but the factory default is "never", and the menu that changes it needs a display my machine never had. The modified firmware adds a page to set it. The page opens and runs on the machine, but I haven't yet confirmed the auto-stop with real milk.

![On the machine, running on board 2: a finished 38-second shot, and steaming milk](docs/images/16_screen_on_machine.jpg)

*On the machine, running on board 2: a finished 38-second shot, and steaming milk.*

**The wiring is three wires and one resistor.** All of it comes from board 2:

- **Data:** the chip end of the first `102` resistor beside the 8-pin serial chip, to GPIO21 on the screen (SPI connector, pin 4).
- **5 V:** the output leg of the 5 V regulator, to the screen's UART connector, pin 1.
- **Ground:** the middle leg of the regulator, to the UART connector, pin 2.

The regulator is the three-legged part, shaped like a power transistor, bolted into the brown heatsink in the top left corner of board 2. The heatsink crowds its legs on the front, so the photo of the back shows the same three joints. Its other leg is the input, at about 15 V, so check with a meter before you connect a screen. The resistor is 2k, from GPIO21 to ground. Board 2 sends a 5 V signal, and the ESP32's pins only take 3.3 V. Together with the 1k resistor already on board 2, it brings the signal down to about 3.3 V. It goes at the screen end, inside heat-shrink. I also put a plug in the cable so the screen comes off easily.

![Where the screen connects on the front of board 2](docs/images/27_board2_regulator_front.jpg)

*Where the screen connects on the front of board 2, and a closer look at the 5 V regulator. The third leg is mostly hidden by the heatsink.*

![Where I soldered to board 2](docs/images/25_board2_screen_taps.jpg)

*Where I soldered to board 2. The first 102 resistor is printed upside down, so it reads 201.*

![The back of the screen](docs/images/26_screen_resistor.jpg)

*The back of the screen. The 2k resistor is inside the black sleeve, from the data pin to ground.*

**Claude Code designed the case and ran the 3D printer too.** I photographed the bare display board with calipers on it, gave Claude Code the photos, and told it the largest size I wanted. It read the dials, identified the exact board, and found the maker's drawing, which agreed with my calipers to within 0.2 mm. Then it wrote the case as an OpenSCAD design and checked it against the maker's 3D model for collisions.

![Some of the caliper photos it worked from: length, width, thickness and a mounting hole](docs/images/18_case_calipers.jpg)

*Some of the caliper photos it worked from: length, width, thickness and a mounting hole.*

![The case it designed: assembled, and the two parts](docs/images/19_case_parts.png)

*The case it designed: assembled, and the two parts.*

It sliced the files, sent them to my printer over the network and started the print when I said go. I stopped the first try because the first layer had raised blobs. Claude Code can't see the printer, so I sent photos. It traced the blobs to tiny loose pieces inside two engraved letters, removed the letters, slowed the first layer and printed it again. That one came out perfect. The final version was printing about 45 minutes after I first asked for a case.

It's PETG, 69 x 101 x 17 mm, held together with four M3 screws, and takes about an hour to print.

## 11. DOOM!!!

**DARK ROAST** is a DOOM-style first-person shooter with seven levels of angry coffee beans, mugs and portafilters. It contains no DOOM code: the game was written from scratch for this processor, and the level art comes from Freedoom, a free art project for DOOM-compatible games.

On my machine, holding one button while switching on starts it instead of making coffee. The game runs on board 2's own 8-bit processor, with the brew buttons as the controls. The ESP32 only draws the picture. During a game the heater is held off and every valve and pump output is held at zero.

**The version in this repository is different:** a stand-alone program for its own chip, with none of Cimbali's code. With that chip in the socket, the machine is a game console and makes no coffee until its own EPROM is back in. The game itself runs on my machine. This repackaged copy has been tested in the emulator, but not yet on a real board. See [dark-roast/](dark-roast).

![DARK ROAST running on board 2, in the machine](docs/images/21_game_on_machine.jpg)

*DARK ROAST running on board 2, in the machine.*

![DARK ROAST as the screen draws it (PC renders)](docs/images/22_dark_roast.png)

*DARK ROAST as the screen draws it (PC renders).*

The bugs that only showed up on the real machine:

- The first button test saw no buttons at all, because the keypad scanner needs a 1 kHz signal that the test left out.
- The ESP32 boots more slowly than the espresso machine and missed the start of the game.
- It reset itself on the first button press because some maps sat at addresses the processor hides behind its internal ROM.

## 12. What Claude Code did, and what I did

Claude Code is an AI assistant that runs on your own computer. You describe what you want in plain English. It reads your files and photos, writes programs, runs them, looks at the result and tries again. Here it also worked the hardware on my desk: the chip programmer, the ESP32 screen and the 3D printer.

![Claude Code during the firmware read](docs/images/23_claude_code_terminal.jpg)

*Claude Code during the firmware read. I had just decided to call it Jeeves, and it obliged.*

Before that I had spent months using ordinary Claude chats to keep a diagnostic log and plan tests. Once Claude Code could work on the board photos and firmware directly, things moved fast:

```
Dec 14   Board 1 photos handed over for tracing
Dec 16   Broken trace found, board 1 repaired
Dec 18   Board 2's EPROM dumped and disassembled, clock chip suspected
Dec 19   Emulator running the real firmware
Dec 22   New clock chip arrives, board 2 fixed
Dec 24   Buttons mapped, case designed and printed
Dec 25   Shot timer and game running on board 2
```

**Claude Code:**

- turned my folder of photos into a component and trace map (section 4);
- wrote the custom EPROM reader when the normal read failed;
- disassembled about 9,000 instructions and explained in plain language what controls the heater pin;
- wrote the emulator, and tested the modified firmware on it before each version went on a chip;
- wrote the shot timer, the game and the screen software;
- designed the case from my caliper photos and ran the 3D printer.

**Me:**

- every measurement, thermal image, solder joint and chip swap;
- tracing the heat-enable wire back to board 2's processor pin;
- finding board 1's broken trace with a multimeter and repairing it;
- building the chip adapter, wiring the screen and testing on the real machine;
- deciding what to try next, and what to build.

The key moment shows how the two fit together. I had traced the heater board's black control wire to its transistor, and from there to pin 76, so I could ask one exact question: what in the code can pull this pin low? Claude Code listed the conditions, including the clock-driven timer. I said that a restart never cleared the fault, and asked if the old clock chip could be losing its battery. It went back to the code and found that the clock is read at every start with no sanity check. I couldn't have read the code myself, and the code alone didn't say the battery was dead.

If you want to try this on your own machine:

- Take sharp, straight-on photos of both sides of the board, backlit shots, and close-ups of the chip markings. Put them in a folder and ask.
- Keep a written log, and separate what you measured from what you assumed.
- Ask what test would prove the current theory wrong, then do that test on the real machine.
- Never experiment on your only copy. Dump the chip, put the original away and work on a second one.

## What I'd tell myself in April

- Find out early whether the controller is failing to act or *deciding* not to. One voltage reading on the enable line would have saved months.
- A spare part only proves something if you've seen it work.
- If you have two similar boards, compare them. A thermal camera shows you where to look, and a meter tells you what's wrong.
- Any board from this era with a clock module has a 20-year-old battery in it. Look for "contains lithium cell" on the chip.
- If your program is in an EPROM, back it up now. It's a lot cheaper than $1,800.

---

## What's in this repository

| Folder | What it is |
|---|---|
| [docs/claude-prompts.md](docs/claude-prompts.md) | How I worked with Claude Code: example prompts, and what each one led to |
| [boards/](boards) | Maps of both logic boards, traced from photos: KiCad files, parts and connections |
| [tools/t48/](tools/t48) | Chip tools for the XGecu T48 programmer: an EPROM reader for chips the normal read calls blank, and a reader/setter for DS12887-type clock chips |
| [tools/trace/](tools/trace) | Tracing a circuit board from photos, and listing what connects to what |
| [tools/](tools) | A Motorola 68HC08 emulator and disassembler |
| [dark-roast/](dark-roast) | The game: board program, ESP32 display firmware, tests |
| [case/](case) | 3D-printable case for the 3.2" "Cheap Yellow Display" |

### What's not here

- **The machine's firmware**, or anything taken from it: no dump, no disassembly, no modified version. It belongs to its maker. Please don't post it in issues either.
- **The shot timer and steam wand pages** from section 10. They are changes to that firmware.

### Safety

- There is mains voltage inside these machines, on the heater board and on parts of the logic board. Unplug the machine before you touch chips or connectors.
- An espresso machine is a pressure vessel with a heater, and its firmware is part of what keeps it safe. Don't run changed firmware on a machine that is making coffee unless you understand what you changed.
- Keep your original chip safe, and work on a copy.
- Everything here comes without any warranty. You use it at your own risk.

### Licences

| What | Licence |
|---|---|
| Code, case design and STL files | [GPL-3.0-or-later](LICENSE) |
| This report, the prompts and photos in `docs/`, and the maps in `boards/` | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Walls, floors, weapon, status bar and some items in `dark-roast/screen/core/assets_fb.c`, and in the game pictures | From [Freedoom](https://freedoom.github.io), [BSD licence](LICENSES/Freedoom.txt) |
| Letter shapes in `dark-roast/screen/core/assets.c` | From the DejaVu fonts, [licence](LICENSES/DejaVu.txt) |

The T48 tools link to [minipro](https://gitlab.com/DavidGriffith/minipro) (GPL-3.0-or-later), which you download separately.

### Thanks

This project also relies on these, though none of their code is copied here: [minipro](https://gitlab.com/DavidGriffith/minipro) for talking to the T48, [SDCC](https://sdcc.sourceforge.net) for compiling the game, Espressif's [ESP-IDF](https://github.com/espressif/esp-idf) for the display, [OpenSCAD](https://openscad.org) for the case, [Capstone](https://www.capstone-engine.org) for disassembly, and NumPy, OpenCV and Pillow for the image work. The board maps are made in [KiCad](https://www.kicad.org) with parts from its [libraries](https://www.kicad.org/libraries/license/), and LCDWIKI's drawings made the case fit.

Copyright (C) 2026 the espresso-board-rescue authors. Most of the code was written by Claude Code, directed and tested by the machine's owner.

This is an independent hobby project. It is not affiliated with or endorsed by La Cimbali, id Software, the Freedoom project, XGecu or Anthropic. Product names belong to their owners and are used only to say what the project is about.
