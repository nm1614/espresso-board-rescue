# SPDX-License-Identifier: GPL-3.0-or-later
"""Sanity checks on the traced tiles.

1. Same-layer X-crossings: two traced lines on one copper layer that cross in the
   middle of both (not a T-junction where one ends on the other). Real copper on
   one layer never crosses, so each one is a tracing error that merges two nets.
2. Nets that contain pins that must never be joined (must_not_connect in board.json).

Usage: python qa_traces.py <work folder>   (after nets_from_overlays.py)
"""
import json, os, glob, itertools
import numpy as np
from common import CFG, D

END_TOL = 0.35   # mm: a crossing this close to either line's end counts as a junction


def seg_x(p1, p2, q1, q2):
    p1, p2, q1, q2 = map(np.asarray, (p1, p2, q1, q2))
    r, s = p2 - p1, q2 - q1
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9: return None
    t = ((q1 - p1)[0] * s[1] - (q1 - p1)[1] * s[0]) / den
    u = ((q1 - p1)[0] * r[1] - (q1 - p1)[1] * r[0]) / den
    if 0 < t < 1 and 0 < u < 1: return p1 + t * r
    return None


rows = []
for f in sorted(glob.glob(os.path.join(D, "tile_results", "T*.json"))):
    t = os.path.basename(f)[:3]
    data = json.load(open(f, encoding="utf-8"))
    for layer in ("top", "bottom"):
        tr = data.get(layer, [])
        for (i, a), (j, b) in itertools.combinations(enumerate(tr), 2):
            ends = [np.asarray(a["pts"][0]), np.asarray(a["pts"][-1]),
                    np.asarray(b["pts"][0]), np.asarray(b["pts"][-1])]
            for p1, p2 in zip(a["pts"], a["pts"][1:]):
                for q1, q2 in zip(b["pts"], b["pts"][1:]):
                    x = seg_x(p1, p2, q1, q2)
                    if x is None: continue
                    if min(np.hypot(*(x - e)) for e in ends) < END_TOL: continue
                    rows.append((t, layer, i, j, round(float(x[0]), 2), round(float(x[1]), 2)))
def pt_seg(p, a, b):
    p, a, b = map(np.asarray, (p, a, b)); ab = b - a
    t = np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-12), 0, 1)
    return float(np.linalg.norm(p - (a + t * ab)))
near = []
for f in sorted(glob.glob(os.path.join(D, "tile_results", "T*.json"))):
    t = os.path.basename(f)[:3]
    data = json.load(open(f, encoding="utf-8"))
    for layer in ("top", "bottom"):
        tr = data.get(layer, [])
        for (i, a), (j, b) in itertools.combinations(enumerate(tr), 2):
            ea = [a["pts"][0], a["pts"][-1]]; eb = [b["pts"][0], b["pts"][-1]]
            # skip pairs that legitimately join (an end of one on the other)
            if min(pt_seg(e, p1, p2) for e in ea for p1, p2 in zip(b["pts"], b["pts"][1:])) < 0.3: continue
            if min(pt_seg(e, p1, p2) for e in eb for p1, p2 in zip(a["pts"], a["pts"][1:])) < 0.3: continue
            dmin = min(pt_seg(q, p1, p2) for q in a["pts"] for p1, p2 in zip(b["pts"], b["pts"][1:]))
            dmin = min(dmin, min(pt_seg(q, p1, p2) for q in b["pts"] for p1, p2 in zip(a["pts"], a["pts"][1:])))
            if dmin < 0.2: near.append((t, layer, i, j, round(dmin, 2)))
print(f"{len(near)} near-misses (<0.2 mm, would merge two nets):")
for r in near: print("  ", *r)
print(f"{len(rows)} same-layer crossings (tile, layer, trace#, trace#, x, y):")
for r in rows: print("  ", *r)

nets = json.load(open(os.path.join(D, "nets.json"), encoding="utf-8"))["nets"]
FORBIDDEN = CFG.get("must_not_connect", [])
for e in nets:
    s = set(e["pads"])
    for a, b in FORBIDDEN:
        if a in s and b in s:
            print(f"SHORT in {e['net']}: {a} + {b} -> {e['pads']}")
