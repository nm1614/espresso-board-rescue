# Working with Claude Code: example prompts

This repair took both of us. I had the machine, the meter and the soldering iron, and I decided what to try. Claude Code read the firmware, built the tools and wrote the code. These prompts show how the two fit together, with what came back from each one. They are my own prompts, edited for spelling and clarity, and some are shortened.

## Diagnosing board 2

I had followed the missing heat signal to one processor pin with a meter. This is how I handed that over:

> The pin I highlighted controls a transistor that ultimately modulates the voltage on the low side of the control signal wires to the heating board. In the working state, the low side stays near 0 V. In the failed state, the MCU drops voltage, preventing the transistor from sinking the low side to ground, and the low side is elevated to over 12 V, preventing the heating control circuit from triggering.

Claude Code had already turned the firmware dump into about 9,000 readable instructions. It found the one place where the code writes that pin and listed every condition that turns it off. One was a timer that runs from the clock chip. Two more facts narrowed it down:

> Now the weird part. When this latches in the failed state, restarting the machine doesn't clear it.

> Could it be the old clock chip losing battery?

It was. Claude Code went back to the code and found that it reads the clock at every start and never checks whether the time makes sense. Then it wrote an emulator for the processor and ran the real firmware on my PC. A bad weekday in the clock reproduced the whole fault, including surviving a restart.

## Testing the theory on the machine

The emulator also gave us a test for the real machine. A healthy machine with its level sensor unplugged calls for water after about 4 seconds. One in standby never does. So I tried it:

> The input does not read low water in the failed state. When I manually disconnect the water level sensor in the failed state, the yellow LED on the PCB turns on but the pump does not.

That is just what the emulator predicted for standby. The board saw the missing water and chose not to act on it.

> With the old clock, the board is failed. Pull the old clock out and it works. Put a new clock in and it works!

Three states, with one part changed at a time. This is the test that settled it.

## Using one board to understand the other

> I fixed board 1! There was a broken trace I was able to repair. The hot resistor in board 2 is normal: repaired board 1 heats up in the same spot.

A part that runs hot looks like a fault until you see it run just as hot on a good board.

## Tracing the boards

I had no schematic, only photos. I suggested a method:

> I want you to have another go at tracing the connections and traces on the board. I think you can do it section by section visually, possibly by sending individual sections to a dedicated subagent for visual inspection.

> Don't use image analysis. Try tracing the lines on the image sections directly in a color of your choice, then use image analysis.

Claude Code turned that into a full process. It lined up the front and back photos, cut the board into 12 tiles, and drew over the copper it could see on each one. Then it wrote a program that follows the lines from tile to tile and checks for traces that cross or touch. The result is a map with almost 800 named pads, in [boards](../boards). The scripts are in [tools/trace](../tools/trace).

## Reading the EPROM

The programmer reported a blank chip. I measured the voltages at the pins:

> Pin 1 is 3.3 V, 32 is 5 V, 31 is 3.5 V, 24 is 3 V, 22 is 3.1 V.

Then I put the chip back in the machine:

> Board 2 boots normally with the EPROM.

So the chip was good, and pins 1 and 31 weren't getting the 5 V they get on the board. Claude Code wrote its own reader that drives every pin of the programmer directly, with those two held at 5 V. Two full reads matched byte for byte. It's in [tools/t48](../tools/t48).

## Designing the additions

For the shot timer:

> The espresso board knows when the shots start and stop, so sending a signal to the display at both those points is all that is needed. I don't want to add more wires than needed.

> But do we know whether the board is using that pin for something else?

Claude Code fitted the timers into unused space in the program and tested each version in the emulator before it went on a chip. The timers start and stop with the machine's own shots.

For finding out which button is which, I asked for a test program that only beeps. I pressed every button in the machine, wrote down the codes, and laid out the controls around the screen:

> The screen will be mounted between 3/1 and 1/1, so I want to use 3/3, 3/2, 3/1 and 1/1, 1/2, 1/3 for the main controls. 3/1 should be the left arrow, 1/1 the right. 3/2 is forward, 1/2 is backward, 1/3 is A and 3/3 is B.

Claude Code fitted that layout to the first-person shooter it had written: seven levels running on the machine's 8-bit processor, with display software that draws them in 3D. See [dark-roast](../dark-roast).

For the case:

> CYD_board contains pics of my board with calipers showing the dimensions. I measured the thickest port as well. Design a 3D printable enclosure for this board. I don't want any port access on any side. I do want a large window in the back: I plan to route the wires out the back of the case.

Claude Code read the dials in the photos, identified the exact display, and found the maker's drawing. The two agreed to within 0.2 mm. It designed the case, sliced it and sent it to my printer. The final version was printing about 45 minutes after I asked. See [case](../case).

## What worked

- Say what you measured, with numbers, and keep it apart from what you think it means.
- Ask one exact question at a time, such as what can turn off this pin.
- Look for a test that would prove the theory wrong, and run it on the real machine.
- Suggest a method when you have one in mind.
- Let it build what it needs. A custom chip reader and an emulator solved problems that no ready-made tool did.
