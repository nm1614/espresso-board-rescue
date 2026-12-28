# SPDX-License-Identifier: GPL-3.0-or-later
"""Why are two pads in the same net?  python explain_link.py <work folder> "PAD A" "PAD B"
Prints the chain of traced pieces (tile, layer, piece#) and the reason for each join."""
import json, os, sys
from collections import deque
from common import ARGS, D
d = json.load(open(os.path.join(D, "net_links.json"), encoding="utf-8"))
g = {}
for a, b, why in d["links"]:
    a, b = tuple(a), tuple(b)
    g.setdefault(a, []).append((b, why)); g.setdefault(b, []).append((a, why))
piece = {p["pad"]: tuple(p["piece"]) for p in d["pads"] if p["piece"]}
src, dst = piece[ARGS[0]], piece[ARGS[1]]
prev = {src: None}; q = deque([src])
while q:
    u = q.popleft()
    if u == dst: break
    for v, why in g.get(u, []):
        if v not in prev: prev[v] = (u, why); q.append(v)
if dst not in prev: print("not connected"); sys.exit()
chain, u = [], dst
while prev[u]: chain.append((prev[u][0], u, prev[u][1])); u = prev[u][0]
for a, b, why in reversed(chain):
    pa = [p["pad"] for p in d["pads"] if p["piece"] and tuple(p["piece"]) == b]
    print(f"{a} -> {b}  [{why}]  pads on piece: {pa[:6]}")
