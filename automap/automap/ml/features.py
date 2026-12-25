"""Features shared by training and map generation.

Three kinds of things are learned from existing maps:
  * point symbols   - candidates (every small bump / hole in the terrain model)
                      are classified as knoll, boulder, depression, pit or nothing
  * road classes    - a piece of road/path centre line gets a class from what
                      the LiDAR shows across it
  * land cover      - every 1 m cell gets a class from the vegetation profile
                      around it, looked at on several scales
"""
from __future__ import annotations
import zlib

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage import morphology

from .. import curves
from ..geo import Grid, sample

# ---------------------------------------------------------------------------
# spatial train / validation / test split
# ---------------------------------------------------------------------------
BLOCK = 250.0          # metres


def split_of(name, x, y, fractions=(0.70, 0.15)):
    """0 = train, 1 = validation, 2 = test.  Whole 250 m blocks go to one
    set, so the test set is ground the model has never seen."""
    x = np.atleast_1d(x); y = np.atleast_1d(y)
    out = np.empty(len(x), np.int8)
    bx = np.floor(x / BLOCK).astype(np.int64); by = np.floor(y / BLOCK).astype(np.int64)
    cache = {}
    for i, key in enumerate(zip(bx.tolist(), by.tolist())):
        v = cache.get(key)
        if v is None:
            u = (zlib.crc32(f'{name}/{key[0]}/{key[1]}'.encode()) % 100000) / 100000.0
            v = 0 if u < fractions[0] else 1 if u < fractions[0] + fractions[1] else 2
            cache[key] = v
        out[i] = v
    return out


# ---------------------------------------------------------------------------
# point symbols
# ---------------------------------------------------------------------------
POINT_FEATURES = ['height', 'area', 'area_half', 'major', 'minor', 'elong', 'steep', 'volume',
                  'rel3', 'rel6', 'rel12', 'slope', 'rough', 'ground_density', 'understorey', 'chm',
                  'intensity', 'intensity_rel', 'neighbours', 'dome']
MIN_HEIGHT = 0.20
RING_RADII = (1.5, 2.5, 4.0, 6.0)
POINT_FEATURES += [f'{n}_{r:g}' for r in RING_RADII for n in ('ring_relief', 'ring_enclosed', 'ring_uneven')]
_ANG = np.linspace(0, 2 * np.pi, 24, endpoint=False)
# what a mapper reads off an SVF image: how enclosed the spot is all the way round (see automap/svf.py)
from ..svf import SKY_FEATURES, point_features as _sky_point_features
POINT_FEATURES += SKY_FEATURES


def ring_features(dtm, res, rows, cols, sign):
    """Ring-and-plane measures at candidate cells: for each radius a ring of 24
    points is laid around the candidate and a plane is fitted to it (the
    hillside without the feature).  Per radius: relief of the centre above
    that plane, share of the ring clearly lower than the centre, unevenness
    of the ring.  (n, 3 * len(RING_RADII)) float32."""
    n = len(rows)
    out = np.zeros((n, 3 * len(RING_RADII)), np.float32)
    if n == 0:
        return out
    zc = ndi.map_coordinates(dtm, [rows.astype(np.float64), cols.astype(np.float64)], order=1, mode='nearest')
    for i, radius in enumerate(RING_RADII):
        dx, dy = radius * np.cos(_ANG), radius * np.sin(_ANG)
        design = np.column_stack([dx, dy, np.ones(len(dx))])
        pinv = np.linalg.pinv(design)
        rr = rows[:, None] - dy[None, :] / res
        cc = cols[:, None] + dx[None, :] / res
        edge = ndi.map_coordinates(dtm, [rr.ravel(), cc.ravel()], order=1, mode='nearest').reshape(n, -1)
        coeff = edge @ pinv.T
        relief = sign * (zc - coeff[:, 2])
        around = sign * (zc[:, None] - (edge - coeff[:, :2] @ design[:, :2].T))
        out[:, 3 * i] = relief
        out[:, 3 * i + 1] = np.mean(around > np.maximum(0.15, 0.45 * relief[:, None]), axis=1)
        out[:, 3 * i + 2] = np.std(edge - coeff @ design.T, axis=1)
    return out


