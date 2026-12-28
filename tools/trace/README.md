# Tracing a circuit board from photos

This turns photos of the two sides of a board into a list of which pins are connected. A person or an AI assistant does the looking. The scripts straighten the photos, draw the result so it can be checked, and work out the connections.

![A tile before and after tracing](../../docs/images/06_board2_tracing_example.jpg)

**Draw first, analyse second.** Software that looks for copper directly in photos merges neighbouring traces wherever the picture is soft. Drawing a line over each trace, checking the drawing against the photo, and then analysing only the drawn lines works much better.

[boards/board2](../../boards/board2) is a complete example: photos, settings, traced lines and the result.

Needs Python 3 with `opencv-python` and `numpy`.

## Steps

1. **Photos.** Take straight-on shots of the front and back, close-ups, and a set with a bright light behind the board.
2. **Work folder.** Put the front and back photos in a folder. Copy `board.example.json` there as `board.json`, and fill in the board size, the pixel positions of the four corners in each photo, and the tile grid. Tiles should overlap by a few millimetres.
3. **Straighten.** `python rectify.py <folder>`. Check `blend_small.jpg`: holes on both sides should coincide. The back is mirrored, as if you looked through the board.
4. **Cut.** `python tiles.py <folder>`. Each tile gets a millimetre ruler.
5. **Trace.** For each tile, write `tile_results/T00.json` (and so on) with the lines, holes and pads in millimetres. The format is at the top of `draw_traces.py`.
6. **Draw and check.** `python draw_traces.py <folder> T00`. Compare the result in `tile_overlays/` with the photo, fix the JSON, and repeat. Two passes were the minimum for me.
7. **Connect.** `python nets_from_overlays.py <folder>` joins the lines, holes and tiles, and writes `nets.csv` and `nets.json`.
8. **Check.** `python qa_traces.py <folder>` finds lines that cross on one layer, and lines so close that they would merge. It also reports pin pairs from `must_not_connect` that ended up joined. `python explain_link.py <folder> "IC1.3" "R5.1"` shows why two pads are connected.

With Claude Code I did step 5 by asking it to go tile by tile and draw over what it sees. See [the prompts](../../docs/claude-prompts.md).

## Limits

Traces disappear under chips and coating, so expect gaps. Treat the map as a guide, and check any connection that matters with a meter.
