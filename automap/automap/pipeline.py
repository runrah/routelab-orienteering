"""AutOmap pipeline: input data -> orienteering map (.ocd)."""
from __future__ import annotations
import re
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ndi

from . import curves, dxf, export, fot, handoff, lidar, north, ocd, postprocess, render, terrain, vegetation
from .geo import Grid, fill_holes, hillshade

IMG_EXT = ('.tif', '.tiff', '.jpg', '.jpeg', '.png')
WORLD_EXT = {'.jpg': '.jgw', '.jpeg': '.jgw', '.tif': '.tfw', '.tiff': '.tfw', '.png': '.pgw'}


@dataclass
class Inputs:
    """Everything AutOmap can use.  Build it by hand (e.g. from a web
    service) or with discover() from a folder of mapmagic downloads."""
    name: str = 'map'
    point_clouds: list = field(default_factory=list)   # .laz / .las
    contours: list = field(default_factory=list)       # .dxf or .zip with contour lines (elevation in Z)
    vectors: list = field(default_factory=list)        # FOT / GeoDanmark .dxf or .zip
    images: list = field(default_factory=list)         # georeferenced rasters used as templates (may be inside .zip)
    osm: list = field(default_factory=list)            # OpenStreetMap files (osm_*.json from Overpass, or .osm)
    folder: object = None                              # where downloaded OpenStreetMap data is kept (the input folder)


@dataclass
class Options:
    scale: int = 10000
    interval: float = 2.5
    north: str = 'magnetic'             # what is up on the map: 'magnetic' (magnetic north, worked out for the place and today's date), 'grid' (UTM grid) or a number of degrees from grid north
    extent: object = 'auto'             # 'auto' | 'laz' | (x0, y0, x1, y1)
    dtm_res: float = 0.5
    veg_res: float = 1.0
    symbol_file: object = None
    preview: bool = True
    routelab: bool = True               # also write <name>_RouteLab.zip: the map, the terrain model and where each object came from
    preview_px_per_mm: float = 16.0
    copy_templates: bool = True
    templates: bool = True              # name the background images in the .ocd
    unet: object = None                 # None = use automap/data/models/unet.pt if it exists; False = never
    device: str = 'auto'                # 'auto' | 'cuda' | 'cpu' for the neural network
    unet_point_threshold: float = 0.5   # heat-map value needed for a point symbol
    unet_line_threshold: float = 0.5    # heat-map value needed for a line
    unet_lines: bool = True             # draw ditches, earth walls, rides and extra paths found by the network
    point_sources: tuple = ('auto',)    # where point symbols come from: auto (trained trees if there are any, else measured), trees, geometric, unet
    point_symbols: tuple = ('knoll', 'depression', 'pit')   # add 'boulder' to draw those too (LiDAR rarely shows them)
    point_min_dist_mm: float = 1.0      # smallest distance between two landform point symbols, in mm on the map
    max_knolls_km2: float = 14.0        # at most this many per km2 (the clearest ones are kept); 0 = no limit
    max_depressions_km2: float = 6.0
    max_pits_km2: float = 10.0
    ditches: str = 'both'               # water channels: 'both' (network if there is one, plus what the terrain model shows), 'auto' (network, else terrain model), 'laz', 'off'
    ditch_threshold: float = 0.18       # mean depth (m) of the trench along 24 m needed for a channel; lower = more channels
    ditch_grow: float = 0.12            # a channel that reaches the threshold is followed on through stretches as weak as this
    ditch_min_len: float = 80.0
    fot_streams: bool = False           # also draw the FOT watercourse lines (they only support the LiDAR channels otherwise)
    road_drop_unmapped: bool = False    # leave out FOT roads/paths that the trained model says mappers do not draw
    osm: str = 'auto'                   # OpenStreetMap: 'auto' (a file in the input folder, else download it there), 'local' (only a file that is there), 'off'
    road_overlap_m: float = 3.0         # two road/path lines closer than this (e.g. from two FOT files) are one road: drawn once
    osm_road_dist: float = 8.0          # an OSM road/path is not added where FOT has a road/path within this distance (m)
    ortho: bool = True                  # give the ortho photo (a template with "ortho" in its name) to the trained models
    lidar_water: str = 'auto'           # lakes/sea from the point cloud: 'auto' (only where the vector data has no lakes), 'on', 'off'
    lidar_buildings: str = 'auto'       # buildings from the point cloud: 'auto' (only without FOT buildings), 'on', 'off'
    contour_first: bool = True          # no knoll/depression symbol where a small closed contour already shows the feature
    cut_contours: bool = True           # interrupt contours and form lines at point symbols
    veg_green_bias: float = 1.0         # > 1: the network draws more green, < 1: less
    marsh: bool = True                  # marsh / indistinct marsh from the network or the trained trees
    marsh_threshold: float = 0.5        # network heat-map value for marsh (the trees carry their own threshold)
    marsh_scale: float = 1.0            # < 1: more marsh, > 1: less
    marsh_min_area: float = 100.0
    marsh_use_fot: bool = False         # also draw FOT wet areas (vaadomraade) as marsh
    veg_source: str = 'auto'            # 'auto' (network if there is one, else trees, else height bands), 'unet', 'trees', 'bands', 'rules'
    veg_dark_bias: float = 0.8          # < 1: less of the two darker greens (network and trees), 1 = as trained
    under_rule: bool = True             # undergrowth where the point cloud has low returns (0.3-1 m) but little at eye level (1-2.5 m)
    under_low: float = 0.03             # share of low returns among ground + low returns needed for 407
    under_dense: float = 0.15           # ... and for 409
    under_eye: float = 0.15             # at most this share of returns at eye level
    undergrowth: bool = True            # draw 407 / 409 undergrowth found by the network
    undergrowth_threshold: float = 0.4   # network heat-map value needed for undergrowth; lower = more
    under_scale: float = 0.9            # trained trees (under.joblib): < 1 more undergrowth, > 1 less
    point_threshold_scale: float = 1.0   # < 1: more point symbols, > 1: fewer (trained model only)
    models: object = None               # folder with trained models; None = the ones shipped inside the program; False = rules only
    terrain: terrain.TerrainParams = field(default_factory=terrain.TerrainParams)
    veg: vegetation.VegParams = field(default_factory=vegetation.VegParams)
    fot: fot.FotParams = field(default_factory=fot.FotParams)


