# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared settings: reads board.json from the work folder (see board.example.json)."""
import json
import os
import sys

if len(sys.argv) < 2 or not os.path.exists(os.path.join(sys.argv[1], 'board.json')):
    sys.exit(f'usage: python {os.path.basename(sys.argv[0])} <work folder with board.json> ...')
D = os.path.abspath(sys.argv[1])                       # the work folder
ARGS = sys.argv[2:]
CFG = json.load(open(os.path.join(D, 'board.json'), encoding='utf-8'))
WMM, HMM = CFG['size_mm']
PPM, M = CFG.get('px_per_mm', 24), 60                  # scale, margin with the rulers
W, H = int(WMM * PPM), int(HMM * PPM)
TILES = {}
for j, (y0, y1) in enumerate(CFG['rows_mm']):
    for i, (x0, x1) in enumerate(CFG['cols_mm']):
        TILES[f'T{j}{i}'] = (x0, x1, y0, y1)
