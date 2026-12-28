# SPDX-License-Identifier: GPL-3.0-or-later
"""Image analysis of the traced overlays -> list of nets.

Per tile: the magenta (top) and cyan (bottom) pixels of the traced overlays are
labelled into connected pieces of copper; yellow via rings join the two layers.
Pour outlines are erased from the masks: copper fills are NOT used to join nets
(the tracers drew them without clearances), they are only reported as
membership ("pad sits inside pour X").
Across tiles, pieces are joined when (a) the same via ring appears in both tiles
or (b) the two tracers' versions of a line run together for >= 1.5 mm in the
overlap strip.

Usage: python nets_from_overlays.py <work folder>   (after draw_traces.py on every tile)
Outputs: nets.json, nets.csv, nets_top.png, nets_bottom.png, nets_overview.jpg
"""
import cv2, json, os, colorsys, csv
import numpy as np
from common import D, H, M, PPM, TILES, W

COL = {"top": (255, 0, 255), "bottom": (255, 255, 0)}
IMG = {"top": "front", "bottom": "back_xray"}


def cmask(img, bgr, tol):
    return (np.abs(img.astype(int) - np.array(bgr)).sum(axis=2) < tol).astype(np.uint8)


def tpx(p, x0, y0):
    return (int(round(M + (p[0] - x0) * PPM)), int(round(M + (p[1] - y0) * PPM)))


parent = {}
def find(a):
    parent.setdefault(a, a)
    while parent[a] != a:
        parent[a] = parent[parent[a]]; a = parent[a]
    return a
LINKS = []
def union(a, b, why="via"):
    LINKS.append([list(a), list(b), why])
    a, b = find(a), find(b)
    if a != b: parent[b] = a


T = {}   # per-tile data
for t, (x0, x1, y0, y1) in TILES.items():
    fj = os.path.join(D, "tile_results", f"{t}.json")
    if not (os.path.exists(fj) and all(os.path.exists(os.path.join(D, "tile_overlays", f"{t}_{v}_lines.png")) for v in IMG.values())):
        print("skipping (not traced yet):", t); continue
    data = json.load(open(fj, encoding="utf-8"))
    lab, ov = {}, {}
    for side in ("top", "bottom"):
        img = cv2.imread(os.path.join(D, "tile_overlays", f"{t}_{IMG[side]}_lines.png"))
        ov[side] = img
        m = cmask(img, COL[side], 60)
        for p in data.get("pours", []):            # erase pour outlines
            if p.get("layer") == side:
                poly = np.array([tpx(q, x0, y0) for q in p["poly"]], np.int32)
                cv2.polylines(m, [poly], True, 0, 5)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        lab[side] = m
    # via rings (drawn on both overlays) -> discs
    vias = []
    ring = cmask(ov["bottom"], (0, 255, 255), 90) | cmask(ov["top"], (0, 255, 255), 90)
    n, _, st, cen = cv2.connectedComponentsWithStats(ring)
    for k in range(1, n):
        if 8 <= st[k, 2] <= 30 and 8 <= st[k, 3] <= 30:
            vias.append((int(cen[k][0]), int(cen[k][1])))
    for side in ("top", "bottom"):
        for c in vias:
            cv2.circle(lab[side], c, 9, 1, -1)
        _, lab[side] = cv2.connectedComponents(lab[side], connectivity=8)
    for c in vias:                                 # join layers at each via
        a, b = lab["top"][c[1], c[0]], lab["bottom"][c[1], c[0]]
        if a and b: union((t, "top", int(a)), (t, "bottom", int(b)))
    T[t] = {"data": data, "lab": lab, "vias": vias, "x0": x0, "y0": y0, "x1": x1, "y1": y1}


def board_xy(t, c):
    return (T[t]["x0"] + (c[0] - M) / PPM, T[t]["y0"] + (c[1] - M) / PPM)