# ----------------------------------------------------------------------
# input discovery
# ----------------------------------------------------------------------
def discover(folder, extra=()) -> Inputs:
    """Sort the files of a folder (and extra files from elsewhere) into LAZ, FOT, contours, images, OSM."""
    folder = Path(folder)
    files = sorted(set(p for p in folder.rglob('*') if p.is_file()) | {Path(e) for e in extra if Path(e).is_file()})
    inp = Inputs()
    names = []
    laz = {}
    for p in files:
        low, suf = p.name.lower(), p.suffix.lower()
        if suf in ('.laz', '.las'):
            # prefer .laz, but accept an uncompressed copy of the same tile
            laz.setdefault(p.stem, p)
            if suf == '.laz' and _laz_ok():
                laz[p.stem] = p
            elif suf == '.las' and not _laz_ok():
                laz[p.stem] = p
        elif suf in ('.zip', '.dxf', '.gpkg'):
            if 'contour' in low or 'kurve' in low or 'hoejdekurve' in low:
                inp.contours.append(p)
            elif suf in ('.dxf', '.gpkg') or _zip_has(p, ('.dxf', '.gpkg')):
                inp.vectors.append(p)
            elif _zip_has(p, IMG_EXT):
                inp.images.append(p)
        elif suf in IMG_EXT:
            inp.images.append(p)
        elif suf == '.osm' or (suf == '.json' and low.startswith('osm_')):
            inp.osm.append(p)
        m = re.match(r'^[A-Za-z]+_(.+)_mapmagic', p.stem)
        if m:
            names.append(m.group(1))
    inp.point_clouds = sorted(laz.values())
    inp.folder = folder
    if names:
        inp.name = max(set(names), key=names.count)
    else:
        inp.name = folder.name
    return inp


def _laz_ok():
    try:
        import laspy
        return any(b.is_available() for b in laspy.LazBackend)
    except Exception:
        return False


def _zip_has(p, exts):
    try:
        with zipfile.ZipFile(p) as z:
            return any(n.lower().endswith(exts) for n in z.namelist())
    except zipfile.BadZipFile:
        return False


# ----------------------------------------------------------------------
# georeferenced images
# ----------------------------------------------------------------------
@dataclass
class GeoImage:
    path: Path
    width: int
    height: int
    px: float          # pixel size x (m)
    py: float          # pixel size y (m, positive)
    x0: float          # west edge
    y1: float          # north edge
    epsg: object = None

    @property
    def bounds(self):
        return (self.x0, self.y1 - self.height * self.py, self.x0 + self.width * self.px, self.y1)


def read_geo_image(path) -> GeoImage:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    path = Path(path)
    with Image.open(path) as im:
        w, h = im.size
        tags = getattr(im, 'tag_v2', {}) or {}
        scale, tie, keys = tags.get(33550), tags.get(33922), tags.get(34735)
    epsg = None
    if keys:
        k = list(keys)
        for i in range(4, len(k) - 3, 4):
            if k[i] in (3072, 2048) and k[i + 1] == 0:
                epsg = int(k[i + 3])
                if k[i] == 3072:
                    break
    if scale and tie:
        return GeoImage(path, w, h, float(scale[0]), float(scale[1]),
                        float(tie[3]) - float(tie[0]) * float(scale[0]),
                        float(tie[4]) + float(tie[1]) * float(scale[1]), epsg)
    wf = None
    for ext in (WORLD_EXT.get(path.suffix.lower(), '.wld'), '.wld', path.suffix + 'w'):
        cand = path.with_suffix(ext)
        if cand.exists():
            wf = cand
            break
    if wf is None:
        return None
    v = [float(t) for t in wf.read_text().split()[:6]]
    a, d, b, e, c, f = v
    # world file gives the centre of the upper-left pixel
    return GeoImage(path, w, h, abs(a), abs(e), c - abs(a) / 2, f + abs(e) / 2, epsg)


def prepare_images(inp: Inputs, out_dir: Path, copy=True, log=print):
    """Extract zipped images / copy plain ones next to the map.  Returns list[GeoImage]."""
    tdir = out_dir / f'{inp.name}_templates'
    res = []
    for p in inp.images:
        p = Path(p)
        if p.suffix.lower() == '.zip':
            tdir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(p) as z:
                members = [n for n in z.namelist() if not n.endswith('/')]
                for n in members:
                    (tdir / Path(n).name).write_bytes(z.read(n))
                for n in members:
                    if n.lower().endswith(IMG_EXT):
                        gi = read_geo_image(tdir / Path(n).name)
                        if gi:
                            res.append(gi)
        else:
            q = p
            if copy:
                tdir.mkdir(parents=True, exist_ok=True)
                q = tdir / p.name
                if q.resolve() != p.resolve():
                    shutil.copy2(p, q)
                wf = p.with_suffix(WORLD_EXT.get(p.suffix.lower(), '.wld'))
                if wf.exists():
                    shutil.copy2(wf, tdir / wf.name)
            gi = read_geo_image(q)
            if gi:
                res.append(gi)
            else:
                log(f'  {p.name}: no georeferencing found - not used as template')
    return res


def template_strings(images, geo: export.Georef, ocd_dir: Path):
    """OCD background-map entries.  The ortho photo is shown, the others are
    loaded but hidden."""
    def rank(g):
        n = g.path.name.lower()
        return 0 if 'ortho' in n or 'orto' in n or 'ort_' in n else 1
    out = []
    shown = False
    for g in sorted(images, key=rank):
        x0, y0, x1, y1 = g.bounds
        cx, cy = geo.mm((x0 + x1) / 2, (y0 + y1) / 2)
        try:
            rel = g.path.resolve().relative_to(ocd_dir.resolve())
            name = str(rel).replace('/', '\\')
        except ValueError:
            name = str(g.path.resolve())
        vis = not shown and rank(g) == 0
        shown |= vis
        out.append(ocd.template_string(name, (cx, cy), (g.px * 1000.0 / geo.scale, g.py * 1000.0 / geo.scale), geo.angle, vis))
    return out


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def dtm_from_contours(feats, grid: Grid, need):
    """Interpolate a terrain model from contour lines for the cells in `need`."""
    from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
    pts, zs = [], []
    for f in feats:
        if f.kind != 'line' or not np.isfinite(f.z):
            continue
        q = curves.resample(f.xy, 2.0) if len(f.xy) > 2 else f.xy
        pts.append(q); zs.append(np.full(len(q), f.z))
    if not pts:
        return None
    pts = np.vstack(pts); zs = np.concatenate(zs)
    rr, cc = np.nonzero(need)
    x, y = grid.to_world(rr, cc)
    z = LinearNDInterpolator(pts, zs)(x, y)
    bad = ~np.isfinite(z)
    if bad.any():
        z[bad] = NearestNDInterpolator(pts, zs)(x[bad], y[bad])
    out = np.zeros(grid.shape, np.float32)
    out[rr, cc] = z
    return out


