"""Raster inputs and targets for the neural network (no PyTorch needed here).

Everything is on the 0.5 m terrain grid of a LidarLayers object.

Inputs  : channels describing terrain shape and vegetation (see CHANNELS)
Targets : land-cover class per cell, and one 0..1 "heat map" per kind of
          line / point symbol (see MARKS)
"""
from __future__ import annotations

import cv2
import numpy as np
from scipy import ndimage as ndi

from . import features as F
from . import mapdata

BASE_CHANNELS = ['relief_5m', 'relief_20m', 'slope', 'micro_relief', 'intensity', 'ground_density',
                 'veg_0.3-1m', 'veg_1-2.5m', 'veg_2.5-5m', 'veg_over_5m', 'canopy_height', 'canopy_cover', 'relief_60m']
# what a mapper reads off an SVF image (automap/svf.py): how enclosed a spot is all the way round within 4 m and
# within 12 m (+ = hole, - = bump), enclosed on two opposite sides (+ = ditch, - = bank), and how deep it lies
# in a hollow that cannot drain (where marshes are)
SKY_CHANNELS = ['round_4m', 'round_12m', 'trench_5m', 'sink_depth']
from ..ortho import NET_CHANNELS as ORTHO_CHANNELS            # ortho photo (all 0 with ortho_have = 0 when there is none)
CHANNELS = BASE_CHANNELS + SKY_CHANNELS + ORTHO_CHANNELS
EXTRA_CHANNELS = SKY_CHANNELS + ORTHO_CHANNELS

# heat-map channels: name -> labels of mapdata.LINE_LABELS / POINT_LABELS that belong to it
MARKS = ['path', 'track', 'ride', 'water', 'earth wall', 'knoll', 'depression', 'pit', 'boulder',
         'undergrowth', 'dense undergrowth', 'marsh', 'indistinct marsh']
# area heat maps: name -> (raster of the Sample, value in it)
MARK_AREAS = {'undergrowth': ('under', 1), 'dense undergrowth': ('under', 2), 'marsh': ('marsh', 1), 'indistinct marsh': ('marsh', 2)}
MARK_LINES = {'path': ('footpath', 'small path', 'indistinct path'), 'track': ('track', 'road', 'wide road'),
              'ride': ('ride',), 'water': ('stream', 'ditch'), 'earth wall': ('earth wall',)}
MARK_POINTS = {'knoll': ('knoll',), 'depression': ('depression',), 'pit': ('pit',), 'boulder': ('boulder',)}
N_VEG = 6
LINE_WIDTH_M, POINT_RADIUS_M = 2.5, 2.0


def _up2(a, shape):
    """Nearest-neighbour upsampling of a 1 m raster to the 0.5 m grid."""
    f = int(round(shape[0] / a.shape[0])) or 1
    out = np.repeat(np.repeat(a, f, axis=0), f, axis=1)
    if out.shape != tuple(shape):
        o = np.zeros(shape, a.dtype)
        h, w = min(shape[0], out.shape[0]), min(shape[1], out.shape[1])
        o[:h, :w] = out[:h, :w]
        out = o
    return out


