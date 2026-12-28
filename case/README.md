# Case for the 3.2" Cheap Yellow Display

For the LCDWIKI **E32R32P** (ESP32-32E, ST7789). Other "Cheap Yellow Displays" have other dimensions, so measure yours. It has closed sides, and one large window in the back for the wires.

![The case](../docs/images/19_case_parts.png)

| File | |
|---|---|
| `cyd_case.scad` | The design. Every dimension is a named setting at the top |
| `cyd_front.stl`, `cyd_back.stl` | The two parts, lying the right way up to print |
| `cyd_both.stl` | Both side by side, for one print. Rebuild with `python make_plate.py` (needs numpy) |

- **Size:** 69 x 101 x 17 mm.
- **Print:** about an hour and 29 g of PETG, with no supports and no brim.
- **Screws:** four M3 x 8 or M3 x 10, straight into the plastic.
- **Assembly:** plug the wires into the board first, because there is no room once it is in the case. Lay the front face down and put the board in glass down. Feed the wires through the back window, then fit the back and tighten the screws until snug.
- **Buttons:** a pen tip reaches the two board buttons through the small holes. Seen from the back with that end down, RESET is on the left and BOOT on the right.
- **USB:** a plug doesn't fit inside. Power the board from its UART connector (pin 1 is 5 V, pin 2 is ground; check with a meter), or set `gap_usb = 12` for a longer case with room for a right-angle plug.
