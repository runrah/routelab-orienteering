"""Build training data: LiDAR layers + labels from an existing map, on one grid.

    python -m automap.ml.dataset --maps maps --laz data/laz --out dataset [--mapmagic data/mapmagic]

For every .ocd map that contains a 1.203 "cut" area, the LAZ tiles covering
that area are gridded once (this is the slow part) and stored together with
the map content as <out>/<map name>.npz.

With --mapmagic (or --fot) the FOT / GeoDanmark vector data (FOT_*.zip, *.dxf,
*.gpkg) found in those folders is matched to the maps by position and kept
next to each sample as <map name>.fot.npz; the road model then learns on the
FOT centre lines.  Adding it later needs no LAZ:

    python -m automap.ml.dataset --maps maps --out dataset --relabel --mapmagic data/mapmagic
"""
from __future__ import annotations
import argparse
import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import lidar
from ..geo import Grid
from . import mapdata

TILE_RE = re.compile(r'_1km_(\d+)_(\d+)\.(laz|las)$', re.I)


def find_tiles(laz_dirs):
    """{(north_km, east_km): path} for DHM style tile names ..._1km_6190_722.laz"""
    from ..pipeline import _laz_ok
    want = '.laz' if _laz_ok() else '.las'
    tiles = {}
    for d in laz_dirs:
        for p in sorted(Path(d).rglob('*')):
            m = TILE_RE.search(p.name)
            if m:
                key = (int(m.group(1)), int(m.group(2)))
                if key not in tiles or p.suffix.lower() == want:
                    tiles[key] = p
    return tiles


@dataclass
class Sample:
    """One map area: LiDAR layers and labels."""
    name: str
    L: lidar.LidarLayers
    cover: np.ndarray            # bool on L.vgrid: LiDAR available and inside the cut
    veg: np.ndarray              # uint8 on L.vgrid (mapdata classes, 255 = ignore)
    points: list                 # (label, x, y)
    lines: list                  # (label, xy)
    scale: float = 10000.0
    under: np.ndarray = None     # uint8 on L.vgrid: undergrowth hatch 0 none, 1 slow (407), 2 walk (409)
    marsh: np.ndarray = None     # uint8 on L.vgrid: 0 none, 1 marsh (308/307), 2 indistinct marsh (310)
    fot: list = None             # FOT / GeoDanmark features around the map (dxf.Feature), if they were supplied
    osm: list = None             # OpenStreetMap features around the map, if they were supplied
    ortho: object = None         # ortho photo on L.vgrid (see automap/ortho.py), if it was supplied

    def vectors(self, log=lambda *a: None):
        """FOT and OSM together, the way the map generation combines them."""
        if self.osm:
            from .. import osm as OSM
            import copy
            return OSM.merge([copy.copy(f) for f in (self.fot or [])], self.osm, log=log)
        return self.fot or []


def under_path(npz_path, kind='under'):
    """Undergrowth and marsh labels live in small side files so that they can be (re)made without touching the LiDAR rasters."""
    p = Path(npz_path)
    return p.parent / (p.stem + f'.{kind}.npy')


def sample_files(folder):
    """The samples in a dataset folder (not the .fot.npz side files)."""
    return sorted(p for p in Path(folder).glob('*.npz') if not p.name.endswith(SIDE_KINDS))


def fot_path(npz_path, kind='fot'):
    p = Path(npz_path)
    return p.parent / (p.stem + f'.{kind}.npz')


SIDE_KINDS = ('.fot.npz', '.osm.npz', '.ortho.npz')


class OsmIndex:
    """OpenStreetMap files (Overpass JSON or .osm) in some folders, found by position."""

    def __init__(self, dirs, log=print):
        from .. import osm
        self.items = []
        for d in dirs:
            for p in sorted(Path(d).rglob('*')):
                if p.is_file() and (p.suffix.lower() == '.osm' or (p.suffix.lower() == '.json' and p.name.startswith('osm_'))):
                    b = osm.file_bounds(p)
                    if b is not None:
                        self.items.append((p, b))
        log(f'{len(self.items)} OpenStreetMap file(s) found')

    def around(self, bounds, margin=150.0):
        from .. import fot, osm
        out, used = [], []
        for p, b in self.items:
            if b[0] > bounds[2] or b[2] < bounds[0] or b[1] > bounds[3] or b[3] < bounds[1]:
                continue
            out += fot.clip_features(osm.read(p), bounds, margin); used.append(p.name)
        return out, used