names = list(T)
for ai, a in enumerate(names):
    for b in names[ai + 1:]:
        A, B = T[a], T[b]
        ox0, ox1 = max(A["x0"], B["x0"]), min(A["x1"], B["x1"])
        oy0, oy1 = max(A["y0"], B["y0"]), min(A["y1"], B["y1"])
        if ox0 >= ox1 or oy0 >= oy1: continue
        # (a) shared vias
        bv = [board_xy(b, c) for c in B["vias"]]
        for c in A["vias"]:
            p = board_xy(a, c)
            if not (ox0 <= p[0] <= ox1 and oy0 <= p[1] <= oy1): continue
            dists = [np.hypot(p[0] - q[0], p[1] - q[1]) for q in bv]
            if dists and min(dists) < 0.6:
                cb = B["vias"][int(np.argmin(dists))]
                for side in ("top", "bottom"):
                    la, lb = A["lab"][side][c[1], c[0]], B["lab"][side][cb[1], cb[0]]
                    if la and lb: union((a, side, int(la)), (b, side, int(lb)), f"shared via {board_xy(a, c)}")
        # (b) lines running together in the overlap strip
        def crop(X, t):
            xs = slice(int(M + (ox0 - X["x0"]) * PPM), int(M + (ox1 - X["x0"]) * PPM))
            ys = slice(int(M + (oy0 - X["y0"]) * PPM), int(M + (oy1 - X["y0"]) * PPM))
            return {s: X["lab"][s][ys, xs] for s in ("top", "bottom")}
        ca, cb = crop(A, a), crop(B, b)
        for side in ("top", "bottom"):
            la, lb = ca[side], cb[side]
            h, w = min(la.shape[0], lb.shape[0]), min(la.shape[1], lb.shape[1])
            la, lb = la[:h, :w], lb[:h, :w]
            for k in np.unique(la):
                if not k: continue
                band = cv2.dilate((la == k).astype(np.uint8), np.ones((17, 17), np.uint8))
                hits = lb[(band > 0) & (lb > 0)]
                if hits.size == 0: continue
                vals, cnt = np.unique(hits, return_counts=True)
                best = int(np.argmax(cnt))
                if cnt[best] >= 36:   # ~1.5 mm of 3-px line
                    union((a, side, int(k)), (b, side, int(vals[best])), f"seam overlap {int(cnt[best])}px")


def pour_of(t, xy, layer):
    out = []
    for p in T[t]["data"].get("pours", []):
        if layer not in ("both", p.get("layer")): continue
        poly = np.array(p["poly"], np.float32)
        if cv2.pointPolygonTest(poly, (float(xy[0]), float(xy[1])), False) >= 0:
            out.append(p.get("name") or f"{t}:{p.get('layer')}-pour")
    return out


nets, pad_rows = {}, []
for t, X in T.items():
    for p in X["data"].get("pads", []):
        c = tpx(p["xy"], X["x0"], X["y0"])
        best = None
        for side in ("top", "bottom"):
            if p.get("layer", "both") not in ("both", side): continue
            L = X["lab"][side]
            r = 12
            win = L[max(0, c[1] - r):c[1] + r + 1, max(0, c[0] - r):c[0] + r + 1]
            ys, xs = np.nonzero(win)
            if len(ys) == 0: continue
            d = np.hypot(ys - min(r, c[1]), xs - min(r, c[0]))
            k = int(np.argmin(d))
            if best is None or d[k] < best[0]:
                best = (d[k], (t, side, int(win[ys[k], xs[k]])))
        pours = pour_of(t, p["xy"], p.get("layer", "both"))
        root = find(best[1]) if best else None
        pad_rows.append({"tile": t, "pad": p["name"], "xy": p["xy"], "net": root, "pours": pours,
                         "piece": list(best[1]) if best else None})
        key = root if root else ("lonely", t, p["name"])
        e = nets.setdefault(key, {"pads": set(), "tiles": set(), "pours": set()})
        e["pads"].add(p["name"]); e["tiles"].add(t); e["pours"].update(pours)

ids = {k: f"N{i+1:03d}" for i, k in enumerate(sorted(nets, key=lambda k: -len(nets[k]["pads"])))}
out = [{"net": ids[k], "pads": sorted(v["pads"]), "tiles": sorted(v["tiles"]),
        "inside_pours": sorted(v["pours"]), "traced": not (isinstance(k, tuple) and k[0] == "lonely")}
       for k, v in nets.items()]
