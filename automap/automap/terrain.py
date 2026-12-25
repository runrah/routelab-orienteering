"""Terrain: generalised contours, form lines and small landform symbols."""
from __future__ import annotations
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage import measure, morphology

from . import curves
from .geo import Grid, resize_mean, sample

# ISOM 2017-2 symbol numbers (OCD numbering = code * 1000)
S_CONTOUR, S_SLOPELINE, S_INDEX, S_FORMLINE, S_FORM_SLOPELINE = 101000, 101001, 102000, 103000, 103001
S_KNOLL, S_ELONG_KNOLL, S_DEPRESSION, S_PIT = 109000, 110000, 111000, 112000


@dataclass
class Feat:
    sym: int
    kind: str                       # 'point' | 'line' | 'area'
    xy: np.ndarray                  # world coordinates (n,2)
    holes: list = field(default_factory=list)
    angle: float = 0.0              # degrees, counter-clockwise
    closed: bool = False
    curve: bool = True              # export as Bezier curve
    tol: float = 0.35               # curve fitting tolerance (m)
    meta: dict = field(default_factory=dict)


@dataclass
class TerrainParams:
    interval: float = 2.5
    index_every: int = 5
    index_contours: str = 'auto'    # 'auto' | 'on' | 'off'
    work_res: float = 1.0           # resolution used for contouring (m)
    sigma_flat: float = 4.0         # DTM smoothing on flat ground (m)
    sigma_steep: float = 1.8        # DTM smoothing on steep ground (m)
    slope_lo: float = 0.04          # slope (tan) where smoothing starts to relax
    slope_hi: float = 0.22
    line_sigma: float = 1.0         # extra smoothing along the contour (m)
    min_open_len: float = 30.0      # drop shorter open contour pieces (m)
    min_closed_area: float = 70.0   # drop smaller closed contours (m2)
    min_closed_height: float = 0.35  # small closed contours must rise this much above their level
    enhance: float = 0.5            # exaggeration of landforms (ravines, spurs, small hills); 0 = off
    enhance_min_scale: float = 5.0  # smaller things than this (road beds, ditches, single bumps) are not exaggerated (m)
    enhance_scale: float = 20.0     # ... and neither are larger landforms than this (m)
    enhance_max: float = 0.25       # never move the terrain by more than this share of the contour interval
    enhance_flat: float = 1.0       # on flat ground the exaggeration is this much stronger (1.0 = twice) ...
    enhance_max_flat: float = 0.45  # ... and may move the terrain by this share of the interval
    flat_slope_lo: float = 0.03     # slope (tan) below which ground counts as flat
    flat_slope_hi: float = 0.10     # ... and above which it does not
    blob_max_area: float = 450.0    # a blob smaller than this behind a narrow neck is not joined to the contour (m2)
    blob_min_height: float = 0.5    # ... it is kept as a contour of its own only if it is this much higher/deeper than its neck (m)
    separate_max_area: float = 2500.0   # two shapes joined by a narrow neck are drawn apart if one of them is smaller than this (m2)
    form_neck_width: float = 9.0    # the same for form lines, which show small shapes: no stretch narrower than this (m)
    form_close_dist: float = 8.0    # a form line this close to a contour says "steep here" ...
    form_close_slope: float = 0.10  # ... so it is only drawn that close where the ground is at least this steep (tan)
    small_top_area: float = 260.0   # a closed hill contour smaller than this is a "small circle" (m2)
    flat_top_height: float = 0.30   # ... which a runner expects to be prominent: top at least this share of the interval above it
    flat_top_drop: float = 0.40     # a flat one is drawn larger instead: at most this share of the interval further down
    flat_top_max_area: float = 1500.0
    neck_width: float = 6.0         # a contour must not come closer to itself than this (m); 0 = off
    form_lines: bool = True
    form_min_dist: float = 16.0     # form line only where regular contours are further away than this (m)
    form_min_len: float = 45.0
    form_max_len: float = 170.0     # form lines only show small details: never longer than this
    form_bend_radius: float = 22.0  # an open form line is kept only around a bend tighter than this (spur / re-entrant)
    form_extend: float = 32.0       # ... and runs this far to each side of the bend
    form_min_area: float = 90.0
    form_max_area: float = 2200.0
    form_min_height: float = 0.6
    knoll_min_height: float = 0.6
    knoll_min_height_geo: float = 1.0   # measured point symbols: relief above the plane of the surroundings (m)
    depression_min_depth_geo: float = 0.8
    pit_min_depth_geo: float = 0.45     # small steep pits on the 0.5 m terrain model
    knoll_max_area: float = 130.0
    depression_min_depth: float = 0.7
    pit_min_depth: float = 1.0
    pit_max_area: float = 45.0
    depression_max_area: float = 250.0


def adaptive_smooth(z, res, p: TerrainParams):
    """Strong smoothing where the ground is flat (contours would wander on
    noise), light smoothing on slopes (where their position is well defined)."""
    zs = ndi.gaussian_filter(z, p.sigma_steep / res, mode='nearest')
    zf = ndi.gaussian_filter(z, p.sigma_flat / res, mode='nearest')
    gy, gx = np.gradient(zf, res)
    slope = ndi.gaussian_filter(np.hypot(gx, gy), p.sigma_flat / res, mode='nearest')
    w = np.clip((slope - p.slope_lo) / (p.slope_hi - p.slope_lo), 0, 1)
    w = w * w * (3 - 2 * w)
    return (w * zs + (1 - w) * zf).astype(np.float32), slope


