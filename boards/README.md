# Board maps

Maps of the two La Cimbali M29 Selectron logic boards, traced from photos and scans of my own boards. [The write-up](../README.md#4-tracing-the-boards-from-photos) tells how, and [tools/trace](../tools/trace) has the scripts.

**They are guides, not schematics. Check any connection that matters with a meter.** Traces disappear under chips and coating, so a pin with no connection here means "not traced", not "not connected".

| | Board 1 | Board 2 |
|---|---|---|
| Part number | 445.257.050 (2005) | 445.257.040 (2003) |
| Parts placed | 300 | 317 |
| Connections | 62 nets, mostly the output channels | 630 nets, 117 of them joining two or more pads. The back is nearly complete, the front partial |

Unplug the machine before you measure. Twelve triacs on each board switch mains to the valves, pump and other loads.

![Board 2, traced copper coloured by net: front, and back seen through the board](board2/nets_overview.jpg)

*Board 2: the front, and the back seen through the board. Each colour is one net.*

## Board 2 files

| File | |
|---|---|
| `board2.kicad_pro` | Open this in [KiCad](https://www.kicad.org) 10, then open the PCB. Click a trace to see everything on its net |
| `nets.csv` | Every named pad, its net and its position |
| `processor_pins.md` | The processor's 100 pins and what they do here |
| `front.jpg`, `back.jpg`, `board.json`, `tile_results/` | The photos, settings and traced lines: a complete example for the tracing scripts |

- **Layers:** the photos are on `Photo_Front` and `Photo_Back_xray`, lined up with the traces. `Pad_names` has the names used in `nets.csv`.
- **Trace width shows confidence:** 0.35 mm is high, 0.25 mm medium, 0.15 mm low.
- **Scale:** positions in the CSV and JSON files are about 3.5 % too large. The KiCad file is corrected to the real 166.8 x 123.1 mm.
- **Names:** few small parts have a printed name. In the CSV they are named by kind and position in mm, such as `R102(28.0,95.0).L`. In KiCad they have numbers I assigned.
- **Guesses:** pin 1 of IC12 is under its label, so its numbering is assumed. Many small part values were carried over from board 1, and are marked that way in the part's note.

To rebuild the net list, copy the folder first, because the scripts write a lot of pictures into it:

```
cp -r boards/board2 work
cd tools/trace
python rectify.py ../../work
python tiles.py ../../work
for t in T00 T01 T02 T03 T10 T11 T12 T13 T20 T21 T22 T23; do python draw_traces.py ../../work $t; done
python nets_from_overlays.py ../../work
python qa_traces.py ../../work        # reports 3 crossings in T00: that is one piece of copper, and fine
```

## Board 1 files

| File | |
|---|---|
| `board1.kicad_pro` | The KiCad project: parts placed over the photos, plus a schematic page with every part grouped by function |
| `board1_schematic.pdf` | The same page without KiCad |
| `parts.csv` | Every part, with position and how sure the identification is (`read`, `likely` or `guess`) |
| `nets.csv` | The traced connections, with a confidence for each |

This was the first attempt, and it is much less complete than board 2. The notes on how each block works are educated guesses. Net confidence is `traced` (seen by eye), `auto` (found by software), `near` (a trace stops just short of the pad) or `pattern` (copied from an identical channel).
