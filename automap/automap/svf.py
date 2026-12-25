"""Sky-view measures of the terrain model - what a mapper looks at in an SVF
image.  From every cell we look out in 16 directions and note how high the
ground rises within a few metres (the horizon).

svf        : sky-view factor 0..1 (1 = open, lower = enclosed), like the SVF picture
enclosure  : how high the horizon is ALL the way round (tan of the angle; the
             second weakest of the 8 pairs of opposite directions).  High in a
             pit or a small depression, zero on a slope, in a ditch or a ravine.
trench     : how high the horizon is on two opposite sides in the best direction
             (tan).  High in a ditch and in a pit.

Run on the terrain turned upside down, the same numbers describe knolls
(enclosure) and ridges / earth walls (trench).
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi

from .geo import Grid, resize_mean


def _steps(radius_px):
    s = [1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32]
    out = [v for v in s if v <= radius_px]
    return out or [1]


def _sky_block(z, res, steps, n_pairs, want_svf):
    """z already carries a margin of steps[-1] cells on every side."""
    R = steps[-1]
    ny, nx = z.shape[0] - 2 * R, z.shape[1] - 2 * R
    zc = z[R:R + ny, R:R + nx]
    m1 = np.full((ny, nx), np.inf, np.float32)      # weakest pair
    m2 = np.full((ny, nx), np.inf, np.float32)      # second weakest pair
    best = np.zeros((ny, nx), np.float32)
    ssum = np.zeros((ny, nx), np.float32) if want_svf else None
    h = [np.empty((ny, nx), np.float32), np.empty((ny, nx), np.float32)]
    tmp = np.empty((ny, nx), np.float32)
    for k in range(n_pairs):
        a = np.pi * k / n_pairs
        ca, sa = np.cos(a), np.sin(a)
        for side, sg in enumerate((1, -1)):
            hh = h[side]
            hh.fill(0.0)
            for r in steps:
                dx, dy = int(round(sg * r * ca)), int(round(-sg * r * sa))
                d = float(np.hypot(dx, dy)) * res
                if d == 0:
                    continue
                np.subtract(z[R + dy:R + dy + ny, R + dx:R + dx + nx], zc, out=tmp)
                tmp *= 1.0 / d
                np.maximum(hh, tmp, out=hh)
            if want_svf:
                ssum += hh / np.sqrt(1.0 + hh * hh)          # sine of the horizon angle
        pm = np.minimum(h[0], h[1])
        np.maximum(best, pm, out=best)
        lo = pm < m1
        m2 = np.where(lo, m1, np.minimum(m2, pm))
        m1 = np.where(lo, pm, m1)
    return m2, best, (1.0 - ssum / (2 * n_pairs)) if want_svf else None


def sky(z, res, radius=5.0, n_pairs=8, want_svf=True, block=2048, dtype=np.float32):
    """-> dict(svf, enclosure, trench) for the surface z (cell size res).
    Worked out block by block, so a large map does not need much memory."""
    z = np.asarray(z, np.float32)
    ny, nx = z.shape
    steps = _steps(int(round(radius / res)))
    R = steps[-1]
    enc = np.empty(z.shape, dtype)
    tr = np.empty(z.shape, dtype)
    sv = np.empty(z.shape, dtype) if want_svf else None
    for r0 in range(0, ny, block):
        for c0 in range(0, nx, block):
            r1, c1 = min(r0 + block, ny), min(c0 + block, nx)
            a0, a1, b0, b1 = max(r0 - R, 0), min(r1 + R, ny), max(c0 - R, 0), min(c1 + R, nx)
            zb = np.pad(z[a0:a1, b0:b1], ((R - (r0 - a0), R - (a1 - r1)), (R - (c0 - b0), R - (b1 - c1))), mode='edge')
            e, t, v = _sky_block(zb, res, steps, n_pairs, want_svf)
            enc[r0:r1, c0:c1] = e
            tr[r0:r1, c0:c1] = t
            if want_svf:
                sv[r0:r1, c0:c1] = v
    out = dict(enclosure=enc, trench=tr)
    if want_svf:
        out['svf'] = sv
    return out


SKY_FEATURES = ['sky_round', 'sky_round_wide', 'sky_trench', 'sky_roundness', 'sky_other']


def point_features(dtm, grid: Grid, rows, cols, sign):
    """Sky measures at candidate cells, for bumps (sign +1) or holes (sign -1):
    all-round enclosure within 4 m (strongest value within 2 m of the cell) and
    within 12 m (within 4 m), two-sided enclosure, their ratio (1 = round, 0 =
    a ditch or bank), and the all-round enclosure of the opposite kind within
    4 m (a pit beside its spoil heap).  -> (n, len(SKY_FEATURES)) float32."""
    res = grid.res
    rows, cols = np.asarray(rows), np.asarray(cols)
    ny, nx = dtm.shape
    zs = ndi.gaussian_filter(dtm.astype(np.float32), 0.5 / res, mode='nearest')

    def near_max(a, rr, cc, k):
        v = np.zeros(len(rr), np.float32)
        h, w = a.shape
        for dy in range(-k, k + 1):
            for dx in range(-k, k + 1):
                if dy * dy + dx * dx > k * k:
                    continue
                np.maximum(v, a[np.clip(rr + dy, 0, h - 1), np.clip(cc + dx, 0, w - 1)], out=v)
        return v
    q = -sign * zs                                     # holes: the terrain itself; bumps: upside down
    fine = sky(q, res, 4.0, want_svf=False, dtype=np.float16)
    k2 = max(1, int(round(2.0 / res)))
    f_round = near_max(fine['enclosure'], rows, cols, k2)
    f_trench = near_max(fine['trench'], rows, cols, k2)
    del fine
    other = sky(-q, res, 4.0, want_svf=False, dtype=np.float16)
    f_other = near_max(other['enclosure'], rows, cols, max(1, int(round(4.0 / res))))
    del other
    f = max(1, int(round(1.0 / res)))
    q1 = resize_mean(q, f) if f > 1 else q
    q1 = ndi.gaussian_filter(q1, 1.0, mode='nearest')
    wide = sky(q1, res * f, 12.0, want_svf=False, dtype=np.float16)
    f_wide = near_max(wide['enclosure'], np.clip(rows // f, 0, q1.shape[0] - 1), np.clip(cols // f, 0, q1.shape[1] - 1), max(1, int(round(4.0 / (res * f)))))
    del wide
    return np.column_stack([f_round, f_wide, f_trench, f_round / (f_trench + 0.02), f_other]).astype(np.float32)


def layers(dtm, grid: Grid):
    """The measures used for point symbols and channels, all on `grid`:
    pit      enclosure of holes 1-8 m across       (0.5 m cells, 4 m reach)
    hollow   enclosure of depressions up to ~25 m   (1 m cells, 12 m reach)
    knoll, mound : the same for the terrain upside down
    trench   two-sided enclosure, 5 m reach (ditches)
    svf      sky-view factor, 5 m reach"""
    z = dtm.astype(np.float32)
    zs = ndi.gaussian_filter(z, 0.5 / grid.res, mode='nearest')          # take the single-return noise off
    fine = sky(zs, grid.res, 4.0, want_svf=False)
    fine_up = sky(-zs, grid.res, 4.0, want_svf=False)
    f = max(1, int(round(1.0 / grid.res)))
    z1 = resize_mean(zs, f) if f > 1 else zs
    z1 = ndi.gaussian_filter(z1, 1.0, mode='nearest')
    coarse = sky(z1, grid.res * f, 12.0)
    coarse_up = sky(-z1, grid.res * f, 12.0, want_svf=False)
    mid = sky(resize_mean(zs, f) if f > 1 else zs, grid.res * f, 5.0)

    def up(a):
        if f == 1:
            return a
        b = np.repeat(np.repeat(a, f, axis=0), f, axis=1)
        o = np.zeros(z.shape, np.float32)
        hh, ww = min(z.shape[0], b.shape[0]), min(z.shape[1], b.shape[1])
        o[:hh, :ww] = b[:hh, :ww]
        return o
    return dict(pit=fine['enclosure'], knoll=fine_up['enclosure'], hollow=up(coarse['enclosure']), mound=up(coarse_up['enclosure']),
                trench=up(mid['trench']), ditch=up(np.maximum(mid['trench'] - 2.0 * mid['enclosure'], 0)), svf=up(mid['svf']))


def peaks(a, grid: Grid, threshold, min_dist=4.0, sigma=0.75, exclude=None, max_n=200000):
    """Local maxima of a measure -> (rows, cols, values), strongest first."""
    s = ndi.gaussian_filter(a, sigma / grid.res, mode='nearest') if sigma > 0 else a
    k = max(3, int(round(min_dist / grid.res)) | 1)
    m = (s >= threshold) & (s == ndi.maximum_filter(s, size=k))
    if exclude is not None:
        m &= ~exclude
    r, c = np.nonzero(m)
    v = s[r, c]
    o = np.argsort(-v)[:max_n]
    return r[o], c[o], v[o]