def _sky_inputs(L, names, out, first):
    """Fill out[first:] with the sky channels in `names`."""
    from .. import svf
    from ..geo import resize_mean
    res = L.grid.res
    shape = L.dtm.shape
    zs = ndi.gaussian_filter(L.dtm.astype(np.float32), 0.5 / res, mode='nearest')
    f = max(1, int(round(1.0 / res)))

    def up(a):
        b = np.repeat(np.repeat(a, f, axis=0), f, axis=1) if f > 1 else a
        o = np.zeros(shape, np.float32)
        h, w = min(shape[0], b.shape[0]), min(shape[1], b.shape[1])
        o[:h, :w] = b[:h, :w]
        return o
    for i, name in enumerate(names):
        if name == 'round_4m':
            a = svf.sky(zs, res, 4.0, want_svf=False)['enclosure'] - svf.sky(-zs, res, 4.0, want_svf=False)['enclosure']
            out[first + i] = np.clip(a / 0.05, -2, 2)
        elif name in ('round_12m', 'trench_5m'):
            z1 = resize_mean(zs, f) if f > 1 else zs
            if name == 'round_12m':
                z1 = ndi.gaussian_filter(z1, 1.0, mode='nearest')
                a = svf.sky(z1, res * f, 12.0, want_svf=False)['enclosure'] - svf.sky(-z1, res * f, 12.0, want_svf=False)['enclosure']
                out[first + i] = np.clip(up(a) / 0.04, -2, 2)
            else:
                a = svf.sky(z1, res * f, 5.0, want_svf=False)['trench'] - svf.sky(-z1, res * f, 5.0, want_svf=False)['trench']
                out[first + i] = np.clip(up(a) / 0.2, -2, 2)
        elif name == 'sink_depth':
            k = max(1, int(round(2.0 / res)))
            zc = ndi.gaussian_filter(zs, 1.5 / res, mode='nearest')[:shape[0] // k * k, :shape[1] // k * k]
            zc = zc.reshape(shape[0] // k, k, shape[1] // k, k).mean(axis=(1, 3))
            sd = np.clip(F.sink_depth(zc), 0, 2.0)
            out[first + i] = cv2.resize(sd, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
        else:
            raise ValueError(f'unknown input layer {name!r}')


def inputs(L, channels=None, ortho=None) -> np.ndarray:
    """(len(channels), H, W) float16, values roughly in -2..2.  `channels`:
    the layers a network was trained with (default: all of CHANNELS); they
    must start with BASE_CHANNELS."""
    channels = list(channels) if channels is not None else list(CHANNELS)
    nb = len(BASE_CHANNELS)
    if channels[:nb] != BASE_CHANNELS or any(c not in EXTRA_CHANNELS for c in channels[nb:]):
        raise ValueError('input layers not known to this program version')
    res = L.grid.res
    z = L.dtm.astype(np.float32)
    shape = z.shape
    G = lambda a, s: ndi.gaussian_filter(a, s / res, mode='nearest', truncate=3.0)
    out = np.empty((len(channels),) + shape, np.float16)
    out[0] = np.clip((z - G(z, 5.0)) / 1.0, -2, 2)
    out[1] = np.clip((z - G(z, 20.0)) / 3.0, -2, 2)
    z1 = G(z, 1.0)
    gy, gx = np.gradient(z1, res)
    out[2] = np.clip(np.hypot(gx, gy) * 2.0, 0, 2)
    out[3] = np.clip((z1 - G(z1, 1.5)) * 5.0, -2, 2)
    del gx, gy, z1
    it = L.intensity if L.intensity is not None else np.full(shape, 0.5, np.float32)
    out[4] = it * 2.0 - 1.0
    gc = L.ground_count.astype(np.float32)
    out[5] = np.clip(G(gc, 1.0) / max(float(gc[::4, ::4].mean()), 1e-3), 0, 3) / 1.5 - 1.0
    c = L.counts.astype(np.float32)
    vres = L.vgrid.res
    Gv = lambda a, s: ndi.gaussian_filter(a, s / vres, mode='nearest')
    tot = Gv(c.sum(axis=0), 1.0) + 0.5
    for i in range(4):
        out[6 + i] = _up2(Gv(c[i + 1], 1.0) / tot, shape) * 2.0 - 1.0
    out[10] = _up2(np.clip(L.chm, 0, 30) / 15.0 - 1.0, shape)
    fc, fh = L.first_count.astype(np.float32), L.first_high.astype(np.float32)
    out[11] = _up2(Gv(fh, 2.0) / (Gv(fc, 2.0) + 0.5), shape) * 2.0 - 1.0
    # valley floors and hollows on a larger scale (where marshes are); computed on 4 m cells for speed
    f8 = max(1, int(round(4.0 / res)))
    zc = z[:shape[0] // f8 * f8, :shape[1] // f8 * f8].reshape(shape[0] // f8, f8, shape[1] // f8, f8).mean(axis=(1, 3))
    rel = zc - ndi.gaussian_filter(zc, 60.0 / (res * f8), mode='nearest')
    out[12] = np.clip(cv2.resize(rel, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR) / 6.0, -2, 2)
    sky = [c for c in channels[nb:] if c in SKY_CHANNELS]
    if sky:
        del z
        _sky_inputs(L, sky, out, nb)
    orc = [c for c in channels[nb:] if c in ORTHO_CHANNELS]
    if orc:
        from ..ortho import net_inputs
        oi = net_inputs(ortho, shape)
        for c in orc:
            out[channels.index(c)] = oi[ORTHO_CHANNELS.index(c)]
    return out


def targets(sample):
    """-> veg (H, W) uint8 with 255 = no label,  marks (len(MARKS), H, W) uint8 0..255."""
    L = sample.L
    g = L.grid
    shape = g.shape
    veg = _up2(sample.veg, shape)
    veg[~_up2(sample.cover, shape)] = mapdata.IGNORE
    marks = np.zeros((len(MARKS),) + shape, np.uint8)
    lw = max(1, int(round(LINE_WIDTH_M / g.res)))
    pr = max(1, int(round(POINT_RADIUS_M / g.res)))
    for k, name in enumerate(MARKS):
        m = np.zeros(shape, np.uint8)
        if name in MARK_AREAS:
            attr, val = MARK_AREAS[name]
            if getattr(sample, attr, None) is not None:
                m = _up2((getattr(sample, attr) == val).astype(np.uint8) * 255, shape)
        elif name in MARK_LINES:
            for lab, w in sample.lines:
                if lab in MARK_LINES[name] and len(w) >= 2:
                    c, r = g.frac_cr(w[:, 0], w[:, 1])
                    cv2.polylines(m, [np.round(np.column_stack([c, r]) * 16).astype(np.int32)], False, 255, lw, cv2.LINE_AA, 4)
        else:
            for lab, x, y in sample.points:
                if lab in MARK_POINTS[name]:
                    c, r = g.frac_cr(x, y)
                    cv2.circle(m, (int(round(c * 16)), int(round(r * 16))), pr * 16, 255, -1, cv2.LINE_AA, 4)
        marks[k] = cv2.GaussianBlur(m, (0, 0), 1.0)
    return veg, marks


def split_raster(sample, test_maps=()):
    """(H, W) uint8: 0 train, 1 validation, 2 test, per 250 m block."""
    g = sample.L.grid
    x = g.x0 + (np.arange(g.nx) + 0.5) * g.res
    y = g.y1 - (np.arange(g.ny) + 0.5) * g.res
    bx = np.floor(x / F.BLOCK).astype(np.int64); by = np.floor(y / F.BLOCK).astype(np.int64)
    ux, ix = np.unique(bx, return_inverse=True); uy, iy = np.unique(by, return_inverse=True)
    table = np.zeros((len(uy), len(ux)), np.uint8)
    for j, vy in enumerate(uy):
        table[j] = F.split_of(sample.name, (ux + 0.5) * F.BLOCK, np.full(len(ux), (vy + 0.5) * F.BLOCK))
    if any(t.lower() in sample.name.lower() for t in test_maps):
        table[:] = 2
    return table[iy][:, ix]


# ---------------------------------------------------------------------------
# heat maps -> symbols
# ---------------------------------------------------------------------------
def peaks(prob, grid, threshold=0.5, min_dist=8.0, exclude=None):
    """Local maxima of a point heat map -> list of (x, y, score)."""
    k = max(3, int(round(min_dist / grid.res)) | 1)
    p = ndi.gaussian_filter(prob.astype(np.float32), 1.0)
    mx = ndi.maximum_filter(p, size=k)
    m = (p == mx) & (p >= threshold)
    if exclude is not None:
        m &= ~exclude
    r, c = np.nonzero(m)
    order = np.argsort(-p[r, c])[:20000]
    out = []
    for i in order:
        x, y = grid.to_world(r[i], c[i])
        if all((x - q[0]) ** 2 + (y - q[1]) ** 2 >= min_dist ** 2 for q in out):
            out.append((float(x), float(y), float(p[r[i], c[i]])))
    return out


_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def trace_skeleton(sk):
    """Polylines (lists of (row, col)) from a 1-pixel wide skeleton."""
    sk = np.pad(sk.astype(bool), 1)
    pts = set(zip(*np.nonzero(sk)))

    def nbrs(p):
        return [(p[0] + d[0], p[1] + d[1]) for d in _NB if (p[0] + d[0], p[1] + d[1]) in pts]
    deg = {p: len(nbrs(p)) for p in pts}
    nodes = {p for p, d in deg.items() if d != 2}
    seen = set()            # visited edges between pixels
    lines = []

    def walk(a, b):
        line = [a, b]
        seen.add((a, b)); seen.add((b, a))
        prev, cur = a, b
        while cur not in nodes:
            nxt = [q for q in nbrs(cur) if q != prev and (cur, q) not in seen]
            if not nxt:
                break
            # prefer straight (4-connected) continuation to avoid tiny zig-zags
            nxt.sort(key=lambda q: abs(q[0] - cur[0]) + abs(q[1] - cur[1]))
            prev, cur = cur, nxt[0]
            seen.add((prev, cur)); seen.add((cur, prev))
            line.append(cur)
            if cur == line[0]:
                break
        return line
    for n in nodes:
        for q in nbrs(n):
            if (n, q) not in seen:
                lines.append(walk(n, q))
    for p in pts:                       # closed loops without any node
        if deg[p] == 2 and all((p, q) not in seen for q in nbrs(p)):
            q = nbrs(p)[0]
            lines.append(walk(p, q))
    return [np.array(l, np.float64) - 1.0 for l in lines if len(l) >= 2]


def lines(prob, grid, threshold=0.5, min_len=30.0, exclude=None):
    """Line heat map -> list of world-coordinate polylines."""
    from skimage.morphology import skeletonize
    m = ndi.gaussian_filter(prob.astype(np.float32), 1.0) >= threshold
    if exclude is not None:
        m &= ~exclude
    if not m.any():
        return []
    m = ndi.binary_closing(m, iterations=2)
    out = []
    for l in trace_skeleton(skeletonize(m)):
        x, y = grid.to_world(l[:, 0], l[:, 1])
        xy = np.column_stack([x, y])
        d = np.diff(xy, axis=0)
        if np.hypot(d[:, 0], d[:, 1]).sum() >= min_len:
            out.append(xy)
    return out