def enhance(z, res, p: TerrainParams):
    """Exaggerate local landforms a little, the way a mapper does: a ravine is
    made slightly deeper and a spur slightly higher, so that the contour
    reaches further up the ravine or out on the spur.  The change is limited
    to a fraction of the contour interval, so the overall picture stays.  On
    flat ground, where the exact position of a contour means little, the
    contours are allowed to move more."""
    if p.enhance <= 0:
        return z
    broad = ndi.gaussian_filter(z, p.enhance_scale / res, mode='nearest')
    local = ndi.gaussian_filter(z, p.enhance_min_scale / res, mode='nearest') - broad
    gy, gx = np.gradient(broad, res)
    flat = 1.0 - np.clip((np.hypot(gx, gy) - p.flat_slope_lo) / max(p.flat_slope_hi - p.flat_slope_lo, 1e-6), 0, 1)
    gain = p.enhance * (1.0 + p.enhance_flat * flat)
    lim = (p.enhance_max + (p.enhance_max_flat - p.enhance_max) * flat) * p.interval
    return (z + np.clip(gain * local, -lim, lim)).astype(np.float32)


def _open(mask, radius_px):
    k = 2 * int(np.ceil(radius_px)) + 1
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, se).astype(bool)


def _neck_blobs(opened, necks, side, f_real, res, blob_max, blob_min_height, sep_max=0.0):
    """Necks that lead to a small blob.  `opened`: the wide parts of one side
    of the contour, `necks`: its long thin parts.  Returns the cells to take
    away from this side: those necks, and the blobs behind them unless a blob
    stands on its own in the real terrain (a knob beyond a saddle / a hollow
    behind a sill)."""
    cut = np.zeros(opened.shape, bool)
    if not necks.any() or not opened.any():
        return cut
    lab_o, n_o = ndi.label(opened)
    area = np.bincount(lab_o.ravel(), minlength=n_o + 1) * res * res
    lab_n, n_n = ndi.label(necks, np.ones((3, 3), bool))
    se = np.ones((5, 5), bool)
    g = f_real if side > 0 else -f_real               # height above the level, seen from this side
    for i, sl in enumerate(ndi.find_objects(lab_n), 1):
        if sl is None:
            continue
        sl = tuple(slice(max(s_.start - 3, 0), s_.stop + 3) for s_ in sl)
        nk = lab_n[sl] == i
        ids = np.unique(lab_o[sl][ndi.binary_dilation(nk, se)])
        ids = ids[ids > 0]
        if len(ids) < 2:
            continue                                   # a tail, or a strip along one body: widened as before
        small = [k for k in ids if area[k] < blob_max]
        if not small and not any(area[k] < sep_max for k in ids):
            continue                                   # a neck between two large bodies: widened as before
        # (a neck to a medium-sized shape is cut and both sides stay: two shapes instead of one with a waist)
        if len(small) == len(ids):
            small = sorted(small, key=lambda k: area[k])[:-1]      # two small blobs: the larger one stays
        cut[sl] |= nk
        top_neck = float(g[sl][nk].max())
        for k in small:
            bm = lab_o == k
            top = float(g[bm].max())
            if top - top_neck >= 0.3 and top >= blob_min_height:
                continue                               # stands on its own: stays, as a separate closed contour
            cut |= bm
    return cut


def widen_necks(z, level, res, width, z_real=None, blob_max=450.0, blob_min_height=0.5, sep_max=0.0):
    """Terrain for tracing one contour level, changed where the contour would
    come closer to itself than `width`:
    - a short thin bit is a wiggle and is taken away;
    - a narrow neck that only leads to a small blob (a ravine stretched until
      the two sides almost meet and then open into a little bulb) is cut: the
      contour stops before the neck;
    - a long thin strip between two large parts (a narrow ravine, a narrow
      spur) is made wider by about a third of `width`."""
    if width <= 0:
        return z
    f = z - level
    hi = f > 0
    r = 0.5 * width / res
    open_hi, open_lo = _open(hi, r), _open(~hi, r)
    thin_hi = hi & ~open_hi
    thin_lo = ~hi & ~open_lo
    if not thin_hi.any() and not thin_lo.any():
        return z
    def split(thin):
        lab, n = ndi.label(thin)
        if n == 0:
            return thin, thin
        area = np.bincount(lab.ravel(), minlength=n + 1) * res * res
        small = (area < 1.5 * width * width)
        small[0] = False
        return thin & small[lab], thin & ~small[lab]
    drop_hi, thin_hi = split(thin_hi)
    drop_lo, thin_lo = split(thin_lo)
    if z_real is not None and blob_max > 0:
        fr = z_real - level
        kr = 2 * int(np.ceil(r)) + 3
        ser = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kr, kr))
        for side in (1, -1):
            # (short thin bits count as necks here too: what they cut off must stand on its own as well)
            opened, necks, body = (open_hi, thin_hi | drop_hi, hi) if side > 0 else (open_lo, thin_lo | drop_lo, ~hi)
            cut = _neck_blobs(opened, necks, side, fr, res, blob_max, blob_min_height, sep_max)
            if cut.any():
                cut = cv2.dilate(cut.astype(np.uint8), ser).astype(bool) & body & (cut | ~opened)   # with the fringe around the blob
                if side > 0:
                    drop_hi |= cut; thin_hi &= ~cut
                else:
                    drop_lo |= cut; thin_lo &= ~cut
    g = max(1, int(round(width / (3.0 * res))))
    k = 2 * g + 1
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    grow_hi = cv2.dilate(thin_hi.astype(np.uint8), se).astype(bool) & ~hi      # cells to raise above the level
    grow_lo = cv2.dilate(thin_lo.astype(np.uint8), se).astype(bool) & hi       # cells to lower below it
    both = grow_hi & cv2.dilate(grow_lo.astype(np.uint8), se).astype(bool)
    grow_hi &= ~both
    grow_lo &= ~cv2.dilate(both.astype(np.uint8), se).astype(bool)
    grow_hi |= drop_lo                                                           # filling a tiny notch = raising it
    grow_lo |= drop_hi
    if not grow_hi.any() and not grow_lo.any():
        return z
    out = f.copy()
    out[grow_hi] = np.maximum(-f[grow_hi], 0.02)
    out[grow_lo] = -np.maximum(f[grow_lo], 0.02)
    # soften the step that the flip leaves, only around the changed cells
    ch = cv2.dilate((grow_hi | grow_lo).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))).astype(bool)
    sm = ndi.gaussian_filter(out, 0.8, mode='nearest')
    out[ch] = sm[ch]
    return (out + level).astype(np.float32)