def _mean_ground(L):
    """Average number of ground points per terrain cell (LiDAR campaigns differ in density)."""
    v = getattr(L, '_mean_ground', None)
    if v is None:
        v = max(float(L.ground_count[::4, ::4].mean()), 1e-3)
        L._mean_ground = v
    return v


def _ring_mean(z, r_px):
    """Mean of z over a disc of radius r (fast, via uniform filter)."""
    return ndi.uniform_filter(z, int(2 * r_px + 1), mode='nearest')


def _h_dome_at(zs, h, rk, ck, tile=0, overlap=256):
    """(zs - reconstruction(zs - h, zs, 'dilation'))[rk, ck] -- the "h-dome"
    height at the given cells.

    skimage's reconstruction sorts the whole raster and needs ~70 bytes per
    cell, i.e. ~4.5 GB for a 4 x 4 km map at 0.5 m.  With `tile` > 0 it is run
    on overlapping tiles of that size instead, which needs that much for one
    tile only.  Tiles are not exact: the h-dome of a cell depends on how far
    the ground around it can be followed without dropping more than h, so a
    few per mille of the candidates on a tile seam come out lower than they
    should.  Default is the exact whole-raster version.
    """
    out = np.zeros(len(rk), np.float32)
    if len(rk) == 0:
        return out
    if not tile:
        rec = morphology.reconstruction(zs - h, zs, method='dilation')
        out[:] = (zs[rk, ck] - rec[rk, ck]).astype(np.float32)
        return out
    ny, nx = zs.shape
    step = max(int(tile) - 2 * overlap, 1)
    for r0 in range(0, ny, step):
        for c0 in range(0, nx, step):
            r1, c1 = min(r0 + step, ny), min(c0 + step, nx)
            m = (rk >= r0) & (rk < r1) & (ck >= c0) & (ck < c1)
            if not m.any():
                continue
            ra, rb = max(r0 - overlap, 0), min(r1 + overlap, ny)
            ca, cb = max(c0 - overlap, 0), min(c1 + overlap, nx)
            blk = np.ascontiguousarray(zs[ra:rb, ca:cb])
            rec = morphology.reconstruction(blk - h, blk, method='dilation')
            br, bc = rk[m] - ra, ck[m] - ca
            out[m] = (blk[br, bc] - rec[br, bc]).astype(np.float32)
            del blk, rec
    return out