def write_osm(dst, ml, oindex, download_dir=None, log=print):
    """Save the OSM features around one map next to its sample (downloading them if asked to)."""
    from .. import fot, osm
    feats, used = oindex.around(ml.bounds) if oindex is not None else ([], [])
    if not feats and download_dir is not None:
        p = osm.find_or_fetch(download_dir, ml.bounds, True, log)
        if p is not None:
            feats, used = fot.clip_features(osm.read(p), ml.bounds, 150.0), [p.name]
    if not feats:
        log(f'  no OpenStreetMap data for {ml.name}')
        return 0
    fot.save_features(fot_path(dst, 'osm'), feats)
    n_road = sum(1 for f in feats if f.layer == 'vejmidte')
    log(f'  OSM: {len(feats)} features ({n_road} roads and paths) from ' + ', '.join(used))
    return len(feats)


class VectorIndex:
    """FOT / GeoDanmark files in some folders, read once, found by position."""

    def __init__(self, dirs, log=print):
        from ..pipeline import _zip_has
        self.files = []
        for d in dirs:
            for p in sorted(Path(d).rglob('*')):
                low, suf = p.name.lower(), p.suffix.lower()
                if not p.is_file() or suf not in ('.dxf', '.gpkg', '.zip'):
                    continue
                if 'contour' in low or 'kurve' in low:
                    continue
                if suf == '.zip' and not _zip_has(p, ('.dxf', '.gpkg')):
                    continue
                self.files.append(p)
        self._cache = {}
        self.log = log
        log(f'{len(self.files)} vector file(s) found: ' + ', '.join(p.name for p in self.files[:8]) + (' ...' if len(self.files) > 8 else ''))

    def _read(self, p):
        if p not in self._cache:
            from .. import fot
            try:
                feats = fot.read_vectors(p, self.log)
            except Exception as e:
                self.log(f'  {p.name}: could not be read ({type(e).__name__}: {e})')
                feats = []
            self._cache[p] = (feats, fot.extent(feats))
        return self._cache[p]

    def around(self, bounds, margin=150.0):
        """All features near bounds (x0, y0, x1, y1), from every file that overlaps them."""
        from .. import fot
        out, used = [], []
        for p in self.files:
            feats, ext = self._read(p)
            if ext is None or ext[0] > bounds[2] + margin or ext[2] < bounds[0] - margin or ext[1] > bounds[3] + margin or ext[3] < bounds[1] - margin:
                continue
            sel = fot.clip_features(feats, bounds, margin)
            if sel:
                out += sel; used.append(p.name)
        return fot.dedupe(out), used


def write_fot(dst, ml, vindex, log=print):
    """Save the FOT features around one map next to its sample."""
    from .. import fot
    feats, used = vindex.around(ml.bounds)
    if not feats:
        log(f'  no FOT / GeoDanmark data covers {ml.name}')
        return 0
    fot.save_features(fot_path(dst), feats)
    n_road = sum(1 for f in feats if fot.LAYER_ROLES.get(f.layer.lower()) == 'road')
    n_attr = sum(1 for f in feats if f.attrs)
    log(f'  FOT: {len(feats)} features ({n_road} road centre lines' + (f', {n_attr} with attributes' if n_attr else '') + ') from ' + ', '.join(used))
    return len(feats)


