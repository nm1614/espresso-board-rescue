# SPDX-License-Identifier: GPL-3.0-or-later
"""Cut the straightened photos into overlapping tiles with millimetre rulers.

    python tiles.py <work folder>       (after rectify.py) -> tiles/, overview_tiles.jpg
"""
import os
import cv2
import numpy as np
from common import D, M, PPM, TILES

F, B = (cv2.imread(os.path.join(D, n)) for n in ('F.png', 'B.png'))


def ruler(img, x0, y0):
    h, w = img.shape[:2]
    c = cv2.copyMakeBorder(img, M, M, M, M, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    for mm in range(int(np.ceil(x0)), int(x0 + w / PPM) + 1):
        x, five = int(M + (mm - x0) * PPM), mm % 5 == 0
        n = 18 if five else 8
        for a, b in ((M - n, M), (M + h, M + h + n)):
            cv2.line(c, (x, a), (x, b), (0, 0, 0), 2 if five else 1)
        if five:
            for y in (M - 24, M + h + 42):
                cv2.putText(c, str(mm), (x - 12, y), 0, 0.55, (0, 0, 200), 2)
    for mm in range(int(np.ceil(y0)), int(y0 + h / PPM) + 1):
        y, five = int(M + (mm - y0) * PPM), mm % 5 == 0
        n = 18 if five else 8
        for a, b in ((M - n, M), (M + w, M + w + n)):
            cv2.line(c, (a, y), (b, y), (0, 0, 0), 2 if five else 1)
        if five:
            for x in (4, M + w + 20):
                cv2.putText(c, str(mm), (x, y + 6), 0, 0.5, (0, 0, 200), 2)
    return c


os.makedirs(os.path.join(D, 'tiles'), exist_ok=True)
o = F.copy()
for t, (x0, x1, y0, y1) in TILES.items():
    sl = (slice(int(y0 * PPM), int(y1 * PPM)), slice(int(x0 * PPM), int(x1 * PPM)))
    for tag, img in (('front', F), ('back_xray', B)):
        cv2.imwrite(os.path.join(D, 'tiles', f'{t}_{tag}.png'), ruler(img[sl].copy(), x0, y0))
    cv2.rectangle(o, (int(x0 * PPM) + 4, int(y0 * PPM) + 4), (int(x1 * PPM) - 4, int(y1 * PPM) - 4), (0, 0, 255), 6)
    cv2.putText(o, t, (int(x0 * PPM) + 30, int(y0 * PPM) + 90), 0, 3, (0, 255, 255), 8)
    print(t, x0, x1, y0, y1)
cv2.imwrite(os.path.join(D, 'overview_tiles.jpg'), cv2.resize(o, None, fx=0.4, fy=0.4))
