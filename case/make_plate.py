# SPDX-License-Identifier: GPL-3.0-or-later
"""Put both printed parts side by side in cyd_both.stl, for one print.

    python make_plate.py
"""
import os
import numpy as np
from stl import triangles

GAP = 10   # mm between the parts
here = os.path.dirname(os.path.abspath(__file__))
x, out = 0.0, []
for name in ("cyd_front.stl", "cyd_back.stl"):
    t = triangles(os.path.join(here, name)).astype(float).reshape(-1, 3)
    lo, hi = t.min(0), t.max(0)
    out.append(t - lo + [x, 0, 0])                # both sit on the bed (z = 0)
    print(name, "size", np.round(hi - lo, 2), "at x", round(x, 2))
    x += hi[0] - lo[0] + GAP
t = np.concatenate(out).reshape(-1, 9).astype("<f4")
rec = np.zeros(len(t), np.dtype([("f", "<f4", 12), ("a", "<u2")]))
rec["f"][:, 3:] = t
v = t.reshape(-1, 3, 3); n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
rec["f"][:, :3] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
open(os.path.join(here, "cyd_both.stl"), "wb").write(bytes(80) + len(t).to_bytes(4, "little") + rec.tobytes())