def chm_from_image(gi: GeoImage, grid: Grid, lidar_chm=None, valid=None):
    """Canopy height (m) from a grey-scale CHM picture (white = ground).
    Calibrated against the LiDAR canopy model where both exist."""
    from PIL import Image
    g = np.asarray(Image.open(gi.path).convert('L')).astype(np.float32)
    # resample to grid (nearest; min over block would be better but this is a fallback)
    rr, cc = np.mgrid[0:grid.ny, 0:grid.nx]
    x, y = grid.to_world(rr, cc)
    ic = np.clip(((x - gi.x0) / gi.px).astype(int), 0, gi.width - 1)
    ir = np.clip(((gi.y1 - y) / gi.py).astype(int), 0, gi.height - 1)
    inside = (x >= gi.x0) & (x < gi.x0 + gi.width * gi.px) & (y <= gi.y1) & (y > gi.y1 - gi.height * gi.py)
    gray = g[ir, ic]
    # default look-up (mapmagic CHM rendering)
    xp = np.array([0, 20, 40, 60, 80, 100, 120, 150, 180, 200, 220, 240, 250, 255], np.float32)
    fp = np.array([33, 29.7, 27, 24, 21, 18, 15.4, 11.3, 6.1, 3.3, 1.3, 1.0, 0.4, 0.0], np.float32)
    if lidar_chm is not None and valid is not None and (valid & inside).sum() > 50000:
        m = valid & inside
        gi_ = gray[m].astype(int); h = lidar_chm[m]
        n = np.bincount(gi_, minlength=256).astype(np.float64)
        s = np.bincount(gi_, weights=h, minlength=256)
        ok = n > 200
        if ok.sum() > 20:
            lv = np.nonzero(ok)[0]
            med = s[ok] / n[ok]
            med = np.maximum.accumulate(med[::-1])[::-1]      # monotone: darker = taller
            xp, fp = lv.astype(np.float32), med.astype(np.float32)
    h = np.interp(gray, xp, fp).astype(np.float32)
    h[~inside] = 0
    return h, inside


def _line_mask(feats, grid: Grid, roles, width_m):
    m = np.zeros(grid.shape, np.uint8)
    t = max(1, int(round(width_m / grid.res)))
    for f in feats:
        if f.kind == 'line' and fot.LAYER_ROLES.get(f.layer.lower()) in roles:
            c, r = grid.frac_cr(f.xy[:, 0], f.xy[:, 1])
            cv2.polylines(m, [np.round(np.column_stack([c + 0.5, r + 0.5])).astype(np.int32)], False, 1, t)
    return m.astype(bool)


def _upsample(mask, shape):
    return cv2.resize(mask.astype(np.uint8), (shape[1], shape[0]), interpolation=cv2.INTER_NEAREST).astype(bool)


def mlfeat_osm():
    from .ml import features as F
    return F.OSM_FEATURES


def _line_key(xy):
    return (len(xy), round(float(xy[0, 0]), 2), round(float(xy[0, 1]), 2), round(float(xy[-1, 0]), 2), round(float(xy[-1, 1]), 2))


def lwater_straight(xy, tol=3.5):
    """Channels are dug straight: long straight stretches, sharp corners."""
    return curves.simplify(np.asarray(xy, np.float64), tol)


# ----------------------------------------------------------------------
# main entry
# ----------------------------------------------------------------------
def generate(inp: Inputs, out_dir, opt: Options = None, log=print):
    """Makes the map.  The heavy parts are asked for by steps() and done here with laspy and PyTorch."""
    job = steps(inp, out_dir, opt, log)
    answer = None
    while True:
        try:
            what, *a = job.send(answer)
        except StopIteration as end:
            return end.value
        answer = None
        if what == 'layers':
            answer = lidar.build_layers(*a, log)
        elif what == 'net':
            L, path, device, orth = a
            try:
                from .ml import unet as mlunet
                log('Neural network ...')
                answer = mlunet.predict(L, path, device, log, ortho=orth)
            except ImportError as e:
                log(f'  {path.name} found, but PyTorch is not available ({e}) - neural network not used')
            except Exception as e:
                log(f'  neural network could not be used ({type(e).__name__}: {e})')
        elif what == 'osm':
            from . import osm
            answer = osm.find_or_fetch(*a, True, log)


