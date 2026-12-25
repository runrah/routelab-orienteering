"""Water read from the point cloud: channels (ditches, small streams) and open
water."""
from __future__ import annotations

import cv2
import numpy as np
from scipy import ndimage as ndi

from . import curves
from .geo import Grid, resize_mean


def _line_kernels(length_px, n_dir):
    n = int(length_px) | 1
    c = n // 2
    out = []
    for i in range(n_dir):
        a = np.pi * i / n_dir
        ker = np.zeros((n, n), np.float32)
        dx, dy = np.cos(a) * c, np.sin(a) * c
        cv2.line(ker, (int(round(c - dx)), int(round(c + dy))), (int(round(c + dx)), int(round(c - dy))), 1.0, 1)
        out.append(ker / ker.sum())
    return out


def trench_response(dtm, grid: Grid, work_res=1.0, width=6.0, length=24.0, cap=0.6, n_dir=12):
    """How much every cell looks like part of a long narrow trench.
    depth   : how far the ground lies below its surroundings within `width` m
              (black top-hat), capped so that one deep hole does not count as a long ditch
    response: that depth averaged along a `length` m line in the best direction (m)
    Returns (response, depth, work grid)."""
    f = max(1, int(round(work_res / grid.res)))
    z = resize_mean(dtm, f).astype(np.float32) if f > 1 else dtm.astype(np.float32)
    g = Grid(grid.x0, grid.y1, grid.res * f, z.shape[1], z.shape[0])
    k = int(round(width / g.res)) | 1
    depth = cv2.morphologyEx(z, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    d = np.minimum(depth, cap)
    best = np.zeros_like(d)
    for ker in _line_kernels(length / g.res, n_dir):
        np.maximum(best, cv2.filter2D(d, -1, ker, borderType=cv2.BORDER_REFLECT), out=best)
    return best, depth, g


def _join(lines, max_turn=50.0, k=8):
    """Join skeleton pieces through junctions: at every node the two pieces
    that continue each other most directly become one line (a channel runs on
    through a junction; the side ditch ends there)."""
    lines = [np.asarray(l, np.float64) for l in lines if len(l) >= 2]

    def direction(l, at_start):
        q = l[:k + 1] if at_start else l[::-1][:k + 1]
        d = q[-1] - q[0]                       # pointing away from the end
        return d / (np.hypot(d[0], d[1]) + 1e-12)
    nodes = {}
    for i, l in enumerate(lines):
        if tuple(l[0]) == tuple(l[-1]):
            continue                           # a closed ring stays as it is
        nodes.setdefault(tuple(l[0]), []).append((i, True))
        nodes.setdefault(tuple(l[-1]), []).append((i, False))
    link = {}
    for ends in nodes.values():
        best = None
        for a in range(len(ends)):
            for b_ in range(a + 1, len(ends)):
                (i, si), (j, sj) = ends[a], ends[b_]
                if i == j:
                    continue
                turn = np.degrees(np.arccos(np.clip(-(direction(lines[i], si) @ direction(lines[j], sj)), -1, 1)))
                if turn <= max_turn and (best is None or turn < best[0]):
                    best = (turn, ends[a], ends[b_])
        if best is not None:
            link[best[1]] = best[2]
            link[best[2]] = best[1]
    used = [False] * len(lines)
    out = []

    def chain(i, from_start):
        """Walk from one end of piece i (entered at from_start) as far as the links go."""
        parts = []
        while not used[i]:
            used[i] = True
            l = lines[i] if from_start else lines[i][::-1]
            parts.append(l if not parts else l[1:])
            nxt = link.get((i, not from_start))
            if nxt is None:
                break
            i, from_start = nxt
        return np.vstack(parts)
    for i in range(len(lines)):                # start at ends that nothing continues
        if used[i]:
            continue
        if (i, True) not in link:
            out.append(chain(i, True))
        elif (i, False) not in link:
            out.append(chain(i, False))
    for i in range(len(lines)):                # what is left are rings of linked pieces
        if not used[i]:
            out.append(chain(i, True))
    return out


def _trace(mask, min_len_px, spur_px):
    """Skeleton of a mask -> polylines (row, col).  Whole networks shorter
    than min_len_px are dropped, pieces are joined through junctions, and
    short side twigs and small rings are dropped."""
    from skimage.morphology import skeletonize
    from .ml.rasters import trace_skeleton
    sk = skeletonize(mask)
    lab, n = ndi.label(sk, np.ones((3, 3), bool))
    if n == 0:
        return []
    size = np.bincount(lab.ravel(), minlength=n + 1)
    keep = size >= min_len_px
    keep[0] = False
    sk &= keep[lab]
    lines = _join(trace_skeleton(sk))
    out = []
    for l in lines:
        closed = tuple(l[0]) == tuple(l[-1])
        if len(l) < spur_px or (closed and len(l) < 4 * spur_px):
            continue
        out.append(l)
    return out


def channels(dtm, grid: Grid, exclude=None, support=None, threshold=0.18, threshold_support=0.13,
             min_len=80.0, straight_tol=3.5, min_depth=0.12, spur=25.0, log=print, grow=None, work_res=1.0):
    """Ditches and small streams as the point cloud shows them: long narrow
    trenches in the terrain model.  They are drawn the way they are dug - long
    straight stretches with sharp corners, no rounded bends.
    exclude : bool raster on `grid` where nothing is wanted (water, houses, roads)
    support : bool raster on `grid` of places where other data (FOT) also has a
              watercourse; a weaker trench is accepted there
    Returns list of (xy world polyline, mean depth m, mean response)."""
    resp, depth, g = trench_response(dtm, grid, work_res)
    f = int(round(g.res / grid.res))
    lo = min(threshold, threshold_support) if support is not None else threshold
    if grow is not None:
        lo = min(lo, grow)          # a channel is followed on through weaker stretches; the line as a whole must still reach the threshold
    m = (resp >= lo) & (depth >= min_depth)
    m = ndi.binary_closing(m, np.ones((3, 3), bool), iterations=1)     # bridge single-cell gaps
    if exclude is not None:
        ex = resize_mean(exclude.astype(np.float32), f) > 0.5 if f > 1 else exclude
        m &= ~ex
    if not m.any():
        return []
    sup = None
    if support is not None:
        sup = resize_mean(support.astype(np.float32), f) > 0.2 if f > 1 else support
    deep = ndi.maximum_filter(depth, 3)
    out = []
    for l in _trace(m, int(min_len / g.res), int(spur / g.res)):
        r, c = l[:, 0].astype(int), l[:, 1].astype(int)
        rs = float(resp[r, c].mean())
        if rs < threshold:
            if sup is None or rs < threshold_support or sup[r, c].mean() < 0.5:
                continue
        x, y = g.to_world(l[:, 0], l[:, 1])
        xy = curves.simplify(np.column_stack([x, y]), straight_tol)
        out.append((xy, float(deep[r, c].mean()), rs))
    return out


def straighten(xy, tol=2.5):
    """Polyline with long straight parts and sharp corners."""
    return curves.simplify(np.asarray(xy, np.float64), tol)


def lidar_water(L, inside=None, min_area=400.0):
    """Open water as the point cloud shows it: water-class returns, or no
    returns at all (the laser is swallowed) well inside the scanned area.
    Returns a bool raster on L.vgrid."""
    vg = L.vgrid
    res = vg.res
    f = max(1, int(round(res / L.grid.res)))
    ground = resize_mean(L.ground_count.astype(np.float32), f) * f * f if f > 1 else L.ground_count.astype(np.float32)
    ground = ground[:vg.ny, :vg.nx]
    veg = L.counts[1:].sum(axis=0).astype(np.float32)
    wat = L.water.astype(np.float32)
    s = 3.0 / res
    gw, gg, gv = (ndi.gaussian_filter(a, s, mode='nearest') for a in (wat, ground, veg))
    # no ground under it, and either water returns or nothing at all
    m = (gg < 0.08) & ((gw > 0.02) | ((gw + gg + gv) < 0.05))
    if inside is not None:
        m &= inside
    m &= ~ndi.binary_dilation(L.building > 0, iterations=max(1, int(round(3.0 / res))))
    m = ndi.binary_opening(m, iterations=max(1, int(round(2.0 / res))))
    lab, n = ndi.label(m)
    if n == 0:
        return m
    area = np.bincount(lab.ravel(), minlength=n + 1) * res * res
    ok = area >= min_area
    ok[0] = False
    return ok[lab]