def build_sample(map_path, tiles, log=print, margin=40.0) -> Sample:
    ml = mapdata.read_map(map_path)
    x0, y0, x1, y1 = ml.bounds
    keys = [(n, e) for (n, e) in tiles
            if e * 1000 < x1 + margin and (e + 1) * 1000 > x0 - margin and n * 1000 < y1 + margin and (n + 1) * 1000 > y0 - margin]
    if not keys:
        log(f'{ml.name}: no LAZ tile covers the cut area - skipped')
        return None
    # work area = cut bounds, limited to where there are tiles
    tx0, tx1 = min(e for _, e in keys) * 1000, (max(e for _, e in keys) + 1) * 1000
    ty0, ty1 = min(n for n, _ in keys) * 1000, (max(n for n, _ in keys) + 1) * 1000
    b = (max(np.floor(x0 - margin), tx0), max(np.floor(y0 - margin), ty0), min(np.ceil(x1 + margin), tx1), min(np.ceil(y1 + margin), ty1))
    grid = Grid.from_bounds(*b, 0.5)
    log(f'{ml.name}: {len(keys)} tile(s), area {(b[2] - b[0]) / 1000:.1f} x {(b[3] - b[1]) / 1000:.1f} km')
    L = lidar.build_layers([tiles[k] for k in sorted(keys)], grid, 1.0, log)
    vg = L.vgrid
    have = np.zeros(vg.shape, bool)
    for (n, e) in keys:
        c0, r1 = vg.cols_rows(e * 1000, n * 1000); c1, r0 = vg.cols_rows((e + 1) * 1000, (n + 1) * 1000)
        have[max(r0 + 1, 0):max(r1 + 1, 0), max(c0, 0):max(c1, 0)] = True
    veg = mapdata.rasterize_veg(ml, vg)
    cover = have & (veg != mapdata.IGNORE) | (have & mapdata.rasterize_cut(ml, vg))
    veg[~have] = mapdata.IGNORE

    def inside(x, y):
        c, r = vg.cols_rows(x, y)
        return 0 <= c < vg.nx and 0 <= r < vg.ny and cover[r, c]
    pts = [(l, x, y) for (l, x, y) in ml.points if inside(x, y)]
    lines = [(l, w) for (l, w) in ml.lines if inside(*w[len(w) // 2])]
    return Sample(ml.name, L, cover, veg, pts, lines, ml.scale, mapdata.rasterize_under(ml, vg), mapdata.rasterize_marsh(ml, vg))


def save_sample(s: Sample, path):
    L = s.L
    if s.under is not None:
        np.save(under_path(path), s.under)
    if s.marsh is not None:
        np.save(under_path(path, 'marsh'), s.marsh)
    lab_names = sorted(set(l for l, _ in s.lines))
    np.savez_compressed(
        path, name=s.name, scale=s.scale,
        grid=np.array([L.grid.x0, L.grid.y1, L.grid.res, L.grid.nx, L.grid.ny]),
        vgrid=np.array([L.vgrid.x0, L.vgrid.y1, L.vgrid.res, L.vgrid.nx, L.vgrid.ny]),
        dtm=L.dtm, intensity=(L.intensity * 255).astype(np.uint8), ground_count=np.minimum(L.ground_count, 255).astype(np.uint8),
        counts=np.minimum(L.counts, 255).astype(np.uint8), chm=(np.clip(L.chm, 0, 51) * 5).astype(np.uint8),
        first_count=np.minimum(L.first_count, 255).astype(np.uint8), first_high=np.minimum(L.first_high, 255).astype(np.uint8),
        building=np.minimum(L.building, 255).astype(np.uint8), water=np.minimum(L.water, 255).astype(np.uint8),
        **({} if L.bands4 is None else dict(bands4=np.minimum(L.bands4, 255).astype(np.uint8), canopy_all=(np.clip(L.canopy_all, 0, 51) * 5).astype(np.uint8))),
        cover=s.cover, veg=s.veg,
        pt_label=np.array([p[0] for p in s.points]), pt_xy=np.array([[p[1], p[2]] for p in s.points], np.float64).reshape(-1, 2),
        line_label=np.array([l for l, _ in s.lines]),
        line_len=np.array([len(w) for _, w in s.lines], np.int64),
        line_xy=np.vstack([w for _, w in s.lines]) if s.lines else np.zeros((0, 2)))


def _grids(d):
    g = d['grid']; v = d['vgrid']
    return (Grid(float(g[0]), float(g[1]), float(g[2]), int(g[3]), int(g[4])),
            Grid(float(v[0]), float(v[1]), float(v[2]), int(v[3]), int(v[4])))


def _labels(d):
    """The point and line labels of a saved sample.

    `line_xy` is read ONCE.  Indexing an .npz re-reads and re-inflates the
    whole array on every lookup, and a slice of it keeps that whole copy
    alive, so doing it inside the loop kept one copy of `line_xy` per line:
    for a map with 4000 lines that is over 10 GB of identical arrays, and it
    is what used to get the training run killed.
    """
    pts = [(str(l), float(x), float(y)) for l, (x, y) in zip(d['pt_label'], d['pt_xy'])]
    lab, ln, lxy = d['line_label'], d['line_len'], d['line_xy']
    lines, o = [], 0
    for l, n in zip(lab, ln):
        lines.append((str(l), lxy[o:o + n].copy())); o += n
    return pts, lines


def load_sample(path) -> Sample:
    d = np.load(path, allow_pickle=False)
    grid, vgrid = _grids(d)
    # np.broadcast_to rather than np.ones: nothing reads coverage per cell here
    # and a bool raster of the fine grid is up to 64 MB per map
    coverage = np.broadcast_to(np.True_, grid.shape)
    L = lidar.LidarLayers(grid, d['dtm'], d['ground_count'].astype(np.uint16), coverage, vgrid,
                          d['counts'].astype(np.uint16), d['chm'].astype(np.float32) / 5.0,
                          d['building'].astype(np.uint16), d['water'].astype(np.uint16),
                          d['first_count'].astype(np.uint16), d['first_high'].astype(np.uint16),
                          d['intensity'].astype(np.float32) / 255.0,
                          d['bands4'].astype(np.uint16) if 'bands4' in d.files else None,
                          d['canopy_all'].astype(np.float32) / 5.0 if 'canopy_all' in d.files else None)
    pts, lines = _labels(d)
    up = under_path(path)
    under = np.load(up) if up.exists() else None
    if under is not None and under.shape != vgrid.shape:
        under = None
    mp = under_path(path, 'marsh')
    marsh = np.load(mp) if mp.exists() else None
    if marsh is not None and marsh.shape != vgrid.shape:
        marsh = None
    from .. import fot
    side = {}
    for kind in ('fot', 'osm'):
        fp = fot_path(path, kind)
        side[kind] = fot.load_features(fp) if fp.exists() else None
    op = fot_path(path, 'ortho')
    ortho = None
    if op.exists():
        from .. import ortho as O
        ortho = O.load(op, grid, vgrid)
    return Sample(str(d['name']), L, d['cover'], d['veg'], pts, lines, float(d['scale']), under, marsh, side['fot'], side['osm'], ortho)


@dataclass
class SampleMeta:
    """The small part of a sample: everything except the LiDAR rasters."""
    name: str
    scale: float
    cover_m2: float
    points: list
    lines: list


def load_meta(path) -> SampleMeta:
    """Name, labels and labelled area of a sample, without the big rasters."""
    d = np.load(path, allow_pickle=False)
    _, vgrid = _grids(d)
    pts, lines = _labels(d)
    return SampleMeta(str(d['name']), float(d['scale']),
                      float(d['cover'].sum()) * vgrid.res * vgrid.res, pts, lines)


def synthetic_sample(size_m=1000.0, seed=1) -> Sample:
    """Made-up terrain and labels, for testing the training code without real data."""
    from scipy import ndimage as ndi
    rng = np.random.default_rng(seed)
    grid = Grid.from_bounds(700000.0, 6200000.0, 700000.0 + size_m, 6200000.0 + size_m, 0.5)
    vgrid = grid.with_res(1.0)
    dtm = (ndi.gaussian_filter(rng.normal(size=grid.shape), 40) * 200 + ndi.gaussian_filter(rng.normal(size=grid.shape), 4) * 3).astype(np.float32)
    dens = ndi.gaussian_filter(rng.random(vgrid.shape), 15)
    dens = (dens - dens.min()) / (dens.max() - dens.min() + 1e-9)
    counts = np.stack([rng.poisson(3 + 0 * dens), rng.poisson(2 * dens), rng.poisson(3 * dens), rng.poisson(3 * dens), rng.poisson(8 * dens)]).astype(np.uint16)
    chm = (dens * 25).astype(np.float32)
    fc = rng.poisson(4, vgrid.shape).astype(np.uint16)
    L = lidar.LidarLayers(grid, dtm, rng.poisson(1.5, grid.shape).astype(np.uint16), np.ones(grid.shape, bool), vgrid, counts, chm,
                          np.zeros(vgrid.shape, np.uint16), np.zeros(vgrid.shape, np.uint16), fc,
                          np.minimum(fc, rng.poisson(4 * dens)).astype(np.uint16), rng.random(grid.shape).astype(np.float32))
    veg = np.digitize(dens, [0.3, 0.45, 0.6, 0.75, 0.9]).astype(np.uint8)
    cover = np.ones(vgrid.shape, bool)
    cover[:20] = False
    veg[~cover] = mapdata.IGNORE
    x0, y0 = grid.x0, grid.y0
    pts = [(lab, x0 + rng.uniform(30, size_m - 30), y0 + rng.uniform(30, size_m - 30))
           for lab in ('knoll', 'pit', 'depression', 'boulder') for _ in range(25)]
    lines = []
    for lab in ('small path', 'track', 'ride', 'ditch', 'earth wall'):
        for _ in range(6):
            a = np.array([x0 + rng.uniform(20, size_m - 20), y0 + rng.uniform(20, size_m - 20)])
            b = np.array([x0 + rng.uniform(20, size_m - 20), y0 + rng.uniform(20, size_m - 20)])
            lines.append((lab, np.linspace(a, b, 30)))
    under = (np.digitize(ndi.gaussian_filter(rng.random(vgrid.shape), 12), [0.495, 0.51])).astype(np.uint8)
    marsh = (np.digitize(ndi.gaussian_filter(rng.random(vgrid.shape), 12), [0.505, 0.512])).astype(np.uint8)
    return Sample('synthetic', L, cover, veg, pts, lines, 10000.0, under, marsh)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='automap.ml.dataset', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--maps', required=True, help='folder with .ocd maps (each with a 1.203 cut area)')
    ap.add_argument('--laz', nargs='+', default=[], help='folder(s) with LAZ tiles (searched recursively)')
    ap.add_argument('--relabel', action='store_true', help='only refresh the side files (undergrowth, marsh, FOT) of samples that already exist; fast, needs no LAZ')
    ap.add_argument('--mapmagic', '--fot', nargs='+', default=[], dest='vectors', metavar='FOLDER',
                    help='folder(s) with FOT / GeoDanmark data (FOT_*.zip, *.dxf, *.gpkg) and ortho photos (Ortho*.zip, *.jpg/*.tif + world file) covering the maps')
    ap.add_argument('--osm', nargs='+', default=[], metavar='FOLDER',
                    help='folder(s) with OpenStreetMap files (from "python -m automap.osm fetch --maps ..."); with --osm-download, missing ones are downloaded into the first folder')
    ap.add_argument('--osm-download', action='store_true', help='download OpenStreetMap data for maps that have none')
    ap.add_argument('--out', default='dataset')
    ap.add_argument('--redo', action='store_true', help='rebuild samples that already exist')
    a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    vindex = VectorIndex(a.vectors) if a.vectors else None
    from .. import ortho as O
    orindex = O.ImageIndex(a.vectors) if a.vectors else None
    oindex = OsmIndex(a.osm) if a.osm else None
    odl = Path(a.osm[0]) if (a.osm and a.osm_download) else None

    def sides(dst, ml, grid):
        if vindex is not None:
            write_fot(dst, ml, vindex)
        if oindex is not None or odl is not None:
            write_osm(dst, ml, oindex, odl)
        if orindex is not None:
            O.write_for_sample(fot_path(dst, 'ortho'), ml, grid, orindex)
    if a.relabel:
        for mp in sorted(Path(a.maps).glob('*.ocd')):
            dst = out / (mp.stem + '.npz')
            if not dst.exists():
                print(f'{mp.stem}: no sample yet - run without --relabel to build it'); continue
            try:
                ml = mapdata.read_map(mp)
            except ValueError as e:
                print(e); continue
            with np.load(dst, allow_pickle=False) as z:
                grid, vgrid = _grids(z)
            under = mapdata.rasterize_under(ml, vgrid)
            np.save(under_path(dst), under)
            marsh = mapdata.rasterize_marsh(ml, vgrid)
            np.save(under_path(dst, 'marsh'), marsh)
            print(f'{mp.stem}: labels written - undergrowth {(under == 1).sum() / 1e4:.1f} ha slow, {(under == 2).sum() / 1e4:.1f} ha walk; '
                  f'marsh {(marsh == 1).sum() / 1e4:.1f} ha, indistinct marsh {(marsh == 2).sum() / 1e4:.1f} ha')
            sides(dst, ml, grid)
        return
    if not a.laz:
        raise SystemExit('--laz is required (unless --relabel is given)')
    tiles = find_tiles(a.laz)
    print(f'{len(tiles)} LAZ tiles found')
    for mp in sorted(Path(a.maps).glob('*.ocd')):
        dst = out / (mp.stem + '.npz')
        if dst.exists() and not a.redo:
            print(f'{mp.stem}: already built'); continue
        t = time.time()
        try:
            s = build_sample(mp, tiles)
        except ValueError as e:
            print(e); continue
        if s is None:
            continue
        if s.cover.sum() < 20000:
            print(f'  less than 0.02 km2 of the cut area is covered by LAZ tiles - skipped'); continue
        save_sample(s, dst)
        sides(dst, mapdata.read_map(mp), s.L.grid)
        print(f'  -> {dst}  ({s.cover.sum() / 1e6:.2f} km2 labelled, {len(s.points)} point symbols, {len(s.lines)} lines, {time.time() - t:.0f} s)')


if __name__ == '__main__':
    main()
