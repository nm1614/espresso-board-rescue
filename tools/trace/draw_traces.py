# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw traced copper onto a tile so the tracing can be checked by eye.

Usage:  python draw_traces.py <work folder> <TILE>
        reads tile_results/<TILE>.json

All coordinates are board millimetres (origin top-left of the component side,
x right, y down), the same numbers printed on the tile rulers. The back image is
an x-ray view (mirrored so it lines up with the front), so it uses the same mm.

JSON format:
{
  "tile": "T10",
  "top":    [{"pts": [[x,y],[x,y],...], "conf": "high|med|low", "note": ""}],
  "bottom": [{"pts": [[x,y],...], "conf": "high"}],
  "pours":  [{"layer": "top|bottom", "poly": [[x,y],...], "name": "GND?"}],
  "vias":   [[x,y], ...],                 # plated holes: vias AND through-hole pins
  "pads":   [{"name": "BZ1.1", "xy": [x,y], "layer": "top|bottom|both"}],
  "notes":  ["free text: corrosion, damage, uncertain areas"]
}
Writes  tile_overlays/<TILE>_front_traced.png  (top copper, magenta)
        tile_overlays/<TILE>_back_traced.png   (bottom copper, cyan)
"""
import json
import os
import cv2
import numpy as np
from common import ARGS, D, M, PPM, TILES

COL = {"top": (255, 0, 255), "bottom": (255, 255, 0)}          # BGR: magenta, cyan
CONF_W = {"high": 3, "med": 2, "low": 1}


def px(p, x0, y0):
    return (int(round(M + (p[0] - x0) * PPM)), int(round(M + (p[1] - y0) * PPM)))


def render(tile, data, side):
    x0, x1, y0, y1 = TILES[tile]
    name = "front" if side == "top" else "back_xray"
    img = cv2.imread(os.path.join(D, "tiles", f"{tile}_{name}.png"))
    ov = img.copy()
    for p in data.get("pours", []):
        if p.get("layer") == side:
            poly = np.array([px(q, x0, y0) for q in p["poly"]], np.int32)
            cv2.polylines(ov, [poly], True, COL[side], 2)
            hatch = img.copy()
            cv2.fillPoly(hatch, [poly], COL[side])
            ov = cv2.addWeighted(ov, 0.85, hatch, 0.15, 0)
    for t in data.get(side, []):
        pts = [px(q, x0, y0) for q in t["pts"]]
        w = CONF_W.get(t.get("conf", "high"), 2)
        for a, b in zip(pts, pts[1:]):
            if t.get("conf") == "low":   # dashed for low confidence
                n = max(1, int(np.hypot(b[0] - a[0], b[1] - a[1]) // 10))
                for k in range(0, n, 2):
                    p0 = (a[0] + (b[0] - a[0]) * k // n, a[1] + (b[1] - a[1]) * k // n)
                    p1 = (a[0] + (b[0] - a[0]) * (k + 1) // n, a[1] + (b[1] - a[1]) * (k + 1) // n)
                    cv2.line(ov, p0, p1, COL[side], w, cv2.LINE_AA)
            else:
                cv2.line(ov, a, b, COL[side], w, cv2.LINE_AA)
    for v in data.get("vias", []):
        cv2.circle(ov, px(v, x0, y0), 7, (0, 255, 255), 2, cv2.LINE_AA)
    os.makedirs(os.path.join(D, "tile_overlays"), exist_ok=True)
    # lines-only copy (no pad markers / labels cutting the lines) for nets_from_overlays.py
    cv2.imwrite(os.path.join(D, "tile_overlays", f"{tile}_{name}_lines.png"), ov)
    for p in data.get("pads", []):
        if p.get("layer", "both") in (side, "both"):
            c = px(p["xy"], x0, y0)
            cv2.drawMarker(ov, c, (0, 140, 255), cv2.MARKER_CROSS, 12, 2)
            cv2.putText(ov, p["name"], (c[0] + 6, c[1] - 6), 0, 0.42, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(ov, p["name"], (c[0] + 6, c[1] - 6), 0, 0.42, (0, 200, 255), 1, cv2.LINE_AA)
    os.makedirs(os.path.join(D, "tile_overlays"), exist_ok=True)
    out = os.path.join(D, "tile_overlays", f"{tile}_{name}_traced.png")
    cv2.imwrite(out, ov)
    return out


if __name__ == "__main__":
    tile = ARGS[0]
    path = os.path.join(D, "tile_results", f"{tile}.json")
    data = json.load(open(path, encoding="utf-8"))
    for side in ("top", "bottom"):
        print(render(tile, data, side))
