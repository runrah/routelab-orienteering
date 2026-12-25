"""LiDAR (LAS/LAZ) -> raster layers: terrain model and vegetation metrics."""
from __future__ import annotations
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage as ndi

from .geo import Grid, fill_holes

# ASPRS classes
C_UNCLASS, C_GROUND, C_LOWVEG, C_MEDVEG, C_HIGHVEG, C_BUILDING, C_NOISE, C_WATER = 1, 2, 3, 4, 5, 6, 7, 9
C_BRIDGE, C_HIGHNOISE = 17, 18

# height bins (m above ground) for the vegetation profile
BINS = (0.3, 1.0, 2.5, 5.0)        # -> 5 layers: <0.3, 0.3-1, 1-2.5, 2.5-5, >5


@dataclass
class LidarLayers:
    grid: Grid                    # DTM grid (fine)
    dtm: np.ndarray               # float32, holes filled
    ground_count: np.ndarray      # uint16 ground points per DTM cell (before filling)
    coverage: np.ndarray          # bool: DTM cells covered by the point cloud
    vgrid: Grid                   # vegetation grid (coarser)
    counts: np.ndarray            # (5, ny, nx) uint16 point counts per height bin
    chm: np.ndarray               # float32 canopy height (max veg height per cell)
    building: np.ndarray          # uint16 building-class points per veg cell
    water: np.ndarray             # uint16 water-class points per veg cell
    first_count: np.ndarray = None   # first returns per veg cell
    first_high: np.ndarray = None    # first returns higher than 3 m
    intensity: np.ndarray = None     # ground intensity 0..1 on the DTM grid
    bands4: np.ndarray = None        # (4, ny, nx) uint16 on vgrid: ALL returns (no noise) below 0.5 m, 0.5-2 m, 2-5 m, above 5 m
    canopy_all: np.ndarray = None    # float32 on vgrid: highest return of any class above the ground (m)
    info: dict = field(default_factory=dict)


@dataclass
class Cloud:
    """A point cloud that something else reads (automap.web: the browser); only its place is known here."""
    name: str
    bounds: tuple
    epsg: object = None


def _open(path):
    try:
        import laspy
    except ImportError as e:  # pragma: no cover
        raise SystemExit('The "laspy" package is required to read LAS/LAZ files: pip install "laspy[lazrs]"') from e
    try:
        return laspy.open(str(path))
    except Exception as e:
        if str(path).lower().endswith('.laz'):
            raise SystemExit(f'Cannot read {path}: {e}\nLAZ needs a decompression backend: pip install "laspy[lazrs]"') from e
        raise


def las_bounds(paths):
    b = None
    for p in paths:
        if isinstance(p, Cloud):
            bb = p.bounds
        else:
            with _open(p) as f:
                h = f.header
                bb = (h.mins[0], h.mins[1], h.maxs[0], h.maxs[1])
        b = bb if b is None else (min(b[0], bb[0]), min(b[1], bb[1]), max(b[2], bb[2]), max(b[3], bb[3]))
    return b


def _chunks(paths, chunk=4_000_000):
    for p in paths:
        with _open(p) as f:
            for pts in f.chunk_iterator(chunk):
                yield (np.asarray(pts.x), np.asarray(pts.y), np.asarray(pts.z, dtype=np.float32),
                       np.asarray(pts.classification), np.asarray(pts.return_number),
                       np.asarray(pts.intensity, dtype=np.float32))


def _acc(shape, r, c, w=None, dtype=np.float64):
    flat = r * shape[1] + c
    return np.bincount(flat, weights=w, minlength=shape[0] * shape[1]).reshape(shape).astype(dtype)


