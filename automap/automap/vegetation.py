"""Vegetation / land cover from LiDAR vegetation metrics -> smooth area objects."""
from __future__ import annotations
from dataclasses import dataclass

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage import measure

from . import curves
from .geo import Grid
from .terrain import Feat

S_OPEN, S_ROUGH_OPEN = 401000, 403000
S_SLOW, S_WALK, S_FIGHT = 406000, 408000, 410000
S_SETTLEMENT = 520004
S_UNDER = 407000           # vegetation: slow running, good visibility (undergrowth hatch)

FOREST, OPEN, ROUGH, SLOW, WALK, FIGHT, UNDER = 0, 1, 2, 3, 4, 5, 6


@dataclass
class VegParams:
    open_cover: float = 0.22       # canopy cover below this = open land
    cover_sigma: float = 4.0       # smoothing of canopy cover (m)
    rough_low_density: float = 0.04    # share of low vegetation hits above which open land is "rough"
    density_sigma: float = 2.5     # smoothing of understorey density (m)
    slow: float = 0.22             # understorey density thresholds
    walk: float = 0.38
    fight: float = 0.55
    shape_sigma: float = 1.4       # boundary generalisation (m); larger = rounder, less detail
    min_area: float = 60.0         # smallest patch (m2)
    min_open_area: float = 120.0
    min_hole: float = 80.0         # smallest hole kept inside a patch (m2)
    young_height: float = 6.0      # canopy lower than this with dense cover counts as thicket
    # --- 'height bands' method (the method of the ChatGPT version) ---
    hb_sigma: float = 2.0          # smoothing of the band counts before the shares are taken (m)
    hb_slow: float = 0.22          # obstruction share: returns 0.5-5 m among all returns below 5 m
    hb_walk: float = 0.43
    hb_fight: float = 0.66
    hb_open_height: float = 2.0    # open land: nothing (smoothed) higher than this ...
    hb_open_high: float = 0.08     # ... and less than this share of returns above 5 m
    hb_under_low: float = 0.22     # undergrowth (407): share of 0.5-2 m returns above this,
    hb_under_mid: float = 0.08     # ... 2-5 m below this, under a canopy
    hb_median: float = 5.0         # majority clean-up window (m)
    hb_min_patch: float = 30.0     # patches smaller than this are given to their neighbour (m2)


def metrics(L, p: VegParams):
    """Understorey density, canopy cover and low-vegetation density rasters
    on the vegetation grid of LidarLayers L."""
    res = L.vgrid.res
    cnt = L.counts
    # cast band by band: the 'high' band is not used here, and one float32
    # copy of all five is 320 MB for a big map
    g = cnt[0].astype(np.float32)
    low, mid, up = cnt[1].astype(np.float32), cnt[2].astype(np.float32), cnt[3].astype(np.float32)
    G = lambda a, s: ndi.gaussian_filter(a, s / res, mode='nearest')
    block = 0.4 * low + mid + 0.6 * up
    bs, gs = G(block, p.density_sigma), G(g, p.density_sigma)
    dens = bs / (bs + gs + 0.05)
    fc, fh = L.first_count.astype(np.float32), L.first_high.astype(np.float32)
    cover = G(fh, p.cover_sigma) / (G(fc, p.cover_sigma) + 0.05)
    # low vegetation density of the open ground only (trees next to a field must not count)
    om = (cover < p.open_cover).astype(np.float32)
    ls, gs2 = G((0.5 * low + mid + up) * om, 8.0), G(g * om, 8.0)
    lowd = ls / (ls + gs2 + 0.05)
    return dens, cover, lowd


def classify(L, p: VegParams, valid=None, water=None, fallback_chm=None):
    """Class raster on L.vgrid.  `valid`: cells with LiDAR data.  `water`:
    cells to leave unclassified.  `fallback_chm`: canopy height (m) raster used
    where there is no LiDAR."""
    dens, cover, lowd = metrics(L, p)
    cls = np.zeros(L.vgrid.shape, np.uint8)
    op = cover < p.open_cover
    cls[op & (lowd <= p.rough_low_density)] = OPEN
    cls[op & (lowd > p.rough_low_density)] = ROUGH
    forest = ~op
    cls[forest & (dens > p.slow)] = SLOW
    cls[forest & (dens > p.walk)] = WALK
    cls[forest & (dens > p.fight)] = FIGHT
    # thickets inside open land (bushes): dense low vegetation without canopy
    bush = op & (dens > p.walk) & (lowd > 0.25)
    cls[bush] = WALK
    if valid is not None and fallback_chm is not None:
        res = L.vgrid.res
        ch = ndi.gaussian_filter(fallback_chm.astype(np.float32), 1.0 / res)
        cov = ndi.gaussian_filter((fallback_chm > 3.0).astype(np.float32), p.cover_sigma / res)
        low_cov = ndi.gaussian_filter(((fallback_chm > 1.0) & (fallback_chm < p.young_height)).astype(np.float32), p.cover_sigma / res)
        fb = np.zeros_like(cls)
        fb[(cov < p.open_cover) & (low_cov < 0.3)] = OPEN
        fb[low_cov > 0.6] = SLOW
        cls = np.where(valid, cls, fb)
    elif valid is not None:
        cls[~valid] = FOREST
    if water is not None:
        cls[water] = FOREST
    return cls


