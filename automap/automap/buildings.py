"""Building outlines from the point cloud (class 6, building), for areas
without FOT buildings.  Houses are drawn with straight walls and right
angles, turned the way the house stands."""
from __future__ import annotations

import cv2
import numpy as np
from scipy import ndimage as ndi

from .geo import Grid


def _orthogonal(poly):
    """Make every edge of a closed polygon (n,2, axis-aligned frame) exactly
    horizontal or vertical."""
    n = len(poly)
    if n < 4:
        return None
    d = np.roll(poly, -1, axis=0) - poly
    horiz = np.abs(d[:, 0]) >= np.abs(d[:, 1])
    # merge runs of edges of the same kind (cyclic)
    start = next((i for i in range(n) if horiz[i] != horiz[i - 1]), None)
    if start is None:
        return None
    runs, i = [], start
    for _ in range(n):
        if not runs or runs[-1][0] != horiz[i]:
            runs.append([horiz[i], []])
        runs[-1][1].append(i)
        i = (i + 1) % n
    if len(runs) < 4 or len(runs) % 2:
        return None
    lines = []
    for h, ids in runs:
        pts = np.vstack([poly[ids], poly[(np.array(ids) + 1) % n]])
        w = np.hypot(*d[ids].T)
        mid = 0.5 * (poly[ids] + poly[(np.array(ids) + 1) % n])
        lines.append((h, float(np.average(mid[:, 1] if h else mid[:, 0], weights=w + 1e-9))))
    out = []
    for k in range(len(lines)):
        (h0, v0), (h1, v1) = lines[k - 1], lines[k]
        out.append((v1, v0) if h0 else (v0, v1))        # corner between a horizontal (y = v) and a vertical (x = v) line
    return np.array(out, np.float64)


def from_lidar(L, min_area=12.0, min_density=1.5, exclude=None):
    """List of closed world-coordinate rings (first point repeated)."""
    vg: Grid = L.vgrid
    res = vg.res
    b = L.building.astype(np.float32)
    m = ndi.binary_opening(ndi.binary_closing(b > 0, iterations=1), iterations=1)
    if exclude is not None:
        m &= ~exclude
    lab, n = ndi.label(m)
    out = []
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None:
            continue
        comp = lab[sl] == i
        area = comp.sum() * res * res
        if area < min_area or b[sl][comp].mean() < min_density:
            continue
        rr, cc = np.nonzero(comp)
        x, y = vg.to_world(rr + sl[0].start, cc + sl[1].start)
        pts = np.column_stack([x, y]).astype(np.float32)
        (cx, cy), (w, h), ang = cv2.minAreaRect(pts)
        a = np.radians(ang)
        R = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])       # world -> house frame
        ring = None
        if area < 0.78 * w * h and area > 60:
            # L- or T-shaped: outline in the frame of the house, on a fine grid, then squared up
            q = (pts - (cx, cy)) @ R.T
            s = 0.5
            x0, y0 = q.min(0) - 2
            gw, gh = int((q[:, 0].max() - x0 + 2) / s) + 1, int((q[:, 1].max() - y0 + 2) / s) + 1
            g = np.zeros((gh, gw), np.uint8)
            g[((q[:, 1] - y0) / s).astype(int), ((q[:, 0] - x0) / s).astype(int)] = 1
            k = int(round(res / s)) | 1
            g = cv2.dilate(g, np.ones((k + 1, k + 1), np.uint8))
            g = cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
            g = cv2.morphologyEx(g, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
            cs, _ = cv2.findContours(g, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if cs:
                c = max(cs, key=cv2.contourArea)
                c = cv2.approxPolyDP(c, 2.5 / s * 0.5, True).reshape(-1, 2).astype(np.float64)
                o = _orthogonal(c) if len(c) >= 4 else None
                if o is not None and len(o) <= 12:
                    o = o * s + (x0, y0)
                    ring = o @ R + (cx, cy)
        if ring is None:
            ring = cv2.boxPoints(((cx, cy), (w, h), ang)).astype(np.float64)
        out.append(np.vstack([ring, ring[:1]]))
    return out