out.sort(key=lambda e: e["net"])
json.dump({"links": LINKS, "pads": [{k: r[k] for k in ("tile", "pad", "xy", "piece")} for r in pad_rows]},
          open(os.path.join(D, "net_links.json"), "w", encoding="utf-8"))
# net of every traced line and via, for an export to KiCad
extra = {}
def netname(root):
    if root in ids: return ids[root]
    if root not in extra: extra[root] = f"X{len(extra)+1:03d}"
    return extra[root]
track_nets = {}
for t, X in T.items():
    tn = {"top": [], "bottom": [], "vias": []}
    for side in ("top", "bottom"):
        L = X["lab"][side]
        for tr in X["data"].get(side, []):
            labs = []
            for a, b in zip(tr["pts"], tr["pts"][1:]):
                for f in (0.25, 0.5, 0.75):
                    q = tpx((a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])), X["x0"], X["y0"])
                    if 0 <= q[1] < L.shape[0] and 0 <= q[0] < L.shape[1] and L[q[1], q[0]]:
                        labs.append(int(L[q[1], q[0]]))
            tn[side].append(netname(find((t, side, max(set(labs), key=labs.count)))) if labs else None)
    for v in X["data"].get("vias", []):
        q = tpx(v, X["x0"], X["y0"]); n = None
        for side in ("bottom", "top"):
            L = X["lab"][side]
            if 0 <= q[1] < L.shape[0] and 0 <= q[0] < L.shape[1] and L[q[1], q[0]]:
                n = netname(find((t, side, int(L[q[1], q[0]])))); break
        tn["vias"].append(n)
    track_nets[t] = tn
json.dump(track_nets, open(os.path.join(D, "track_nets.json"), "w", encoding="utf-8"))
notes = [{"tile": t, "note": n} for t, X in T.items() for n in X["data"].get("notes", [])]
json.dump({"nets": out, "notes": notes}, open(os.path.join(D, "nets.json"), "w", encoding="utf-8"), indent=1)
with open(os.path.join(D, "nets.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["net", "pad", "tile", "x_mm", "y_mm", "inside_pours"])
    for r in sorted(pad_rows, key=lambda r: ids[r["net"] if r["net"] else ("lonely", r["tile"], r["pad"])]):
        k = r["net"] if r["net"] else ("lonely", r["tile"], r["pad"])
        w.writerow([ids[k], r["pad"], r["tile"], r["xy"][0], r["xy"][1], ";".join(r["pours"])])

# board-wide picture: every traced piece coloured by its net
rng = np.random.default_rng(3)
colour = {}
for side, photo in (("top", "F.png"), ("bottom", "B.png")):
    img = (cv2.imread(os.path.join(D, photo)) * 0.4).astype(np.uint8)
    for t, X in T.items():
        L = X["lab"][side][M:-M, M:-M]
        X0, Y0 = int(round(X["x0"] * PPM)), int(round(X["y0"] * PPM))
        h, w = min(L.shape[0], H - Y0), min(L.shape[1], W - X0)
        for k in np.unique(L):
            if not k: continue
            r = find((t, side, int(k)))
            if r not in colour:
                colour[r] = tuple(int(c * 255) for c in colorsys.hsv_to_rgb(rng.random(), 0.85, 1.0))
            sub = img[Y0:Y0 + h, X0:X0 + w]
            sub[L[:h, :w] == k] = colour[r]
    cv2.imwrite(os.path.join(D, f"nets_{side}.png"), img)
a = cv2.imread(os.path.join(D, "nets_top.png")); b = cv2.imread(os.path.join(D, "nets_bottom.png"))
cv2.imwrite(os.path.join(D, "nets_overview.jpg"), cv2.resize(np.hstack([a, b]), None, fx=0.25, fy=0.25))
multi = [e for e in out if len(e["pads"]) > 1]
print(f"tiles: {len(T)}  pads: {len(pad_rows)}  nets with >1 pad: {len(multi)}")
for e in sorted(multi, key=lambda e: -len(e["pads"]))[:25]:
    print(e["net"], len(e["pads"]), ", ".join(e["pads"][:14]), "| pours:", ",".join(e["inside_pours"])[:60])