def point_candidates(L, sign, dome_tile=0):
    """All bumps (sign=+1) or holes (sign=-1) of the terrain model that are at
    least MIN_HEIGHT high/deep.  Returns (xy (n,2), features (n,len(POINT_FEATURES))).

    The context rasters are only ever read at the candidate positions, so they
    are built one at a time and only the sampled values are kept; holding them
    all at once needs ~85 bytes per terrain cell, which is several GB for a
    4 x 4 km map.
    """
    g: Grid = L.grid
    res = g.res
    empty = (np.zeros((0, 2)), np.zeros((0, len(POINT_FEATURES)), np.float32))
    z = ndi.gaussian_filter(L.dtm, 0.5 / res, mode='nearest').astype(np.float32)
    zs = (sign * z) if sign < 0 else z
    del z
    # local relief: what sticks out of (or is sunk into) the surface smoothed over ~10 m.
    # Unlike a plain "dome" this also finds a knoll that sits on a slope or on a bigger hill.
    d = (zs - ndi.gaussian_filter(zs, 5.0 / res, mode='nearest')).astype(np.float32)
    lab, n = ndi.label(d > 0.10)
    if n == 0:
        return empty
    idx = np.arange(1, n + 1)
    peak = ndi.maximum(d, lab, idx)
    keep = peak >= MIN_HEIGHT
    # cells per blob, counted without a full-size raster of ones
    area = np.bincount(lab.ravel(), minlength=n + 1)[1:] * (res * res)
    keep &= (area >= 1.5) & (area <= 600.0)
    pos = np.array(ndi.maximum_position(d, lab, idx)).reshape(-1, 2)
    vol = ndi.sum(d, lab, idx) * res * res
    k = np.nonzero(keep)[0]
    if len(k) == 0:
        return empty
    # shape of the upper half of each kept blob.  Summed over the blob cells
    # only, in row blocks: the straightforward version needs a full-size table
    # of peak heights plus two full-size coordinate rasters.
    keep_lut = np.zeros(n + 1, bool); keep_lut[1:] = keep
    thr = np.zeros(n + 1, np.float32); thr[1:] = 0.5 * peak
    s0 = np.zeros(n + 1); sr = np.zeros(n + 1); sc = np.zeros(n + 1)
    srr = np.zeros(n + 1); scc = np.zeros(n + 1); src = np.zeros(n + 1)
    for r0 in range(0, d.shape[0], 1024):
        sl = slice(r0, min(r0 + 1024, d.shape[0]))
        bl = lab[sl]
        half = keep_lut[bl] & (d[sl] > thr[bl])
        if not half.any():
            continue
        hr, hc = np.nonzero(half)
        hl = bl[half]
        hr = hr.astype(np.float64) + r0; hc = hc.astype(np.float64)
        s0 += np.bincount(hl, minlength=n + 1)
        sr += np.bincount(hl, weights=hr, minlength=n + 1)
        sc += np.bincount(hl, weights=hc, minlength=n + 1)
        srr += np.bincount(hl, weights=hr * hr, minlength=n + 1)
        scc += np.bincount(hl, weights=hc * hc, minlength=n + 1)
        src += np.bincount(hl, weights=hr * hc, minlength=n + 1)
        del bl, half, hr, hc, hl
    del lab, d, keep_lut, thr
    s0 = s0[1:] + 1e-6
    mr, mc = sr[1:] / s0, sc[1:] / s0
    vrr = srr[1:] / s0 - mr * mr
    vcc = scc[1:] / s0 - mc * mc
    vrc = src[1:] / s0 - mr * mc
    tr, det = vrr + vcc, vrr * vcc - vrc * vrc
    disc = np.sqrt(np.maximum(tr * tr / 4 - det, 0))
    major = 4 * np.sqrt(np.maximum(tr / 2 + disc, 0)) * res + res
    minor = 4 * np.sqrt(np.maximum(tr / 2 - disc, 0)) * res + res
    area_half = s0 * res * res
    # where the kept candidates are
    rk, ck = pos[k, 0], pos[k, 1]
    xk, yk = g.to_world(rk, ck)
    xy = np.column_stack([xk, yk])
    vg = L.vgrid
    vck, vrk = vg.cols_rows(xk, yk)
    vck = np.clip(vck, 0, vg.nx - 1); vrk = np.clip(vrk, 0, vg.ny - 1)
    # context rasters: build, read at the candidates, drop again
    dome = _h_dome_at(zs, 2.5, rk, ck, dome_tile)
    rel = []
    for rad in (3.0, 6.0, 12.0):
        tmp = _ring_mean(zs, rad / res)
        rel.append(zs[rk, ck] - tmp[rk, ck])
        del tmp
    del zs
    zsm = ndi.gaussian_filter(L.dtm, 4.0 / res, mode='nearest')
    gy = np.gradient(zsm, res, axis=0)[rk, ck]
    gx = np.gradient(zsm, res, axis=1)[rk, ck]
    del zsm
    slope = np.hypot(gx, gy)
    tmp = ndi.uniform_filter(L.dtm, 5, mode='nearest')
    np.subtract(L.dtm, tmp, out=tmp); np.abs(tmp, out=tmp)
    tmp = ndi.uniform_filter(tmp, 9, mode='nearest')
    rough = tmp[rk, ck]; del tmp
    tmp = ndi.uniform_filter(L.ground_count.astype(np.float32), 5, mode='nearest')
    gd = tmp[rk, ck] / _mean_ground(L); del tmp
    inten_r = L.intensity if L.intensity is not None else np.zeros_like(L.dtm)
    inten = inten_r[rk, ck]
    tmp = ndi.uniform_filter(inten_r, 21, mode='nearest')
    irel = inten - tmp[rk, ck]; del tmp, inten_r
    # understorey share, on the coarser vegetation grid
    s13 = L.counts[1:4].sum(axis=0, dtype=np.float32)
    s04 = s13 + L.counts[0].astype(np.float32)
    tmp = ndi.uniform_filter(s13, 5); del s13
    und_num = tmp[vrk, vck]; del tmp
    tmp = ndi.uniform_filter(s04, 5); del s04
    und = und_num / (tmp[vrk, vck] + 0.05); del tmp
    tmp = ndi.uniform_filter(L.chm, 5)
    chm = tmp[vrk, vck]; del tmp
    # neighbours: other candidates within 15 m (broken ground, spoil heaps ...)
    from scipy.spatial import cKDTree
    t = cKDTree(xy)
    nb = np.array([len(v) - 1 for v in t.query_ball_point(xy, 15.0)], np.float32)
    F = np.column_stack([
        peak[k], area[k], area_half[k], major[k], minor[k], major[k] / minor[k], peak[k] / np.maximum(minor[k], res), vol[k],
        rel[0], rel[1], rel[2], slope, rough, gd,
        und, chm, inten, irel, nb, dome]).astype(np.float32)
    F = np.column_stack([F, ring_features(L.dtm, res, np.asarray(rk), np.asarray(ck), sign)])
    F = np.column_stack([F, _sky_point_features(L.dtm, g, np.asarray(rk), np.asarray(ck), sign)])
    return xy, F