def expand_flat_tops(z, level, z_real, res, p: TerrainParams):
    """A very small closed contour reads as a prominent knoll.  Where the
    hill inside is in fact low and flat, draw its contour further down, around
    the foot of the hill, so that the size of the ring shows what it is.  Only
    done where the larger ring stays a ring of its own (it must not run into
    the neighbouring contour).  Returns (surface, number of hills enlarged)."""
    if p.flat_top_drop <= 0 or p.small_top_area <= 0:
        return z, 0
    hi = z > level
    lab, n = ndi.label(hi)
    if n == 0:
        return z, 0
    area = np.bincount(lab.ravel(), minlength=n + 1) * res * res
    top = ndi.maximum(z_real, lab, index=np.arange(1, n + 1)) - level
    ny, nx = z.shape
    pad = int(round(45.0 / res))
    out, done = None, 0
    steps = np.linspace(0.1, 1.0, 8) * p.flat_top_drop * p.interval
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None or area[i] >= p.small_top_area or area[i] < 6 * res * res:
            continue
        if top[i - 1] >= p.flat_top_height * p.interval or top[i - 1] < 0.1:
            continue                                   # prominent enough for a small ring / nothing really there
        r0, r1, c0, c1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if r0 == 0 or c0 == 0 or r1 == ny or c1 == nx:
            continue
        w = (slice(max(r0 - pad, 0), min(r1 + pad, ny)), slice(max(c0 - pad, 0), min(c1 + pad, nx)))
        zl = z[w]
        mine = lab[w] == i
        others = hi[w] & ~mine
        seed = tuple(np.argwhere(mine)[0])
        best = None
        for d in steps:
            lw, _ = ndi.label(zl > level - d)
            comp = lw == lw[seed]
            if comp[0].any() or comp[-1].any() or comp[:, 0].any() or comp[:, -1].any() or (comp & others).any():
                break
            a = comp.sum() * res * res
            if a > p.flat_top_max_area:
                break
            best = (d, comp, a)
        if best is None or best[2] < 1.5 * area[i]:
            continue
        d, comp, a = best
        if out is None:
            out = z.copy()
        o = out[w]
        o[comp] = np.maximum(o[comp] + d, level + 0.02)
        ch = ndi.binary_dilation(comp, iterations=2) & ~ndi.binary_erosion(comp, iterations=2)
        sm = ndi.gaussian_filter(o, 0.8, mode='nearest')
        o[ch] = sm[ch]
        done += 1
    return (z if out is None else out), done


def _trace(z, grid: Grid, level, mask=None):
    """Marching squares -> list of world-coordinate polylines."""
    out = []
    for c in measure.find_contours(z, level, mask=mask):
        if len(c) < 4:
            continue
        x, y = grid.to_world(c[:, 0], c[:, 1])
        out.append(np.column_stack([x, y]))
    return out


def _poly_stats(grid: Grid, xy, *rasters):
    """Rasterise a closed ring into a local mask and return (mask, slices)."""
    c, r = grid.frac_cr(xy[:, 0], xy[:, 1])
    c0, c1 = int(np.floor(c.min())) - 1, int(np.ceil(c.max())) + 2
    r0, r1 = int(np.floor(r.min())) - 1, int(np.ceil(r.max())) + 2
    c0c, r0c, c1c, r1c = max(c0, 0), max(r0, 0), min(c1, grid.nx), min(r1, grid.ny)
    if c1c <= c0c or r1c <= r0c:
        return None, None
    m = np.zeros((r1c - r0c, c1c - c0c), np.uint8)
    pts = np.round(np.column_stack([c - c0c, r - r0c]) * 16).astype(np.int32)
    cv2.fillPoly(m, [pts], 1, cv2.LINE_8, 4)
    return m.astype(bool), (slice(r0c, r1c), slice(c0c, c1c))


