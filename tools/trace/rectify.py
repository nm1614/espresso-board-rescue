# SPDX-License-Identifier: GPL-3.0-or-later
"""Straighten the front and back photos onto one millimetre grid.

    python rectify.py <work folder>

corners_px in board.json are the board's corners in each photo as you see it:
top-left, top-right, bottom-right, bottom-left. The back is mirrored, as if you
looked through the board, so its holes line up with the front. Writes F.png,
B.png and blend_small.jpg (check there that the holes coincide).
"""
import os
import cv2
import numpy as np
from common import CFG, D, H, W

dst = np.float32([[0, 0], [W, 0], [W, H], [0, H]])


def warp(side, mirror):
    c = CFG[side]
    img = cv2.imread(os.path.join(D, c['photo']), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    tl, tr, br, bl = c['corners_px']
    src = np.float32([tr, tl, bl, br] if mirror else [tl, tr, br, bl])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (W, H), flags=cv2.INTER_CUBIC)


f, b = warp('front', False), warp('back', True)
cv2.imwrite(os.path.join(D, 'F.png'), f)
cv2.imwrite(os.path.join(D, 'B.png'), b)
cv2.imwrite(os.path.join(D, 'blend_small.jpg'), cv2.resize(cv2.addWeighted(f, 0.5, b, 0.5, 0), None, fx=0.35, fy=0.35))