def steps(inp: Inputs, out_dir, opt: Options = None, log=print):
    """The whole job as a generator.  It stops at the parts that are done differently on a PC and in a browser
    (automap.web), says what it needs, and goes on with the answer:
      ('layers', point clouds, grid, veg_res)   -> LidarLayers
      ('net', layers, model file, device, ortho) -> what unet.predict returns, or None
      ('osm', folder, bounds)                   -> an OpenStreetMap file for the area, or None
    The result of the generator is the dict that generate() returns."""
    opt = opt or Options()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    log(f'AutOmap: "{inp.name}"  scale 1:{opt.scale}  contour interval {opt.interval:g} m')
    opt.terrain.interval = opt.interval

    # ---- templates / extent -------------------------------------------------
    images = prepare_images(inp, out_dir, opt.copy_templates, log)
    log(f'Templates: {len(images)} georeferenced image(s)')
    laz_bounds = lidar.las_bounds(inp.point_clouds) if inp.point_clouds else None
    epsg = next((g.epsg for g in [*images, *inp.point_clouds] if getattr(g, 'epsg', None)), None)
    if isinstance(opt.extent, (tuple, list)):
        bounds = tuple(float(v) for v in opt.extent)
    elif opt.extent == 'laz' or not images:
        if laz_bounds is None:
            raise SystemExit('No LAZ/LAS point cloud and no georeferenced image found - nothing defines the map area.')
        bounds = laz_bounds
    else:
        tifs = [g for g in images if g.path.suffix.lower() in ('.tif', '.tiff')] or images
        b = np.array([g.bounds for g in tifs])
        bounds = (b[:, 0].max(), b[:, 1].max(), b[:, 2].min(), b[:, 3].min())      # common area
        if laz_bounds is not None:
            ov = (min(bounds[2], laz_bounds[2]) - max(bounds[0], laz_bounds[0]),
                  min(bounds[3], laz_bounds[3]) - max(bounds[1], laz_bounds[1]))
            if ov[0] <= 0 or ov[1] <= 0:
                log('  images and point cloud do not overlap - using the point cloud extent')
                bounds = laz_bounds
    r = opt.dtm_res
    bounds = (np.floor(bounds[0] / r) * r, np.floor(bounds[1] / r) * r, np.ceil(bounds[2] / r) * r, np.ceil(bounds[3] / r) * r)
    grid = Grid.from_bounds(*bounds, r)
    log(f'Map area: E {bounds[0]:.0f}-{bounds[2]:.0f}, N {bounds[1]:.0f}-{bounds[3]:.0f} '
        f'({(bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) / 1e6:.2f} km2)')

    # ---- vector data ---------------------------------------------------------
    vec = []
    for p in inp.vectors:
        vec += fot.read_vectors(p, log)
    vec = fot.polygonize(fot.dedupe(vec), log)
    if opt.road_overlap_m > 0:
        vec = fot.dedupe_roads(vec, opt.road_overlap_m, log)
    opt.fot.scale = float(opt.scale)
    if vec:
        log(f'Vector data: {len(vec)} features in {len(set(f.layer for f in vec))} layers')
    if opt.osm != 'off':
        from . import osm
        po = None
        for p in inp.osm:
            b = osm.file_bounds(p)
            if b is not None and b[0] <= bounds[0] + 1 and b[1] <= bounds[1] + 1 and b[2] >= bounds[2] - 1 and b[3] >= bounds[3] - 1:
                po = p
                break
        if po is None and opt.osm in ('auto', 'download'):
            folder = Path(inp.folder) if inp.folder is not None else out_dir
            try:
                (folder / '.automap_write_test').write_bytes(b'')
                (folder / '.automap_write_test').unlink()
            except OSError:
                folder = out_dir
            po = yield 'osm', folder, bounds
        if po is not None:
            ofeats = fot.clip_features(osm.read(po), bounds, 50.0)
            log(f'OpenStreetMap: {len(ofeats)} features from {Path(po).name}  ({osm.ATTRIBUTION})')
            vec = osm.merge(vec, ofeats, road_dist=opt.osm_road_dist, log=log)
        elif opt.osm != 'local':
            log('OpenStreetMap: no data (no file in the input folder and no download) - not used')

    models = {}
    if opt.models is not False and inp.point_clouds:
        from .ml import models as mlmodels
        models = mlmodels.load(opt.models, log)
        if models:
            log('Trained models: ' + ', '.join(sorted(models)))

    # ---- LiDAR ---------------------------------------------------------------
    L = None
    cover = np.zeros(grid.shape, bool)
    if inp.point_clouds:
        log(f'Point cloud: {len(inp.point_clouds)} file(s) ...')
        L = yield 'layers', inp.point_clouds, grid, opt.veg_res
        for p in inp.point_clouds:
            b = lidar.las_bounds([p])
            c0, r1 = grid.cols_rows(b[0], b[1]); c1, r0 = grid.cols_rows(b[2], b[3])
            cover[max(r0, 0):max(r1 + 1, 0), max(c0, 0):max(c1 + 1, 0)] = True
        # a tile can be only partly filled
        cover &= ndi.binary_dilation(L.coverage, iterations=int(round(30 / r)))
    orth = None
    if opt.ortho and L is not None:
        from . import ortho as mortho
        orth = mortho.from_images(images, grid, log)
        if orth is not None:
            orth.rgb, orth.tex, orth.valid = (mortho._fit(a, grid.with_res(opt.veg_res).shape) for a in (orth.rgb, orth.tex, orth.valid))
    unet_out = None
    if opt.unet is not False and L is not None:
        from .ml import models as _mm
        upath = (Path(opt.models) if opt.models else _mm.DEFAULT_DIR) / 'unet.pt'
        if not upath.exists():
            upath = upath.with_suffix('.onnx')               # the same network for the browser
        if upath.exists():
            unet_out = yield 'net', L, upath, opt.device, orth
    vgrid = grid.with_res(opt.veg_res)
    vcover = cv2.resize(cover.astype(np.uint8), (vgrid.nx, vgrid.ny), interpolation=cv2.INTER_NEAREST).astype(bool)

    # ---- terrain model -------------------------------------------------------
    dtm = L.dtm if L is not None else np.zeros(grid.shape, np.float32)
    if not cover.all():
        cont = []
        for p in inp.contours:
            cont += dxf.read(p)
        fb = dtm_from_contours(cont, grid, ~cover) if cont else None
        if fb is not None:
            log(f'Terrain: {(~cover).mean():.0%} of the area has no point cloud - elevation taken from the contour file there')
            dtm = np.where(cover, dtm, fb).astype(np.float32)
            have = np.ones(grid.shape, bool)
        else:
            if L is None:
                raise SystemExit('Neither a point cloud nor contour lines found - cannot build a terrain model.')
            log(f'Terrain: {(~cover).mean():.0%} of the area has no elevation data - left empty')
            have = cover
    else:
        have = cover

    # ---- masks ---------------------------------------------------------------
    feats = []
    water_v = fot.rasterize(vec, vgrid, ('water',))
    has_coast = any(fot.LAYER_ROLES.get(f.layer.lower()) == 'coast' for f in vec)
    if L is not None and (opt.lidar_water == 'on' or (opt.lidar_water == 'auto' and (not water_v.any() or has_coast))):
        from . import water as lwater
        lw = lwater.lidar_water(L, vcover)
        if has_coast and opt.lidar_water == 'auto' and lw.any():
            # the sea: open water that reaches the FOT coast line
            lab, _ = ndi.label(lw)
            near = ndi.binary_dilation(_line_mask(vec, vgrid, ('coast',), 3.0), iterations=int(round(15 / opt.veg_res)))
            ids = np.unique(lab[near & lw])
            lw = np.isin(lab, ids[ids > 0])
        lw &= ~ndi.binary_dilation(water_v, iterations=int(round(6 / opt.veg_res)))
        n_w = 0
        for outer, holes in vegetation.mask_to_polygons(lw, vgrid, 1.5, 400.0, 150.0):
            feats.append(terrain.Feat(fot.S_LAKE, 'area', outer, holes=holes, closed=True, tol=0.4))
            for ring in [outer] + list(holes):
                # no bank line along the edge of the map
                feats.append(terrain.Feat(fot.S_LAKE_BORDER, 'line', ring, closed=True, tol=0.4))
            n_w += 1
        if n_w:
            log(f'Water: {n_w} lake/sea area(s) read from the point cloud (no ground returns, water returns)')
            water_v |= lw
    build_v = fot.rasterize(vec, vgrid, ('building',))
    if L is not None and (opt.lidar_buildings == 'on' or (opt.lidar_buildings == 'auto' and not build_v.any())):
        from . import buildings as lbuild
        rings = lbuild.from_lidar(L, exclude=ndi.binary_dilation(build_v, iterations=int(round(4 / opt.veg_res))) if build_v.any() else None)
        min_side = opt.fot.min_building_mm * opt.scale / 1000.0
        for ring in rings:
            if abs(curves.ring_area(ring)) < min_side ** 2:
                feats.append(terrain.Feat(fot.S_BUILDING_MIN, 'point', ring[:-1].mean(axis=0)[None, :]))
            else:
                feats.append(terrain.Feat(fot.S_BUILDING, 'area', ring, closed=True, curve=False))
        if rings:
            log(f'Buildings: {len(rings)} read from the point cloud (building class), drawn with straight walls')
            lb = np.zeros(vgrid.shape, np.uint8)
            for ring in rings:
                c_, r_ = vgrid.frac_cr(ring[:, 0], ring[:, 1])
                cv2.fillPoly(lb, [np.round(np.column_stack([c_, r_])).astype(np.int32)], 1)
            build_v |= lb.astype(bool)
    # private ground (520): the FOT built-up outline if there is one, else the surroundings of groups of houses
    settle_fot = fot.rasterize(vec, vgrid, ('settlement',))
    settle_v = settle_fot if settle_fot.any() else vegetation.settlement_mask(build_v, vgrid)
    water_f = _upsample(water_v, grid.shape)
    # flatten lakes so that no contour wanders across the water
    if water_f.any():
        lab, n = ndi.label(water_f)
        ring = ndi.binary_dilation(water_f, iterations=int(round(2 / r))) & ~water_f
        for i in range(1, n + 1):
            m = lab == i
            edge = ndi.binary_dilation(m, iterations=int(round(2 / r))) & ring
            if edge.any():
                dtm[m] = np.percentile(dtm[edge], 20)

    # ---- land cover ----------------------------------------------------------
    fb_chm = None
    if L is not None:
        chm_img = next((g for g in images if 'chm' in g.path.name.lower()), None)
        if chm_img is not None and not vcover.all():
            fb_chm, _ = chm_from_image(chm_img, vgrid, L.chm, vcover)
        log('Land cover ...')
        cls = vegetation.classify(L, opt.veg, vcover, water_v, fb_chm)
        src = opt.veg_source
        if src == 'auto':
            src = 'unet' if unet_out is not None else 'trees' if 'veg' in models else 'bands'
        if src == 'unet' and unet_out is None:
            log('  (veg_source=unet but no neural network output - using the trained trees / height bands)')
            src = 'trees' if 'veg' in models else 'bands'
        if src == 'trees' and 'veg' not in models:
            log('  (veg_source=trees but no veg.joblib - using the height bands)'); src = 'bands'
        if src == 'bands' and L.bands4 is None:
            src = 'rules'
        dark = np.ones(6, np.float32)
        dark[4], dark[5] = np.sqrt(opt.veg_dark_bias), opt.veg_dark_bias
        learned, prob = mlmodels.predict_veg(L, models['veg'], bias=dark, ortho=orth, with_prob=True) if ('veg' in models and src in ('bands', 'trees')) else (None, None)
        if src == 'bands':
            hb = vegetation.classify_bands(L, opt.veg, vcover, water_v)
            if learned is not None:
                # the greens from the height bands; open versus rough open from the trained model
                op = (hb == vegetation.OPEN) | (hb == vegetation.ROUGH)
                hb[op] = np.where(learned[op] == vegetation.OPEN, vegetation.OPEN, vegetation.ROUGH)
                tw = ((learned == vegetation.OPEN) | (learned == vegetation.ROUGH)) & (hb == vegetation.FOREST)
                hb[tw] = learned[tw]
            cls = np.where(vcover & ~water_v, hb, cls)
            prob = None                                      # the greens are measured, not learned
            log('  (land cover from the height bands' + (' + trained open/rough open)' if learned is not None else ')'))
        elif src == 'trees':
            cls = np.where(vcover & ~water_v, learned, cls)
            log('  (land cover from the trained trees)')
        elif src == 'unet':
            f = max(1, int(round(opt.veg_res / opt.dtm_res)))
            pv = unet_out['veg'].astype(np.float32)[:, :vgrid.ny * f, :vgrid.nx * f]
            pv = pv.reshape(pv.shape[0], vgrid.ny, f, vgrid.nx, f).mean(axis=(2, 4))
            pv = np.stack([ndi.gaussian_filter(q, 1.0 / opt.veg_res, mode='nearest') for q in pv])
            pv[3:6] *= opt.veg_green_bias
            pv *= dark[:, None, None]
            prob = pv
            # the network has not seen the edge of a point cloud: keep away from it
            inner = ndi.binary_erosion(vcover, iterations=max(1, int(round(15 / opt.veg_res))), border_value=1)
            cls = np.where(inner & ~water_v, pv.argmax(axis=0).astype(np.uint8), cls)
            log('  (land cover from the neural network)')
        # undergrowth (407 / 409): what you can look over.  From the network where there is one, and from the
        # point cloud itself: low returns (0.3-1 m) but little at eye level (1-2.5 m).
        inner = ndi.binary_erosion(vcover, iterations=max(1, int(round(15 / opt.veg_res))), border_value=1)
        u407 = (cls == vegetation.UNDER) & vcover
        u409 = np.zeros(vgrid.shape, bool)
        cls = np.where(cls == vegetation.UNDER, vegetation.FOREST, cls)
        said = []
        under_p, under_src, ruled = None, None, None         # certainty of the models; cells only the point cloud rule found
        if unet_out is not None and opt.undergrowth and 'undergrowth' in unet_out['marks']:
            f = max(1, int(round(opt.veg_res / opt.dtm_res)))
            u = [unet_out['marks'][n].astype(np.float32)[:vgrid.ny * f, :vgrid.nx * f].reshape(vgrid.ny, f, vgrid.nx, f).mean(axis=(1, 3))
                 for n in ('undergrowth', 'dense undergrowth')]
            u = [ndi.gaussian_filter(q, 1.5 / opt.veg_res, mode='nearest') for q in u]
            u407 |= inner & (u[0] >= opt.undergrowth_threshold) & (u[0] >= u[1])
            u409 |= inner & (u[1] >= opt.undergrowth_threshold) & (u[1] > u[0])
            under_p, under_src = u[0] + u[1], 'unet'
            said.append('neural network')
        if opt.undergrowth and 'under' in models:
            pu = [ndi.gaussian_filter(q, 1.5 / opt.veg_res, mode='nearest') for q in mlmodels.predict_marsh(L, models['under'], vec, orth)]
            under_p, under_src = (pu[0] + pu[1], 'trees') if under_p is None else (np.maximum(under_p, pu[0] + pu[1]), under_src)
            hit = vcover & ((pu[0] + pu[1]) >= models['under'].get('threshold', 0.7) * opt.under_scale)
            u409 |= hit & (pu[1] > pu[0])
            u407 |= hit & (pu[0] >= pu[1])
            said.append('trained trees')
        if opt.under_rule:
            cnt = L.counts.astype(np.float32)
            k = max(3, int(round(7.0 / opt.veg_res)) | 1)
            g_, low_, eye_ = (ndi.uniform_filter(cnt[i], k) for i in (0, 1, 2))
            low_share = low_ / (g_ + low_ + 1e-6)
            eye_share = eye_ / (g_ + low_ + eye_ + 1e-6)
            rule = vcover & (low_share >= opt.under_low) & (eye_share <= opt.under_eye)
            rule = ndi.binary_opening(rule, iterations=max(1, int(round(2.0 / opt.veg_res))))
            dense = rule & (low_share >= opt.under_dense)
            ruled = rule & ~(u407 | u409)
            u409 |= dense
            u407 |= rule & ~dense
            # what was green only because of that low vegetation is undergrowth, not green
            cls = np.where(rule & ((cls == vegetation.SLOW) | (cls == vegetation.WALK)), vegetation.FOREST, cls)
            said.append('low returns in the point cloud')
        wood = ~water_v & ~settle_v & (cls != vegetation.OPEN) & (cls != vegetation.ROUGH) & (cls != vegetation.FIGHT)
        u409 &= wood
        u407 &= wood & ~u409
        vfeats = vegetation.build(cls, vgrid, opt.veg, settle_v, log)
        if prob is not None:
            # the lighter colours also lie under the darker ones, so their certainty counts those in
            prob = prob / np.maximum(prob.sum(axis=0), 1e-6)
            handoff.rate_areas(vfeats, vgrid, {vegetation.S_OPEN: prob[1], vegetation.S_ROUGH_OPEN: prob[1] + prob[2], vegetation.S_SLOW: prob[3:6].sum(axis=0),
                                               vegetation.S_WALK: prob[4] + prob[5], vegetation.S_FIGHT: prob[5]}, src)
        feats += vfeats
        prob = None
        n_u = 0
        for mask, sym in ((u407, 407000), (u409, 409000)):
            for outer, holes in vegetation.mask_to_polygons(mask, vgrid, 1.5, 150.0, 150.0):
                feats.append(terrain.Feat(sym, 'area', outer, holes=holes, closed=True, tol=0.6))
                if under_p is not None and (ruled is None or (handoff.mean_inside(feats[-1], vgrid, ruled) or 0.0) < 0.5):
                    handoff.rate_areas(feats[-1:], vgrid, {sym: under_p}, under_src)
                n_u += 1
        if said:
            log(f'  undergrowth ({" + ".join(said)}): {n_u} areas, {(u407 | u409).sum() * opt.veg_res ** 2 / 1e4:.1f} ha')
    marsh_done = False
    if opt.marsh and L is not None:
        mm = None
        inner = ndi.binary_erosion(vcover, iterations=max(1, int(round(15 / opt.veg_res))), border_value=1)
        if unet_out is not None and 'marsh' in unet_out['marks']:
            f = max(1, int(round(opt.veg_res / opt.dtm_res)))
            mm = [unet_out['marks'][n].astype(np.float32)[:vgrid.ny * f, :vgrid.nx * f].reshape(vgrid.ny, f, vgrid.nx, f).mean(axis=(1, 3))
                  for n in ('marsh', 'indistinct marsh')]
            thr, src = opt.marsh_threshold, 'neural network'
        elif 'marsh' in models:
            mm = list(mlmodels.predict_marsh(L, models['marsh'], vec, orth))
            thr, src = models['marsh'].get('threshold', 0.75), 'trained trees'
            # the trees score marsh and indistinct marsh separately; the sum says "wet", the larger one which kind
            inner = vcover
        if mm is not None:
            mm = [ndi.gaussian_filter(q, 1.5 / opt.veg_res, mode='nearest') for q in mm]
            ok_m = ~water_v & ~settle_v & ~build_v
            wet_any = ok_m & inner & ((mm[0] + mm[1]) >= thr * opt.marsh_scale)
            wet = wet_any & (mm[0] >= mm[1])
            faint = wet_any & ~wet
            if opt.marsh_use_fot:
                wet |= ok_m & fot.rasterize(vec, vgrid, ('marsh',))
                faint &= ~wet
            n_m = 0
            for mask, sym in ((wet, fot.S_MARSH), (faint, 310000)):
                # merged and rounded like the ChatGPT version: 2 m rounding, nothing under 100 m2
                for outer, holes in vegetation.mask_to_polygons(mask, vgrid, 2.0, opt.marsh_min_area, opt.marsh_min_area):
                    feats.append(terrain.Feat(sym, 'area', outer, holes=holes, closed=True, tol=0.6))
                    handoff.rate_areas(feats[-1:], vgrid, {sym: mm[0] + mm[1]}, 'unet' if src == 'neural network' else 'trees')
                    n_m += 1
            marsh_done = True
            clue = []
            if src == 'trained trees' and models['marsh'].get('use_fot', True):
                if any(f_.attrs.get('source') != 'osm' for f_ in vec):
                    clue.append('FOT')
                if any(f_.attrs.get('source') == 'osm' for f_ in vec) and set(mlfeat_osm()) & set(models['marsh'].get('features', [])) - set(models['marsh'].get('zero_features', [])):
                    clue.append('OSM')
            log(f'  marsh ({src}' + (' + FOT' if opt.marsh_use_fot else f', {"/".join(clue)} wet areas only as one clue among others' if clue else ', FOT wet areas not used') + f'): {n_m} areas')
        elif not opt.marsh_use_fot:
            marsh_done = True
            log('  marsh: no trained marsh model - none drawn (FOT wet areas are not used; marsh_use_fot=true to use them)')
    if settle_v.any() and not settle_fot.any():
        # no built-up outline in the vector data: around groups of at least four houses, with straight edges and corners
        for outer, holes in vegetation.mask_to_polygons(settle_v, vgrid, 3.0, 2000.0, 2000.0):
            feats.append(terrain.Feat(vegetation.S_SETTLEMENT, 'area', curves.simplify(outer, 5.0),
                                      holes=[curves.simplify(h, 5.0) for h in holes], closed=True, curve=False))

    # ---- contours and landforms ------------------------------------------------
    log('Terrain ...')
    excl_v = ndi.binary_dilation(water_v | build_v, iterations=int(round(4 / opt.veg_res))) | settle_v
    excl_v |= _line_mask(vec, vgrid, ('road', 'stream', 'railway', 'bank', 'earth_wall'), 7.0)
    excl = _upsample(excl_v, grid.shape) | ~cover
    psym = {'knoll': terrain.S_KNOLL, 'depression': terrain.S_DEPRESSION, 'pit': terrain.S_PIT, 'boulder': 204000}
    pnames = {v: k for k, v in psym.items()}

    reliable = ground_ok = None
    if L is not None:
        # only where the terrain model rests on real ground hits, and away from houses
        reliable = terrain.ground_reliability(L, grid)
        ground_ok = reliable.copy()
        near_house = ndi.binary_dilation(L.building > 0, iterations=max(1, int(round(6 / opt.veg_res))))
        reliable &= ~_upsample(near_house, grid.shape)
        log(f'  {(~reliable & cover).mean():.0%} of the area has too few ground hits or is next to a building - no point symbols there')

    def points_fn(ex):
        """Point symbols from every source in opt.point_sources; clashes are sorted out later."""
        out = []
        if reliable is not None:
            ex = ex | ~reliable
        sources = [('trees' if 'points' in models else 'geometric') if s_ == 'auto' else s_ for s_ in opt.point_sources]
        for src in dict.fromkeys(sources):
            if src == 'geometric' and L is not None:
                out += [f for f in terrain.geometric_points(dtm, grid, ex, reliable, opt.terrain.knoll_min_height_geo,
                                                            opt.terrain.depression_min_depth_geo, opt.terrain.pit_min_depth_geo, log=log)
                        if pnames.get(f.sym) in opt.point_symbols]
            elif src == 'trees' and 'points' in models:
                cnt = {}
                for lab, x, y, pr, major, minor, rank in mlmodels.predict_points(L, models['points'], ex, scale=opt.point_threshold_scale):
                    if lab in opt.point_symbols:
                        out.append(terrain.Feat(psym[lab], 'point', np.array([[x, y]]), meta=dict(score=pr, rank=rank, source='trees')))
                        cnt[lab] = cnt.get(lab, 0) + 1
                log('  point symbols (trained trees): ' + (', '.join(f'{v} {k}s' for k, v in cnt.items()) or 'none'))
            elif src == 'unet' and unet_out is not None:
                from .ml import rasters as mlr
                cnt = {}
                for name in opt.point_symbols:
                    if name in unet_out['marks']:
                        for x, y, sc in mlr.peaks(unet_out['marks'][name].astype(np.float32), grid, opt.unet_point_threshold, 8.0, ex):
                            out.append(terrain.Feat(psym[name], 'point', np.array([[x, y]]),
                                                    meta=dict(score=sc, rank=sc / max(opt.unet_point_threshold, 1e-6), source='unet')))
                            cnt[name] = cnt.get(name, 0) + 1
                log('  point symbols (neural network): ' + (', '.join(f'{v} {k}s' for k, v in cnt.items()) or 'none'))
        return out
    if L is None or not opt.point_sources:
        points_fn = None
    tfeats, aux = terrain.build(dtm, grid, opt.terrain, nodata=water_f | ~have, exclude=excl, log=log, points_fn=points_fn)
    feats += tfeats

    # ---- FOT -------------------------------------------------------------------
    if vec:
        road_fn = None
        if 'roads' in models and models['roads'].get('version', 1) >= 2:
            # all centre lines at once: the model looks at how they are connected
            from .ml import roads as mlroads
            rl, ra = [], []
            for f_ in vec:
                if f_.kind == 'line' and fot.LAYER_ROLES.get(f_.layer.lower()) == 'road':
                    for xy in fot._clip_line(f_.xy, bounds):
                        if curves.length(xy) >= opt.fot.min_line_len:
                            rl.append(xy); ra.append(f_.attrs)
            inside = []
            for xy in rl:
                c_, r_ = grid.cols_rows(xy[:, 0], xy[:, 1])
                inside.append(cover[np.clip(r_, 0, grid.ny - 1), np.clip(c_, 0, grid.nx - 1)].mean() > 0.6)
            m_ = dict(models['roads'], drop_unmapped=opt.road_drop_unmapped)
            idx = [i for i, ok in enumerate(inside) if ok]
            pred, sure = mlroads.predict([rl[i] for i in idx], L, m_, attrs=[ra[i] for i in idx], with_conf=True) if idx else ([], [])
            table = {_line_key(rl[i]): (c, s) for i, c, s in zip(idx, pred, sure)}
            n_attr = sum(1 for i in idx if mlroads.attr_classes(ra[i]))
            log(f'  road classes (trained model): {len(idx)} lines' + (f', {n_attr} also limited by their GeoDanmark attributes or OSM tags' if n_attr else ''))

            def road_fn(xy):
                return table.get(_line_key(xy), (None, None))[0]
            road_fn.everywhere = True
            road_fn.sure = lambda xy: table.get(_line_key(xy), (None, None))[1]
        elif 'roads' in models:
            from .ml import features as mlfeat
            vb = mlfeat.veg_block_raster(L)
            allowed = [c for c in mlfeat.ROAD_CLASSES if c != 'ride']      # FOT centre lines are roads and paths, not rides

            def road_fn(xy):
                c_, r_ = grid.cols_rows(xy[:, 0], xy[:, 1])
                if not cover[np.clip(r_, 0, grid.ny - 1), np.clip(c_, 0, grid.nx - 1)].mean() > 0.6:
                    return None
                return mlmodels.predict_road(xy, L, models['roads'], vb, allowed)
        skip = (('marsh',) if marsh_done else ()) + (('stream',) if (L is not None and opt.ditches != 'off' and not opt.fot_streams) else ())
        feats += fot.build(vec, bounds, dtm, grid, L.intensity if L is not None else None, cover, settle_v, vgrid, opt.fot, log, road_fn, skip)

    # ---- water channels -----------------------------------------------------------
    base_ex = _upsample(water_v | settle_v | build_v, grid.shape) | ~cover
    use_net = unet_out is not None and opt.unet_lines
    net_water = use_net and opt.ditches in ('auto', 'both')
    laz_water = L is not None and (opt.ditches in ('laz', 'both') or (opt.ditches == 'auto' and not net_water))
    drawn_water = np.zeros(grid.shape, bool)
    if opt.fot_streams:
        drawn_water |= _upsample(_line_mask(vec, vgrid, ('stream',), 20.0), grid.shape)
    n_ch = {}
    if net_water:
        from .ml import rasters as mlr
        for xy in mlr.lines(unet_out['marks']['water'].astype(np.float32), grid, opt.unet_line_threshold, 30.0, base_ex | drawn_water):
            q = lwater_straight(xy)
            feats.append(terrain.Feat(fot.S_DITCH, 'line', q, curve=False, meta=dict(source='unet')))
            handoff.set_conf(feats[-1], handoff.mean_along(xy, grid, unet_out['marks']['water']), 'model')
            n_ch['neural network'] = n_ch.get('neural network', 0) + 1
            c_, r_ = grid.frac_cr(q[:, 0], q[:, 1])
            tmp = np.zeros(grid.shape, np.uint8)
            cv2.polylines(tmp, [np.round(np.column_stack([c_, r_])).astype(np.int32)], False, 1, max(1, int(round(16.0 / grid.res))))
            drawn_water |= tmp.astype(bool)
    if laz_water:
        from . import water as lwater
        # a trench along a road is the road's own ditch or the road bed: not drawn
        ex = base_ex | drawn_water | _upsample(_line_mask(vec, vgrid, ('road', 'railway'), 10.0), grid.shape)
        sup = _upsample(_line_mask(vec, vgrid, ('stream',), 16.0), grid.shape)
        for xy, depth, rs in lwater.channels(dtm, grid, ex, sup if sup.any() else None, opt.ditch_threshold, 0.75 * opt.ditch_threshold,
                                             opt.ditch_min_len, log=log, grow=opt.ditch_grow):
            # shallow = minor / seasonal channel (306), deeper = small watercourse (305), as on the example maps
            feats.append(terrain.Feat(fot.S_STREAM if depth >= 0.32 else fot.S_DITCH, 'line', xy, curve=False, meta=dict(source='laz', depth=depth)))
            handoff.set_conf(feats[-1], depth / (depth + max(opt.ditch_threshold, 1e-6)), 'measured')
            n_ch['terrain model'] = n_ch.get('terrain model', 0) + 1
    if n_ch:
        log('  water channels: ' + ', '.join(f'{v} from the {k}' for k, v in n_ch.items())
            + (' (FOT watercourse lines only used as support)' if (vec and not opt.fot_streams) else ''))

    # ---- lines found by the neural network ---------------------------------------
    if use_net:
        from .ml import rasters as mlr
        near_road = _upsample(_line_mask(vec, vgrid, ('road', 'railway'), 24.0), grid.shape)        # FOT already has these
        near_wall = _upsample(_line_mask(vec, vgrid, ('earth_wall',), 20.0), grid.shape)
        cnt = {}
        for name, sym, near in (('earth wall', fot.S_EARTH_WALL, near_wall),
                                ('ride', fot.S_RIDE, near_road), ('path', fot.S_SMALL_PATH, near_road), ('track', fot.S_TRACK, near_road)):
            for xy in mlr.lines(unet_out['marks'][name].astype(np.float32), grid, opt.unet_line_threshold, 30.0, base_ex | near):
                q = curves.smooth(curves.resample(xy, 1.0), 2.0, 1.0)
                feats.append(terrain.Feat(sym, 'line', q, tol=0.4, meta=dict(source='unet')))
                handoff.set_conf(feats[-1], handoff.mean_along(xy, grid, unet_out['marks'][name]), 'model')
                cnt[name] = cnt.get(name, 0) + 1
        log('  lines (neural network): ' + (', '.join(f'{v} {k}' for k, v in cnt.items()) or 'none'))

    # ---- clean-up -----------------------------------------------------------------
    feats = postprocess.drop_points_near_lines(feats, log=log)
    if opt.contour_first:
        feats = postprocess.drop_points_in_loops(feats, log=log)
    feats = postprocess.resolve_points(feats, opt.point_min_dist_mm * opt.scale / 1000.0, log)
    feats = postprocess.limit_point_density(feats, float(cover.sum()) * r * r / 1e6,
                                            dict(knoll=opt.max_knolls_km2, depression=opt.max_depressions_km2, pit=opt.max_pits_km2), pnames, log)
    if opt.cut_contours:
        feats = postprocess.cut_lines_at_points(feats, opt.scale, log)

    # ---- write -----------------------------------------------------------------
    handoff.rate_rest(feats, grid, ground_ok)
    grid_id = export.epsg_to_ocad_grid(epsg)
    geo = export.Georef(opt.scale, bounds, grid_id, north.map_angle(opt.north, bounds, grid_id, log=log))
    ocd_path = out_dir / f'{inp.name}.ocd'
    f = export.write_map(ocd_path, feats, geo, template_strings(images if opt.templates else [], geo, out_dir), opt.symbol_file, log)
    log(f'Wrote {ocd_path}  ({len(f.objects)} objects, {len(f.symbols)} symbols, {len(images)} templates)')
    if opt.routelab:
        code = epsg if epsg else 25832                       # the same assumption as epsg_to_ocad_grid
        try:
            handoff.write(out_dir, inp.name, ocd_path, f.objects, geo, bounds, opt.interval, dtm, have, grid, code, log)
        except (OSError, ValueError) as e:
            log(f'  WARNING: the file for RouteLab was not written ({e}); the map itself is fine')
    result = dict(ocd=ocd_path, features=feats, geo=geo, bounds=bounds, grid=grid, dtm=dtm, file=f)
    if opt.preview:
        img = render.render_file(f, geo.box_mm(bounds), px_per_mm=opt.preview_px_per_mm)
        png = out_dir / f'{inp.name}_preview.png'
        png.write_bytes(cv2.imencode('.png', img)[1].tobytes())      # (cv2.imwrite fails on non-ASCII paths on Windows)
        result['preview'] = png
        log(f'Wrote {png}')
    log(f'Done in {time.time() - t0:.0f} s')
    return result