def _outer_sign():
    """Sign of the signed area (world coordinates) of a ring that
    find_contours draws around a blob of high values."""
    f = np.zeros((9, 9), np.float32)
    f[3:6, 3:6] = 1.0
    c = measure.find_contours(f, 0.5)[0]
    return 1.0 if curves.ring_area(np.column_stack([c[:, 1], -c[:, 0]])) > 0 else -1.0


_OUTER_SIGN = _outer_sign()


def sieve(cls, min_cells, valid=None, iterations=3):
    """Give connected patches smaller than `min_cells` the class that most of
    their neighbours have."""
    cls = cls.copy()
    for _ in range(iterations):
        changed = False
        for c in np.unique(cls):
            lab, n = ndi.label(cls == c)
            if n == 0:
                continue
            size = np.bincount(lab.ravel())
            small = np.flatnonzero(size < min_cells)
            small = small[small > 0]
            if len(small) == 0:
                continue
            m = np.isin(lab, small)
            if valid is not None:
                m &= valid
            if not m.any():
                continue
            # neighbouring class: most common class in a 3x3 ring that is not c
            ring = ndi.binary_dilation(m) & ~m
            best = np.full(cls.shape, c, cls.dtype)
            score = np.zeros(cls.shape, np.float32)
            for k in np.unique(cls[ring]):
                if k == c:
                    continue
                s = ndi.uniform_filter((cls == k).astype(np.float32), 5)
                upd = m & (s > score)
                best[upd] = k; score[upd] = s[upd]
            ok = m & (best != c)
            if ok.any():
                cls[ok] = best[ok]
                changed = True
        if not changed:
            break
    return cls


def classify_bands(L, p: VegParams, valid=None, water=None):
    """Land cover by the method of the ChatGPT version: the share of all
    returns between 0.5 and 5 m among all returns below 5 m ('obstruction')
    gives the green classes; low canopy with few high returns is open land;
    a canopy with many 0.5-2 m returns but few 2-5 m returns is undergrowth
    (407).  Open land is then split into open (401) and rough open (403)."""
    if L.bands4 is None:
        raise ValueError('the point cloud layers have no height bands (made by an older version)')
    res = L.vgrid.res
    b = L.bands4.astype(np.float32)
    s = max(p.hb_sigma / res, 0.5)
    sm = np.stack([ndi.gaussian_filter(q, s, mode='nearest') for q in b])
    frac = sm / np.maximum(sm.sum(axis=0), 1.0)
    near = frac[0] + frac[1] + frac[2]
    obstruction = np.clip((frac[1] + frac[2]) / np.maximum(near, 0.05), 0, 1)
    k = max(3, int(round(3.0 / res)) | 1)
    canopy = ndi.median_filter(L.canopy_all, size=k)
    cls = np.full(canopy.shape, FOREST, np.uint8)
    cls[obstruction >= p.hb_slow] = SLOW
    cls[obstruction >= p.hb_walk] = WALK
    cls[obstruction >= p.hb_fight] = FIGHT
    op = (canopy < p.hb_open_height) & (frac[3] < p.hb_open_high)
    _, _, lowd = metrics(L, p)
    cls[op & (lowd <= p.rough_low_density)] = OPEN
    cls[op & (lowd > p.rough_low_density)] = ROUGH
    cls[(canopy >= p.hb_open_height) & (frac[1] > p.hb_under_low) & (frac[2] < p.hb_under_mid) & (obstruction < 0.65)] = UNDER
    # majority clean-up, then small patches to their neighbours
    km = max(3, int(round(p.hb_median / res)) | 1)
    votes = np.stack([ndi.uniform_filter((cls == c).astype(np.float32), km) for c in range(7)])
    cls = votes.argmax(axis=0).astype(np.uint8)
    cls = sieve(cls, max(1, int(round(p.hb_min_patch / res ** 2))), valid)
    if valid is not None:
        cls[~valid] = FOREST
    if water is not None:
        cls[water] = FOREST
    return cls