def _slope_tick(xy):
    """Position and angle of the slope line of a depression contour: on the
    least curved part of the ring, pointing into the ring."""
    q = curves.resample(xy, 1.0, closed=True)
    k = np.abs(curves.curvature(q))
    i = int(np.argmin(ndi.uniform_filter1d(k, 9, mode='wrap')))
    p = q[i]
    t = q[(i + 2) % len(q)] - q[i - 2]
    nrm = np.array([-t[1], t[0]]) / (np.hypot(t[0], t[1]) + 1e-12)
    cnt = q.astype(np.float32).reshape(-1, 1, 2)
    a = p + 1.5 * nrm
    if cv2.pointPolygonTest(cnt, (float(a[0]), float(a[1])), False) < 0:
        nrm = -nrm
    return p, float(np.degrees(np.arctan2(nrm[1], nrm[0])))


def _form_pieces(seg, p: TerrainParams, step=2.0):
    """Cut a long stretch of half-interval contour down to the short pieces a
    mapper would draw: the bends (small spurs and re-entrants), not the long
    straight runs across flat ground."""
    if len(seg) < 8:
        return []
    k = np.abs(curves.curvature(curves.smooth(seg, 6.0, step))) / step
    k = ndi.uniform_filter1d(k, 5, mode='nearest')
    bend = k > 1.0 / p.form_bend_radius
    if not bend.any():
        return []
    n_ext = int(round(p.form_extend / step))
    keep = ndi.binary_dilation(bend, np.ones(2 * n_ext + 1, bool))
    lab, n = ndi.label(keep)
    out = []
    max_n = int(p.form_max_len / step)
    for i in range(1, n + 1):
        ii = np.nonzero(lab == i)[0]
        a, b = ii[0], ii[-1]
        if b - a > max_n:                       # too long: centre on the sharpest bend
            c = a + int(np.argmax(k[a:b + 1]))
            a = max(a, c - max_n // 2); b = min(b, a + max_n)
        piece = seg[a:b + 1]
        if curves.length(piece) >= p.form_min_len:
            out.append(piece)
    return out


def build(dtm, grid: Grid, p: TerrainParams, nodata=None, exclude=None, log=print, points_fn=None):
    """dtm: fine DTM (grid). nodata: bool mask (fine grid) where no contours
    are wanted (water). exclude: bool mask (fine grid) where no point symbols
    are wanted (buildings, roads, water...).  Returns list[Feat]."""
    f = max(1, int(round(p.work_res / grid.res)))
    wgrid = grid.with_res(grid.res * f)
    z = resize_mean(dtm, f).astype(np.float32) if f > 1 else dtm.astype(np.float32)
    wgrid = Grid(grid.x0, grid.y1, grid.res * f, z.shape[1], z.shape[0])
    res = wgrid.res
    z_s, slope = adaptive_smooth(z, res, p)
    z_s = enhance(z_s, res, p)
    z_d = ndi.gaussian_filter(z, 1.0 / res, mode='nearest')          # detail surface
    mask = None
    if nodata is not None:
        nd = resize_mean(nodata.astype(np.float32), f) > 0.5 if f > 1 else nodata
        mask = ~nd
    zmin, zmax = float(z_s.min()), float(z_s.max())
    iv = p.interval
    levels = np.arange(np.ceil(zmin / iv) * iv, zmax, iv)
    use_index = p.index_contours == 'on' or (p.index_contours == 'auto' and (zmax - zmin) >= 8 * iv)
    feats = []
    reg_raster = np.zeros(z.shape, np.uint8)          # regular contours, for form line spacing
    small_loops = []                                  # (xy) of small closed features, to suppress point symbols inside
    n_c = n_f = 0

    def process_closed(xy, level, zt):
        """Returns (keep, is_depression, height, area).  Hill or depression is
        read from the surface the ring was traced on (the ring is its level
        line, so the inside is entirely above or entirely below); the height
        is measured on the real terrain."""
        area = abs(curves.ring_area(xy))
        m, sl = _poly_stats(wgrid, xy)
        if m is None or not m.any():
            return False, False, 0.0, area
        dep = float(zt[sl][m].mean()) < level
        inside = z_d[sl][m]
        h = float(level - inside.min()) if dep else float(inside.max() - level)
        return True, dep, h, area

    def surface(level, grow=True):
        zt = widen_necks(z_s, level, res, p.neck_width if grow else max(p.neck_width, p.form_neck_width), z_d,
                         p.blob_max_area, p.blob_min_height, p.separate_max_area)
        k = 0
        if grow:
            zt, k = expand_flat_tops(zt, level, z_d, res, p)
        return zt, k
    n_big = 0

    for level in levels:
        k = int(round(level / iv))
        sym = S_INDEX if (use_index and k % p.index_every == 0) else S_CONTOUR
        zt, k_big = surface(level)
        n_big += k_big
        for xy in _trace(zt, wgrid, level, mask):
            closed = curves.is_closed(xy, 1e-6)
            if closed:
                ok, dep, h, area = process_closed(xy, level, zt)
                if not ok or area < p.min_closed_area:
                    continue
                # a ring says "the ground inside really is higher (lower) than this": small ones must be
                # clearly so, and no ring is drawn where only the exaggeration reaches the level
                if h < (p.min_closed_height if area < 4 * p.min_closed_area else 0.5 * p.min_closed_height if area < p.flat_top_max_area else -1.0):
                    continue
            else:
                if curves.length(xy) < p.min_open_len:
                    continue
                dep, area = False, 0.0
            q = curves.resample(xy, 1.0, closed)
            q = curves.smooth(q, p.line_sigma, 1.0, closed)
            feats.append(Feat(sym, 'line', q, closed=closed, meta=dict(level=float(level), depression=dep, area=area)))
            n_c += 1
            c, r = wgrid.frac_cr(xy[:, 0], xy[:, 1])
            cv2.polylines(reg_raster, [np.round(np.column_stack([c, r]) * 16).astype(np.int32)], False, 1, 1, cv2.LINE_8, 4)
            if closed:
                if area < 1500:
                    small_loops.append(q)
                if dep:
                    pt, ang = _slope_tick(q)
                    feats.append(Feat(S_SLOPELINE, 'point', pt[None, :], angle=ang - 90.0))

    if p.form_lines:
        dist = ndi.distance_transform_edt(reg_raster == 0) * res
        gy_, gx_ = np.gradient(ndi.gaussian_filter(z, 2.0 / res, mode='nearest'), res)
        slope_d = np.hypot(gx_, gy_)
        n_close = 0
        half = np.arange(np.ceil((zmin - iv / 2) / iv) * iv + iv / 2, zmax, iv)
        for level in half:
            zt, _ = surface(level, False)
            for xy in _trace(zt, wgrid, level, mask):
                closed = curves.is_closed(xy, 1e-6)
                if closed:
                    ok, dep, h, area = process_closed(xy, level, zt)
                    if not ok or not (p.form_min_area <= area <= p.form_max_area) or h < p.form_min_height:
                        continue
                    # a regular contour inside means the feature is already shown
                    m, sl = _poly_stats(wgrid, xy)
                    if reg_raster[sl][m].any():
                        continue
                    q = curves.smooth(curves.resample(xy, 1.0, True), p.line_sigma, 1.0, True)
                    # close to a contour reads as "steep here": only where it is
                    near = sample(wgrid, dist, q[:, 0], q[:, 1]) < p.form_close_dist
                    if near.any() and (near & (sample(wgrid, slope_d, q[:, 0], q[:, 1]) < p.form_close_slope)).mean() > 0.2:
                        n_close += 1
                        continue
                    feats.append(Feat(S_FORMLINE, 'line', q, closed=True, meta=dict(level=float(level), depression=dep, area=area)))
                    n_f += 1
                    small_loops.append(q)
                    if dep:
                        pt, ang = _slope_tick(q)
                        feats.append(Feat(S_FORM_SLOPELINE, 'point', pt[None, :], angle=ang - 90.0))
                    continue
                # open form line: keep the stretches far from regular contours
                q = curves.resample(xy, 2.0)
                if len(q) < 5:
                    continue
                d = sample(wgrid, dist, q[:, 0], q[:, 1])
                far = d > p.form_min_dist
                # close small gaps / remove short runs
                far = ndi.binary_closing(far, np.ones(9, bool))
                lab, n = ndi.label(far)
                for i in range(1, n + 1):
                    ii = np.nonzero(lab == i)[0]
                    seg = q[ii[0]:ii[-1] + 1]
                    if curves.length(seg) < p.form_min_len:
                        continue
                    for piece in _form_pieces(seg, p):
                        piece = curves.smooth(curves.resample(piece, 1.0), p.line_sigma, 1.0)
                        feats.append(Feat(S_FORMLINE, 'line', piece, meta=dict(level=float(level))))
                        n_f += 1
    log(f'  contours: {n_c} (interval {iv:g} m{", index contours on" if use_index else ""}), form lines: {n_f}'
        + (f'; {n_big} low flat hill(s) drawn larger' if n_big else '')
        + (f'; {n_close} form line ring(s) left out: close to a contour on ground that is not steep' if (p.form_lines and n_close) else ''))

    # ---- small landforms as point symbols ---------------------------------
    if points_fn is not None:
        loops = np.zeros(dtm.shape, np.uint8)
        for q in small_loops:
            c, r = grid.frac_cr(q[:, 0], q[:, 1])
            cv2.fillPoly(loops, [np.round(np.column_stack([c, r])).astype(np.int32)], 1)
        ex = loops.astype(bool) if exclude is None else (exclude | loops.astype(bool))
        pts = points_fn(ex)
    else:
        pts = _point_landforms(dtm, grid, p, exclude, small_loops, log)
    feats += pts
    return feats, dict(z_smooth=z_s, wgrid=wgrid, slope=slope)


def _domes(z, h):
    """Height of each cell above the surface 'flooded' from h below the peaks
    (morphological h-dome).  Values are in [0, h]."""
    rec = morphology.reconstruction(z - h, z, method='dilation')
    return (z - rec).astype(np.float32)


def _point_landforms(dtm, grid: Grid, p: TerrainParams, exclude, small_loops, log):
    res = grid.res
    z = ndi.gaussian_filter(dtm, 0.5 / res, mode='nearest').astype(np.float32)
    feats = []
    loops_mask = np.zeros(z.shape, np.uint8)
    for q in small_loops:
        c, r = grid.frac_cr(q[:, 0], q[:, 1])
        cv2.fillPoly(loops_mask, [np.round(np.column_stack([c, r])).astype(np.int32)], 1)
    ex = loops_mask.astype(bool)
    if exclude is not None:
        ex |= exclude
    cell = res * res
    counts = {}
    for sign, kind in ((1, 'hill'), (-1, 'hole')):
        hmax = 2.0
        d = _domes(sign * z, hmax)
        lab, n = ndi.label(d > 0.3)
        if n == 0:
            continue
        idx = np.arange(1, n + 1)
        peak = ndi.maximum(d, lab, idx)
        area = ndi.sum(np.ones_like(d), lab, idx) * cell
        pos = ndi.maximum_position(d, lab, idx)
        sl = ndi.find_objects(lab)
        for i in range(n):
            h = float(peak[i]); a = float(area[i])
            r, c = pos[i]
            if ex[r, c] or a < 3.0:
                continue
            if kind == 'hill':
                if h < p.knoll_min_height or a > p.knoll_max_area:
                    continue
            else:
                if h < p.depression_min_depth or a > p.depression_max_area:
                    continue
            # shape of the upper half of the feature
            m = (lab[sl[i]] == i + 1) & (d[sl[i]] > 0.5 * h)
            rr, cc = np.nonzero(m)
            if len(rr) < 3:
                continue
            cy, cx = rr.mean() + sl[i][0].start, cc.mean() + sl[i][1].start
            yy = rr - rr.mean(); xx = cc - cc.mean()
            cov = np.cov(np.vstack([xx, -yy])) + np.eye(2) * 1e-6      # y up
            ev, evec = np.linalg.eigh(cov)
            major, minor = 4 * np.sqrt(ev[1]) * res, 4 * np.sqrt(ev[0]) * res
            ang = float(np.degrees(np.arctan2(evec[1, 1], evec[0, 1])))
            # steepness: reject very gentle swells
            if h / max(minor, 1.0) < 0.12:
                continue
            x, y = grid.to_world(cy, cx)
            if kind == 'hill':
                if major > 2.2 * minor and major > 7.0:
                    feats.append(Feat(S_ELONG_KNOLL, 'point', np.array([[x, y]]), angle=ang - 90.0))
                    counts['elongated knoll'] = counts.get('elongated knoll', 0) + 1
                else:
                    feats.append(Feat(S_KNOLL, 'point', np.array([[x, y]])))
                    counts['knoll'] = counts.get('knoll', 0) + 1
            else:
                if major > 3.5 * minor:
                    continue        # ditch-like
                if h >= p.pit_min_depth and a <= p.pit_max_area:
                    feats.append(Feat(S_PIT, 'point', np.array([[x, y]])))
                    counts['pit'] = counts.get('pit', 0) + 1
                else:
                    feats.append(Feat(S_DEPRESSION, 'point', np.array([[x, y]])))
                    counts['depression'] = counts.get('depression', 0) + 1
    log('  small landforms: ' + (', '.join(f'{v} {k}s' for k, v in counts.items()) or 'none'))
    return feats


# ---------------------------------------------------------------------------
# geometric point landforms: ring-and-plane test (method of the ChatGPT version)
# ---------------------------------------------------------------------------
_RING_ANGLES = np.linspace(0, 2 * np.pi, 24, endpoint=False)


def ground_reliability(L, grid: Grid, min_share=0.4, veg_ratio=1.0, wall_slope=1.2, wall_buffer=3.0):
    """Cells where the terrain model rests on real ground hits (fine grid).

    Under a dense thicket few pulses reach the ground and the lowest returns
    in the bushes may be taken as ground: an overgrown pit then looks like a
    bump.  Unreliable: less than `min_share` of the usual ground point density
    within 1.5 m, or a low-vegetation layer that is denser than the ground
    hits while the ground is thinner than usual.  Also unreliable: within
    `wall_buffer` of a near-vertical step (house walls left in the terrain
    model, retaining walls, cut banks), where rings find false pits."""
    gc = ndi.uniform_filter(L.ground_count.astype(np.float32), 3, mode='nearest')
    med = max(float(np.median(gc[gc > 0])) if (gc > 0).any() else 1.0, 1e-3)
    share = gc / med
    rel = share >= min_share
    if L.counts is not None:
        lowmid = (L.counts[1].astype(np.float32) + L.counts[2].astype(np.float32))
        gv = L.counts[0].astype(np.float32)
        ratio = ndi.uniform_filter(lowmid, 3) / (ndi.uniform_filter(gv, 3) + 0.5)
        f = max(1, int(round(L.vgrid.res / grid.res)))
        ratio = np.repeat(np.repeat(ratio, f, axis=0), f, axis=1)[:grid.ny, :grid.nx]
        if ratio.shape != share.shape:
            r2 = np.zeros(share.shape, np.float32); r2[:ratio.shape[0], :ratio.shape[1]] = ratio; ratio = r2
        rel &= ~((ratio > veg_ratio) & (share < 0.7))
    gy, gx = np.gradient(ndi.gaussian_filter(L.dtm, 0.5, mode='nearest'), grid.res)
    wall = np.hypot(gx, gy) > wall_slope
    wall = ndi.binary_opening(wall, iterations=1)
    if wall.any():
        rel &= ~ndi.binary_dilation(wall, iterations=max(1, int(round(wall_buffer / grid.res))))
    return rel


def ring_candidates(dtm, grid: Grid, sign, radii, min_relief, exclude=None, reliable=None, response_min=0.3,
                    max_n=60000, max_component=600.0, max_elong=3.5, pre_sigma=0.0):
    """Bumps (sign=+1) or holes (sign=-1) that stand out of their own
    surroundings.  For each local extreme of the local relief, rings of 24
    points are laid around it; a plane fitted to a ring stands for the
    undisturbed hillside.  Kept (smallest passing ring): relief to the plane
    at least `min_relief`, at least 70 % of the ring clearly lower/higher than
    the centre, an even ring, nothing of the opposite kind inside the ring
    (a knoll must not be the rim of a pit), not elongated (a ridge or a ditch
    is not a point), and resting on reliable ground hits."""
    res = grid.res
    z = (ndi.gaussian_filter(dtm, pre_sigma / res, mode='nearest') if pre_sigma > 0 else dtm).astype(np.float32)
    resp = sign * (z - ndi.gaussian_filter(z, 6.0 / res, mode='nearest'))
    k = max(3, int(round(2.0 / res)) | 1)
    cand = (resp == ndi.maximum_filter(resp, size=k)) & (resp > response_min)
    if exclude is not None:
        cand &= ~exclude
    if reliable is not None:
        cand &= reliable
    if max_component:
        lab, _ = ndi.label(resp > 0.25)
        size = np.bincount(lab.ravel()) * res * res
        cand &= (lab > 0) & (size[lab] <= max_component)
        del lab
    rr, cc = np.nonzero(cand)
    empty = dict(xy=np.zeros((0, 2)), relief=np.zeros(0), radius=np.zeros(0), enclosed=np.zeros(0), rim=np.zeros(0),
                 response=np.zeros(0), elong=np.zeros(0), rc=np.zeros((0, 2), int))
    if len(rr) == 0:
        return empty
    order = np.argsort(-resp[rr, cc])[:max_n]
    rr, cc = rr[order], cc[order]
    zc = z[rr, cc]
    n = len(rr)
    best_rel = np.zeros(n, np.float32); best_rad = np.zeros(n, np.float32)
    best_enc = np.zeros(n, np.float32); best_rim = np.zeros(n, np.float32)
    done = np.zeros(n, bool)
    relf = reliable.astype(np.float32) if reliable is not None else None
    for radius in radii:
        dx, dy = radius * np.cos(_RING_ANGLES), radius * np.sin(_RING_ANGLES)
        design = np.column_stack([dx, dy, np.ones(len(dx))])
        pinv = np.linalg.pinv(design)
        rows = rr[:, None] - dy[None, :] / res
        cols = cc[:, None] + dx[None, :] / res
        edge = ndi.map_coordinates(z, [rows.ravel(), cols.ravel()], order=1, mode='nearest').reshape(n, -1)
        coeff = edge @ pinv.T
        rim = np.std(edge - coeff @ design.T, axis=1)
        relief = sign * (zc - coeff[:, 2])
        around = sign * (zc[:, None] - (edge - coeff[:, :2] @ design[:, :2].T))
        enclosed = np.mean(around > 0.45 * min_relief, axis=1)
        ok = (~done) & (relief >= min_relief) & (rim < np.maximum(0.4, 0.6 * relief)) & (enclosed >= 0.7)
        if relf is not None and ok.any():
            sup = ndi.map_coordinates(relf, [rows.ravel(), cols.ravel()], order=0, mode='nearest').reshape(n, -1).mean(axis=1)
            ok &= sup >= 0.8
        # inside the ring: nothing that goes the other way (a knoll on the rim of a pit, a pit beside a spoil heap)
        if ok.any():
            idx = np.flatnonzero(ok)
            for rf in (0.35, 0.7):
                d2x, d2y = rf * dx, rf * dy
                inner = ndi.map_coordinates(z, [(rr[idx, None] - d2y[None, :] / res).ravel(), (cc[idx, None] + d2x[None, :] / res).ravel()],
                                            order=1, mode='nearest').reshape(len(idx), -1)
                plane = coeff[idx, 2][:, None] + coeff[idx, 0][:, None] * d2x[None, :] + coeff[idx, 1][:, None] * d2y[None, :]
                bad = (sign * (inner - plane)).min(axis=1) < -0.3 * relief[idx]
                ok[idx[bad]] = False
        best_rel[ok], best_rad[ok], best_enc[ok], best_rim[ok] = relief[ok], radius, enclosed[ok], rim[ok]
        done |= ok
    idx = np.flatnonzero(done)
    # elongation of the strongest part of the response around each candidate
    elong = np.ones(len(idx), np.float32)
    for j, i in enumerate(idx):
        w = int(np.ceil(best_rad[i] / res))
        r0, r1, c0, c1 = max(rr[i] - w, 0), rr[i] + w + 1, max(cc[i] - w, 0), cc[i] + w + 1
        win = resp[r0:r1, c0:c1]
        yy, xx = np.nonzero(win > max(0.35, 0.4 * resp[rr[i], cc[i]]))
        if len(yy) >= 3:
            ev = np.linalg.eigvalsh(np.cov(np.vstack([xx, yy])) + np.eye(2) * 1e-6)
            elong[j] = float(np.sqrt(max(ev[1], 0.01) / max(ev[0], 0.1)))
    keep = elong <= max_elong
    idx, elong = idx[keep], elong[keep]
    x, y = grid.to_world(rr[idx], cc[idx])
    return dict(xy=np.column_stack([x, y]), relief=best_rel[idx], radius=best_rad[idx], enclosed=best_enc[idx],
                rim=best_rim[idx], response=resp[rr[idx], cc[idx]], elong=elong, rc=np.column_stack([rr[idx], cc[idx]]))


def fine_pits(dtm, grid: Grid, min_depth=0.45, exclude=None, reliable=None, min_side=0.25):
    """Small steep-sided pits on the 0.5 m terrain model (the ChatGPT pit test):
    rings of 1-2.5 m, at least `min_depth` below the ring plane, the half-depth
    hole 0.5-20 m2 and closed, not elongated."""
    c = ring_candidates(dtm, grid, -1, (1.0, 1.5, 2.0, 2.5), min_depth, exclude, reliable,
                        response_min=0.3, max_component=80.0, max_elong=2.8, pre_sigma=0.0)
    keep = c['relief'] / np.maximum(c['radius'], 0.5) >= min_side
    out = []
    res = grid.res
    for (x, y), rel, rad, (r, cc_) in zip(c['xy'][keep], c['relief'][keep], c['radius'][keep], c['rc'][keep]):
        k = int(np.ceil(3.0 / res))
        if r < k or cc_ < k or r + k >= dtm.shape[0] or cc_ + k >= dtm.shape[1]:
            continue
        local = dtm[r - k:r + k + 1, cc_ - k:cc_ + k + 1]
        low = local < dtm[r, cc_] + 0.5 * rel
        lab, _ = ndi.label(low)
        comp = lab == lab[k, k]
        area = comp.sum() * res * res
        if not (0.5 <= area <= 20.0) or comp[0].any() or comp[-1].any() or comp[:, 0].any() or comp[:, -1].any():
            continue
        out.append((float(x), float(y), float(rel), float(rad)))
    return out


def geometric_points(dtm, grid: Grid, exclude=None, reliable=None, knoll_min=1.0, depression_min=0.8, pit_min_depth=0.45,
                     spacing=10.0, log=print):
    """Point landforms by measurement alone: knolls and depressions on 1 m
    cells (rings of 2-7 m), split into pit / small depression like the ChatGPT
    version (narrow and steep-sided = pit), plus small steep pits on the
    0.5 m cells.  Only on reliable ground (see ground_reliability)."""
    f = max(1, int(round(1.0 / grid.res)))
    z1 = resize_mean(dtm, f).astype(np.float32) if f > 1 else dtm
    g1 = Grid(grid.x0, grid.y1, grid.res * f, z1.shape[1], z1.shape[0])
    sub = lambda m: (resize_mean(m.astype(np.float32), f) > 0.5) if (m is not None and f > 1) else m
    ex1 = (resize_mean(exclude.astype(np.float32), f) > 0.3) if (exclude is not None and f > 1) else exclude
    rel1 = sub(reliable)
    gy, gx = np.gradient(ndi.gaussian_filter(z1, 1.0), g1.res)
    slope = np.hypot(gx, gy)
    found = []
    for sign, mn in ((1, knoll_min), (-1, depression_min)):
        c = ring_candidates(z1, g1, sign, (2, 3, 4, 5, 7), mn, ex1, rel1)
        for (x, y), rel, rad, (r, cc_) in zip(c['xy'], c['relief'], c['radius'], c['rc']):
            if sign > 0:
                sym = S_KNOLL
            else:
                steep = float(np.percentile(slope[max(r - 3, 0):r + 4, max(cc_ - 3, 0):cc_ + 4], 85))
                sym = S_PIT if (rad <= 3 and steep > 0.55) else S_DEPRESSION
            found.append((float(rel), sym, x, y, float(rel) / mn))
    for x, y, rel, rad in fine_pits(dtm, grid, pit_min_depth, exclude, reliable):
        found.append((rel + 0.5, S_PIT, x, y, float(rel) / pit_min_depth))
    found.sort(key=lambda t: -t[0])
    kept, feats, cnt = [], [], {}
    for rel, sym, x, y, rk in found:
        if all((x - q[0]) ** 2 + (y - q[1]) ** 2 >= spacing ** 2 for q in kept):
            kept.append((x, y))
            feats.append(Feat(sym, 'point', np.array([[x, y]]), meta=dict(score=1.0 + rel, rank=0.7 * rk, source='geometric', relief=rel)))      # (measured ones were right less often than trained ones)
            cnt[sym] = cnt.get(sym, 0) + 1
    names = {S_KNOLL: 'knolls', S_DEPRESSION: 'small depressions', S_PIT: 'pits'}
    log('  point symbols (measured): ' + (', '.join(f'{v} {names[k]}' for k, v in cnt.items()) or 'none'))
    return feats
