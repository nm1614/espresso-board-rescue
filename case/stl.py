# SPDX-License-Identifier: GPL-3.0-or-later
"""Read a binary or text STL as an N x 9 array of triangle corners."""
import re
import numpy as np


def triangles(path):
    raw = open(path, "rb").read()
    n = int.from_bytes(raw[80:84], "little")
    if len(raw) == 84 + 50 * n:                      # binary STL
        rec = np.frombuffer(raw, np.dtype([("f", "<f4", 12), ("a", "<u2")]), n, 84)
        return rec["f"][:, 3:]
    nums = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", raw)
    return np.array(nums, dtype=float).reshape(-1, 9)