def match_points(cand_xy, cand_height, map_xy, radius=8.0):
    """Index of the candidate that a mapped symbol stands for (-1 = none):
    the highest candidate within `radius`, nearer ones preferred."""
    from scipy.spatial import cKDTree
    out = np.full(len(map_xy), -1, np.int64)
    if len(cand_xy) == 0 or len(map_xy) == 0:
        return out
    t = cKDTree(cand_xy)
    taken = set()
    for i, p in enumerate(map_xy):
        ids = t.query_ball_point(p, radius)
        best, bs = -1, -1e9
        for j in ids:
            if j in taken:
                continue
            s = cand_height[j] - 0.08 * np.hypot(*(cand_xy[j] - p))
            if s > bs:
                best, bs = j, s
        if best >= 0:
            out[i] = best
            taken.add(best)
    return out


# ---------------------------------------------------------------------------
# roads and paths
# ---------------------------------------------------------------------------
_OFF_I = np.arange(-7.0, 7.01, 1.0)
_OFF_Z = np.array([-5.0, -4, -3, -2, -1, 1, 2, 3, 4, 5])
ROAD_FEATURES = ([f'int{o:+.0f}' for o in _OFF_I] + [f'dz{o:+.0f}' for o in _OFF_Z] + [f'veg{o:+.0f}' for o in _OFF_I]
                 + ['int_centre', 'int_std_along', 'cover', 'ground_density', 'straightness', 'slope_along', 'length'])
ROAD_CLASSES = ['wide road', 'road', 'track', 'footpath', 'small path', 'indistinct path', 'ride']
PIECE = 120.0


def line_pieces(xy, piece=PIECE):
    q = curves.resample(xy, 3.0)
    n = max(1, int(round(curves.length(q) / piece)))
    step = int(np.ceil(len(q) / n))
    return [q[i:i + step + 1] for i in range(0, len(q) - 1, step) if len(q[i:i + step + 1]) >= 4]