def build_layers(paths, grid: Grid, veg_res=1.0, log=print) -> LidarLayers:
    ny, nx = grid.shape
    zsum = np.zeros((ny, nx), np.float64)
    zcnt = np.zeros((ny, nx), np.float64)
    anyc = np.zeros((ny, nx), np.float64)
    npts = 0
    isum = np.zeros((ny, nx), np.float64)
    for x, y, z, cl, rn, it in _chunks(paths):
        c, r = grid.cols_rows(x, y)
        ok = (c >= 0) & (c < nx) & (r >= 0) & (r < ny)
        npts += int(ok.sum())
        anyc += _acc((ny, nx), r[ok], c[ok])
        g = ok & (cl == C_GROUND)
        zsum += _acc((ny, nx), r[g], c[g], z[g])
        zcnt += _acc((ny, nx), r[g], c[g])
        isum += _acc((ny, nx), r[g], c[g], it[g])
    log(f'  {npts / 1e6:.1f} M points inside the map area')
    dtm, coverage, inten = ground_layers(grid, zsum, zcnt, anyc, isum)

    vgrid = grid.with_res(veg_res)
    vny, vnx = vgrid.shape
    counts = np.zeros((len(BINS) + 1, vny, vnx), np.float64)
    chm = np.zeros((vny, vnx), np.float32)
    bld = np.zeros((vny, vnx), np.float64)
    wat = np.zeros((vny, vnx), np.float64)
    fc = np.zeros((vny, vnx), np.float64)
    fh = np.zeros((vny, vnx), np.float64)
    b4 = np.zeros((4, vny, vnx), np.float64)
    call = np.zeros((vny, vnx), np.float32)
    for x, y, z, cl, rn, it in _chunks(paths):
        c, r = grid.cols_rows(x, y)
        ok = (c >= 0) & (c < nx) & (r >= 0) & (r < ny)
        x, y, z, cl, rn, c, r = x[ok], y[ok], z[ok], cl[ok], rn[ok], c[ok], r[ok]
        h = z - dtm[r, c]
        vc, vr = vgrid.cols_rows(x, y)
        vc = np.clip(vc, 0, vnx - 1); vr = np.clip(vr, 0, vny - 1)
        bld += _acc((vny, vnx), vr[cl == C_BUILDING], vc[cl == C_BUILDING])
        wat += _acc((vny, vnx), vr[cl == C_WATER], vc[cl == C_WATER])
        veg = (cl == C_GROUND) | (cl == C_LOWVEG) | (cl == C_MEDVEG) | (cl == C_HIGHVEG) | ((cl == C_UNCLASS) & (h < 5.0))
        veg &= (h > -1.0) & (h < 60.0)
        b = np.digitize(h, BINS)
        b[cl == C_GROUND] = 0
        for i in range(len(BINS) + 1):
            m = veg & (b == i)
            counts[i] += _acc((vny, vnx), vr[m], vc[m])
        m = veg & (cl != C_GROUND) & (cl != C_UNCLASS)
        flat = vr[m] * vnx + vc[m]
        np.maximum.at(chm.reshape(-1), flat, h[m])
        f1 = veg & (rn == 1)
        fc += _acc((vny, vnx), vr[f1], vc[f1])
        f1 &= h > 3.0
        fh += _acc((vny, vnx), vr[f1], vc[f1])
        # the way the ChatGPT version measures vegetation: every return except noise, by height band
        a = (cl != C_NOISE) & (cl != C_HIGHNOISE) & (h > -2.0) & (h < 80.0)
        bb = np.digitize(h, (0.5, 2.0, 5.0))
        for i in range(4):
            m = a & (bb == i)
            b4[i] += _acc((vny, vnx), vr[m], vc[m])
        np.maximum.at(call.reshape(-1), vr[a] * vnx + vc[a], h[a])
    return assemble(grid, vgrid, dtm, coverage, inten, zcnt, counts, chm, bld, wat, fc, fh, b4, call, npts)


def ground_layers(grid: Grid, zsum, zcnt, anyc, isum):
    """Terrain model, covered cells and ground intensity from the sums over the points of each terrain cell:
    height, number and intensity of the ground points, and the number of all points."""
    ny, nx = grid.shape
    # light normalised smoothing: interpolates single empty cells and averages noise
    s = 0.6
    num = ndi.gaussian_filter(zsum, s, mode='constant')
    den = ndi.gaussian_filter(zcnt, s, mode='constant')
    valid = den > 0.25
    dtm = np.zeros((ny, nx), np.float32)
    dtm[valid] = (num[valid] / den[valid]).astype(np.float32)
    k = max(1, int(round(3.0 / grid.res)))
    coverage = ndi.binary_closing(anyc > 0, iterations=k, border_value=0) if anyc.any() else anyc > 0
    coverage = ndi.binary_opening(coverage, iterations=k)
    dtm = fill_holes(dtm, valid)
    # ground intensity, normalised to 0..1 (roads and paths show up in it)
    inum = ndi.gaussian_filter(isum, s, mode='constant')
    inten = np.zeros((ny, nx), np.float32)
    inten[valid] = (inum[valid] / den[valid]).astype(np.float32)
    if valid.any():
        lo, hi = np.percentile(inten[valid][::7], [2, 98])
        inten = np.clip((inten - lo) / max(hi - lo, 1e-6), 0, 1)
    inten = fill_holes(inten, valid, max_sigma=4.0)
    return dtm, coverage, inten


def assemble(grid, vgrid, dtm, coverage, inten, zcnt, counts, chm, bld, wat, fc, fh, b4, call, npts) -> LidarLayers:
    chm = np.clip(chm, 0, None)
    return LidarLayers(grid, dtm, np.minimum(zcnt, 65535).astype(np.uint16), coverage, vgrid,
                       np.minimum(counts, 65535).astype(np.uint16), chm,
                       np.minimum(bld, 65535).astype(np.uint16), np.minimum(wat, 65535).astype(np.uint16),
                       np.minimum(fc, 65535).astype(np.uint16), np.minimum(fh, 65535).astype(np.uint16),
                       inten, np.minimum(b4, 65535).astype(np.uint16), np.clip(call, 0, None), dict(points=npts))
