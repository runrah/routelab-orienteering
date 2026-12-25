"""Cartographic clean-up after all features exist: point symbols must not sit
on top of each other, and contours are interrupted where they would run
through a point symbol."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from . import curves
from .terrain import Feat

# landform / rock point symbols: OCD number -> (priority, clearance radius in mm on the map)
POINT_SYMBOLS = {112000: (0, 0.55), 111000: (0, 0.60), 109000: (0, 0.45), 110000: (0, 0.55), 204000: (1, 0.40), 205000: (1, 0.50)}
CUT_LINES = (101000, 102000, 103000)


def resolve_points(feats, min_dist_m, log=print):
    """Keep at most one landform/rock point symbol within `min_dist_m`:
    knolls, depressions and pits before boulders, then the most certain one."""
    idx = [i for i, f in enumerate(feats) if f.kind == 'point' and f.sym in POINT_SYMBOLS]
    if len(idx) < 2:
        return feats
    idx.sort(key=lambda i: (POINT_SYMBOLS[feats[i].sym][0], -float(feats[i].meta.get('score', 0.5))))
    kept_xy, drop = [], set()
    for i in idx:
        p = feats[i].xy[0]
        if any((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 < min_dist_m ** 2 for q in kept_xy):
            drop.add(i)
        else:
            kept_xy.append(p)
    if drop:
        log(f'  {len(drop)} point symbol(s) removed because another one is closer than {min_dist_m:.0f} m')
    return [f for i, f in enumerate(feats) if i not in drop]


def cut_lines_at_points(feats, scale, log=print, min_piece_m=8.0):
    """Interrupt contours and form lines around point symbols."""
    pts = [(f.xy[0], POINT_SYMBOLS[f.sym][1] * scale / 1000.0) for f in feats if f.kind == 'point' and f.sym in POINT_SYMBOLS]
    if not pts:
        return feats
    pxy = np.array([p for p, _ in pts])
    prad = np.array([r for _, r in pts])
    tree = cKDTree(pxy)
    rmax = float(prad.max())
    out, ncut = [], 0
    for f in feats:
        if f.kind != 'line' or f.sym not in CUT_LINES or len(f.xy) < 3:
            out.append(f)
            continue
        xy = f.xy
        d, j = tree.query(xy, distance_upper_bound=rmax)
        hit = np.isfinite(d) & (d < prad[np.minimum(j, len(prad) - 1)])
        if not hit.any():
            out.append(f)
            continue
        ncut += 1
        closed = f.closed
        if closed:                       # start the walk inside a gap so that no piece wraps around
            q = xy[:-1]
            h = hit[:-1]
            s = int(np.argmax(h))
            xy = np.roll(q, -s, axis=0)
            hit = np.roll(h, -s)
        keep = ~hit
        edges = np.flatnonzero(np.diff(np.concatenate([[False], keep, [False]]).astype(np.int8)))
        for a, b in zip(edges[::2], edges[1::2]):
            piece = xy[a:b]
            if len(piece) >= 2 and curves.length(piece) >= min_piece_m:
                out.append(Feat(f.sym, 'line', piece, closed=False, curve=f.curve, tol=f.tol, meta=dict(f.meta)))
    if ncut:
        log(f'  {ncut} contour(s) interrupted at point symbols')
    return out


def drop_points_in_loops(feats, min_area=60.0, max_area=2000.0, log=print):
    """A small hill or hollow that already has its own closed contour or form
    line is shown by that line; a knoll or depression symbol on top of it is
    removed (contour first, as in the ChatGPT version).  Pits stay."""
    import cv2
    loops = []
    for f in feats:
        if f.kind == 'line' and f.closed and f.sym in CUT_LINES:
            a = abs(curves.ring_area(f.xy))
            if min_area <= a <= max_area:
                loops.append((bool(f.meta.get('depression', False)), f.xy.astype(np.float32).reshape(-1, 1, 2),
                              f.xy.min(0), f.xy.max(0)))
    if not loops:
        return feats
    out, n = [], 0
    for f in feats:
        if f.kind == 'point' and f.sym in (109000, 110000, 111000):
            dep = f.sym == 111000
            p = f.xy[0]
            hit = any(d == dep and lo[0] <= p[0] <= hi[0] and lo[1] <= p[1] <= hi[1] and
                      cv2.pointPolygonTest(cnt, (float(p[0]), float(p[1])), False) >= 0 for d, cnt, lo, hi in loops)
            if hit:
                n += 1
                continue
        out.append(f)
    if n:
        log(f'  {n} point symbol(s) left out because a closed contour or form line already shows that hill or hollow')
    return out


def drop_points_near_lines(feats, line_syms=(304000, 305000, 306000), dist=7.0, log=print):
    """No pit, depression or knoll on a water channel: what the terrain model
    shows there is the channel itself."""
    pts = [np.asarray(curves.resample(f.xy, 2.0)) for f in feats if f.kind == 'line' and f.sym in line_syms and len(f.xy) >= 2]
    idx = [i for i, f in enumerate(feats) if f.kind == 'point' and f.sym in POINT_SYMBOLS]
    if not pts or not idx:
        return feats
    tree = cKDTree(np.vstack(pts))
    d, _ = tree.query(np.array([feats[i].xy[0] for i in idx]))
    drop = {i for i, dd in zip(idx, d) if dd < dist}
    if drop:
        log(f'  {len(drop)} point symbol(s) removed because they sit on a water channel')
    return [f for i, f in enumerate(feats) if i not in drop]


def limit_point_density(feats, area_km2, limits, names, log=print):
    """Keep the map readable: at most `limits[name]` symbols of each kind per
    km2, the most certain ones.  `names`: symbol number -> kind."""
    drop, said = set(), []
    for kind, lim in limits.items():
        idx = [i for i, f in enumerate(feats) if f.kind == 'point' and names.get(f.sym) == kind]
        n_max = int(np.ceil(lim * area_km2))
        if lim <= 0 or len(idx) <= n_max:
            continue
        idx.sort(key=lambda i: -float(feats[i].meta.get('rank', feats[i].meta.get('score', 0.5))))
        drop.update(idx[n_max:])
        said.append(f'{len(idx) - n_max} of {len(idx)} {kind}s')
    if drop:
        log('  only the clearest point symbols are kept: left out ' + ', '.join(said))
    return [f for i, f in enumerate(feats) if i not in drop]