def road_features(q, L, veg_block):
    """Features of one piece of centre line (already resampled to 3 m)."""
    g = L.grid
    t = np.gradient(q, axis=0)
    n = np.column_stack([-t[:, 1], t[:, 0]])
    n /= (np.hypot(n[:, 0], n[:, 1])[:, None] + 1e-12)

    def prof(arr, grid, offs, order=1):
        return np.array([sample(grid, arr, q[:, 0] + o * n[:, 0], q[:, 1] + o * n[:, 1], order) for o in offs])
    pi = prof(L.intensity, g, _OFF_I)
    # a line drawn by hand may be a few metres off: look both ways, sorted so that the
    # feature does not depend on the drawing direction
    med = np.median(pi, axis=1)
    far = 0.5 * (med[:2].mean() + med[-2:].mean())
    a = med - far
    zc = sample(g, L.dtm, q[:, 0], q[:, 1])
    pz = np.median(np.abs(prof(L.dtm, g, _OFF_Z) - zc), axis=1)
    pv = prof(veg_block, L.vgrid, _OFF_I, 0).mean(axis=1)

    def sym(v):          # make symmetric: (left+right)/2 and |left-right|/2 would double the count; keep order-free
        return np.concatenate([np.minimum(v, v[::-1])[:len(v) // 2 + len(v) % 2], np.maximum(v, v[::-1])[:len(v) // 2]])
    c, r = L.vgrid.cols_rows(q[:, 0], q[:, 1])
    c = np.clip(c, 0, L.vgrid.nx - 1); r = np.clip(r, 0, L.vgrid.ny - 1)
    fc, fh = L.first_count[r, c].astype(np.float32).sum(), L.first_high[r, c].astype(np.float32).sum()
    c2, r2 = g.cols_rows(q[:, 0], q[:, 1])
    c2 = np.clip(c2, 0, g.nx - 1); r2 = np.clip(r2, 0, g.ny - 1)
    length = curves.length(q)
    extra = [med[len(med) // 2], float(np.std(pi[len(_OFF_I) // 2])), fh / (fc + 1.0), float(L.ground_count[r2, c2].mean()) / _mean_ground(L),
             float(np.hypot(*(q[-1] - q[0])) / max(length, 1e-6)), float(abs(zc[-1] - zc[0]) / max(length, 1e-6)), length]
    return np.concatenate([sym(a), sym(pz), sym(pv), extra]).astype(np.float32)


def veg_block_raster(L):
    """1 where vegetation 0.3-5 m was hit in a 1 m cell."""
    return (L.counts[1:4].sum(axis=0) > 0).astype(np.float32)


# ---------------------------------------------------------------------------
# land cover
# ---------------------------------------------------------------------------
VEG_SCALES = (2.0, 5.0, 12.0)
VEG_FEATURES = ([f'{n}_{s:g}' for s in VEG_SCALES for n in ('under', 'low', 'cover', 'high', 'ground')]
                + ['chm_1', 'chm_5', 'chm_std', 'chm_max9', 'intensity', 'int_std'])


def veg_feature_channels(L):
    """The VEG_FEATURES rasters of L.vgrid, yielded one at a time (float32).

    One raster at a time instead of the whole (len(VEG_FEATURES), ny, nx)
    stack: for a 4 x 4 km map the stack is ~1.3 GB, and building it with
    np.stack(list) needs three copies of it at once.
    """
    res = L.vgrid.res
    cnt = L.counts
    G = lambda a, s: ndi.gaussian_filter(a, s / res, mode='nearest')
    g = cnt[0].astype(np.float32)
    gnorm = max(float(g.mean()), 1e-3)          # point density differs between LiDAR campaigns
    fc, fh = L.first_count.astype(np.float32), L.first_high.astype(np.float32)
    for s in VEG_SCALES:
        gs = G(g, s)
        ls, ms = G(cnt[1].astype(np.float32), s), G(cnt[2].astype(np.float32), s)
        us, hs = G(cnt[3].astype(np.float32), s), G(cnt[4].astype(np.float32), s)
        block = 0.4 * ls + ms + 0.6 * us
        yield block / (block + gs + 0.05)
        del block
        yield (ls + ms) / (ls + ms + gs + 0.05)
        yield G(fh, s) / (G(fc, s) + 0.05)
        yield hs / (hs + us + ms + ls + gs + 0.05)
        yield gs / gnorm
        del gs, ls, ms, us, hs
    del g, fc, fh
    chm = L.chm
    m5 = G(chm, 5.0)
    yield G(chm, 1.0)
    yield m5
    yield np.sqrt(np.maximum(G(chm * chm, 5.0) - m5 * m5, 0))
    del m5
    yield ndi.maximum_filter(chm, 9)
    f = max(1, int(round(res / L.grid.res)))
    it = L.intensity
    it = it[:L.vgrid.ny * f, :L.vgrid.nx * f].reshape(L.vgrid.ny, f, L.vgrid.nx, f).mean(axis=(1, 3))
    i3 = G(it, 3.0)
    yield i3
    yield np.sqrt(np.maximum(G(it * it, 3.0) - i3 * i3, 0))


def veg_features(L):
    """(n_features, ny, nx) float32 on L.vgrid: the vegetation profile seen
    through windows of 2, 5 and 12 m."""
    out = None
    for i, ch in enumerate(veg_feature_channels(L)):
        if out is None:
            out = np.empty((len(VEG_FEATURES),) + ch.shape, np.float32)
        out[i] = ch
    return out




# ---------------------------------------------------------------------------
# marsh
# ---------------------------------------------------------------------------
MARSH_TERRAIN = ['tpi_10', 'tpi_30', 'tpi_60', 'slope_3', 'slope_10', 'curvature_3', 'water_pts']
# where water stands: depth below the rim of the hollow the cell lies in (the level water would rise to before it
# runs off), height above the lowest ground nearby, how level the ground is, and how dark the ground returns are
MARSH_TERRAIN += ['sink_depth', 'sink_depth_20', 'above_low_40', 'above_low_120', 'level_15', 'ground_dark']
# FOT / GeoDanmark, when it is there (missing values otherwise): the model learns from the maps how far to trust it
FOT_FEATURES = ['fot_wet', 'fot_water_dist', 'fot_forest']
OSM_FEATURES = ['osm_wet', 'osm_water_dist', 'osm_forest']     # the same from OpenStreetMap (kept apart: OSM is mapped differently)
FOT_MISSING_SHARE = 0.25     # share of the training cells that are shown without FOT, so that maps without it work too


def fot_channels(L, feats, source='fot'):
    """FOT_FEATURES rasters on L.vgrid (all NaN without FOT): wet areas
    (vaadomraade, smoothed 3 m), distance to lakes and watercourses (capped
    150 m), forest outline (skov)."""
    from .. import fot as FOT
    vg = L.vgrid
    feats = [f for f in (feats or []) if (f.attrs.get('source') == 'osm') == (source == 'osm')]
    if not feats:
        for _ in FOT_FEATURES:
            yield np.full(vg.shape, np.nan, np.float32)
        return
    wet = FOT.rasterize(feats, vg, ('marsh',)).astype(np.float32)
    yield ndi.gaussian_filter(wet, 3.0 / vg.res)
    water = FOT.rasterize(feats, vg, ('water',))
    m = np.zeros(vg.shape, np.uint8)
    for f in feats:
        if f.kind == 'line' and FOT.LAYER_ROLES.get(f.layer.lower()) == 'stream':
            c, r = vg.frac_cr(f.xy[:, 0], f.xy[:, 1])
            cv2.polylines(m, [np.round(np.column_stack([c, r])).astype(np.int32)], False, 1, 1)
    yield np.minimum(ndi.distance_transform_edt(~(water | m.astype(bool))) * vg.res, 150.0).astype(np.float32)
    yield FOT.rasterize(feats, vg, ('forest',)).astype(np.float32)


def sink_depth(z, edge=None):
    """How far each cell lies below the level at which its hollow would spill
    (0 outside hollows).  `edge`: cells where water can leave (default: the
    border of the raster)."""
    from skimage.morphology import reconstruction
    seed = np.full(z.shape, float(z.max()), np.float32)
    if edge is None:
        edge = np.zeros(z.shape, bool)
        edge[0], edge[-1], edge[:, 0], edge[:, -1] = True, True, True, True
    seed[edge] = z[edge]
    filled = reconstruction(seed, z, method='erosion').astype(np.float32)
    return filled - z
from ..ortho import FEATURES as ORTHO_FEATURES, feature_channels as _ortho_channels
MARSH_FEATURES = list(VEG_FEATURES) + MARSH_TERRAIN + FOT_FEATURES + OSM_FEATURES + ORTHO_FEATURES
VEG_MODEL_FEATURES = list(VEG_FEATURES) + ORTHO_FEATURES
OPTIONAL_GROUPS = {'fot': FOT_FEATURES, 'osm': OSM_FEATURES, 'ortho': ORTHO_FEATURES}      # inputs a map may not have


def marsh_feature_channels(L, fot=None, ortho=None):
    """Vegetation profile plus where water collects: position in the terrain
    (below the surroundings on 10, 30, 60 m), flatness, curvature, and water-
    class returns.  One raster at a time, on L.vgrid."""
    yield from veg_feature_channels(L)
    vg = L.vgrid
    f = max(1, int(round(vg.res / L.grid.res)))
    z = L.dtm[:vg.ny * f, :vg.nx * f].reshape(vg.ny, f, vg.nx, f).mean(axis=(1, 3)).astype(np.float32)
    res = vg.res
    G = lambda a, s: ndi.gaussian_filter(a, s / res, mode='nearest')
    for s in (10.0, 30.0, 60.0):
        yield z - G(z, s)
    for s in (3.0, 10.0):
        gy, gx = np.gradient(G(z, s), res)
        yield np.hypot(gx, gy)
    yield ndi.laplace(G(z, 3.0)) / res ** 2
    yield G(L.water.astype(np.float32), 3.0)
    # hollows are filled on 2 m cells of the lightly smoothed ground (single low cells and ditches should not decide)
    k = max(1, int(round(2.0 / res)))
    zc = G(z, 1.5)[:vg.ny // k * k, :vg.nx // k * k].reshape(vg.ny // k, k, vg.nx // k, k).mean(axis=(1, 3))
    sd = np.clip(sink_depth(zc), 0, 3.0)
    sd = cv2.resize(sd, (vg.nx, vg.ny), interpolation=cv2.INTER_LINEAR)
    yield sd
    yield G(sd, 20.0)
    for s in (40.0, 120.0):
        n = max(3, int(round(s / (res * k))) | 1)
        low = ndi.minimum_filter(zc, size=n, mode='nearest')
        yield np.clip(z - cv2.resize(ndi.uniform_filter(low, n, mode='nearest'), (vg.nx, vg.ny), interpolation=cv2.INTER_LINEAR), -1, 10)
    m = G(z, 15.0)
    yield np.sqrt(np.maximum(G(z * z, 15.0) - m * m, 0))
    if L.intensity is not None:
        it = L.intensity[:vg.ny * f, :vg.nx * f].reshape(vg.ny, f, vg.nx, f).mean(axis=(1, 3)).astype(np.float32)
        yield G(it, 4.0)
    else:
        yield np.full(z.shape, 0.5, np.float32)
    yield from fot_channels(L, fot)
    yield from fot_channels(L, fot, 'osm')
    yield from _ortho_channels(ortho, L.vgrid)


def model_channels(L, names, fot=None, ortho=None):
    """The rasters for a model's feature list `names` (in that order), built
    one at a time; only the requested ones are kept.  Unknown names (from a
    newer program version) raise ValueError."""
    want = set(names)
    have = {}
    order = list(VEG_FEATURES) + MARSH_TERRAIN + FOT_FEATURES + OSM_FEATURES + ORTHO_FEATURES
    if not want <= set(order):
        raise ValueError('model made with measurements this program does not know: ' + ', '.join(sorted(want - set(order))))
    need_terrain = bool(want & set(MARSH_TERRAIN + FOT_FEATURES + OSM_FEATURES + ORTHO_FEATURES))
    gen = marsh_feature_channels(L, fot, ortho) if need_terrain else veg_feature_channels(L)
    for n, ch in zip(order, gen):
        if n in want:
            have[n] = ch
        if len(have) == len(want):
            break
    return [have[n] for n in names]