def mask_to_polygons(mask, grid: Grid, sigma, min_area, min_hole, frame_tol=None):
    """Smooth vectorisation of a boolean raster: Gaussian blur + marching
    squares at 0.5.  Returns list of (outer_ring, [holes]) in world coords;
    rings are closed (first point repeated)."""
    if not mask.any():
        return []
    res = grid.res
    f = ndi.gaussian_filter(mask.astype(np.float32), max(sigma / res, 0.5), mode='nearest')
    f = np.pad(f, 1, constant_values=0.0)
    rings = []
    for c in measure.find_contours(f, 0.5):
        if len(c) < 4 or not (abs(c[0] - c[-1]).max() < 1e-9):
            continue
        r = np.clip(c[:, 0] - 1, -0.5, grid.ny - 0.5)
        col = np.clip(c[:, 1] - 1, -0.5, grid.nx - 0.5)
        x, y = grid.to_world(r, col)
        xy = np.column_stack([x, y])
        a = curves.ring_area(xy)
        rings.append((xy, a))
    if not rings:
        return []
    # marching squares winds rings around high values one way and rings around
    # low values (holes) the other way
    outers, holes = [], []
    for xy, a in rings:
        if abs(a) < 1.0:
            continue
        if (a > 0) == (_OUTER_SIGN > 0):
            if abs(a) >= min_area:
                outers.append(xy)
        elif abs(a) >= min_hole:
            holes.append(xy)
    out = [(o, []) for o in outers]
    if holes and outers:
        cnts = [o.astype(np.float32).reshape(-1, 1, 2) for o in outers]
        areas = [abs(curves.ring_area(o)) for o in outers]
        for h in holes:
            pt = (float(h[0, 0]), float(h[0, 1]))
            best, best_a = -1, np.inf
            for k, cnt in enumerate(cnts):
                if areas[k] < best_a and cv2.pointPolygonTest(cnt, pt, False) >= 0:
                    best, best_a = k, areas[k]
            if best >= 0:
                out[best][1].append(h)
    return out


def _feats(mask, grid, sym, p: VegParams, min_area, tol=0.6):
    feats = []
    for outer, holes in mask_to_polygons(mask, grid, p.shape_sigma, min_area, p.min_hole):
        feats.append(Feat(sym, 'area', outer, holes=holes, closed=True, tol=tol))
    return feats


def build(cls, grid: Grid, p: VegParams, settlement=None, log=print):
    """Class raster -> area features.  Lighter classes extend underneath the
    darker ones so that no slivers appear between them."""
    res = grid.res
    if settlement is not None:
        cls = np.where(settlement, FOREST, cls)
    green1 = (cls == SLOW) | (cls == WALK) | (cls == FIGHT)
    green2 = (cls == WALK) | (cls == FIGHT)
    green3 = cls == FIGHT
    open_all = (cls == OPEN) | (cls == ROUGH)
    smooth_open = cls == OPEN
    # remove speckle before vectorising
    k = max(1, int(round(1.5 / res)))
    se = np.ones((2 * k + 1, 2 * k + 1), bool)
    grow = lambda m, other: m | (ndi.binary_dilation(m, se) & other)
    yellow = grow(open_all, green1)
    feats = []
    feats += _feats(yellow, grid, S_ROUGH_OPEN, p, p.min_open_area)
    feats += _feats(grow(smooth_open, green1), grid, S_OPEN, p, p.min_open_area)
    feats += _feats(green1, grid, S_SLOW, p, p.min_area)
    feats += _feats(green2, grid, S_WALK, p, p.min_area)
    feats += _feats(green3, grid, S_FIGHT, p, p.min_area)
    feats += _feats(cls == UNDER, grid, S_UNDER, p, p.min_area)
    tot = cls.size
    share = {n: float((cls == v).mean()) for n, v in (('open', OPEN), ('rough open', ROUGH), ('slow', SLOW), ('walk', WALK), ('fight', FIGHT), ('undergrowth', UNDER))}
    log('  land cover: ' + ', '.join(f'{k} {v:.0%}' for k, v in share.items()))
    return feats


def settlement_mask(building_mask, grid: Grid, buffer=18.0, min_area=4000.0, min_buildings=4):
    """Built-up areas (gardens, private ground) from building footprints."""
    if not building_mask.any():
        return np.zeros_like(building_mask)
    res = grid.res
    close = 22.0
    near = ndi.distance_transform_edt(~building_mask) * res < buffer        # houses + gardens
    grown = ndi.distance_transform_edt(~near) * res < close                  # closing: dilate ...
    m = ndi.distance_transform_edt(grown) * res > close                      # ... and erode
    m |= near
    lab, n = ndi.label(m)
    if n == 0:
        return m
    blab, nb = ndi.label(building_mask)
    out = np.zeros_like(m)
    for i in range(1, n + 1):
        comp = lab == i
        if comp.sum() * res * res < min_area:
            continue
        if len(np.unique(blab[comp & building_mask])) < min_buildings:
            continue
        out |= comp
    return out
