"""What AutOmap knows about the map but an .ocd cannot hold, for RouteLab: the terrain model, and for every object
where it came from, how certain it is and (contours) its height.

<name>_RouteLab.zip holds three files:
  <name>.ocd            the map
  <name>_height.tif     terrain model, 2 m cells, metres, UTM
  <name>_objects.json   one entry per object of the .ocd, in the same order:
      sym    symbol number x 1000, as in the .ocd
      src    laser | network | trees | fot | osm | fot+osm
      conf   0..1, left out where nothing is known.  Good for sorting ("look at this one first"), not a probability.
      basis  what conf means: model    = the trained model's own certainty
                              class    = the trained model's certainty about the kind of road or path (not that it exists)
                              ground   = share of the line that lies on ground with enough laser hits
                              measured = how clearly the terrain shows it (0.5 = only just accepted)
      h, dep height of a contour or form line in metres; dep = lower ground inside
      at     a point on the object, UTM metres
"""
from __future__ import annotations
import datetime
import json
import struct
import zipfile
import zlib
from pathlib import Path

import cv2
import numpy as np

from . import __version__
from .geo import Grid, sample

SOURCES = {'unet': 'network', 'trees': 'trees', 'fot': 'fot', 'osm': 'osm', 'fot+osm': 'fot+osm'}
CONTOURS = (101000, 102000, 103000)


def mean_inside(f, grid: Grid, arr):
    """Mean of a raster inside an area feature (its holes left out); None if it covers no cell."""
    rings = []
    for q in [f.xy] + list(f.holes):
        c, r = grid.frac_cr(q[:, 0], q[:, 1])
        rings.append(np.round(np.column_stack([c, r])).astype(np.int32))
    lo = np.maximum(rings[0].min(0), 0)
    hi = np.minimum(rings[0].max(0) + 1, (grid.nx, grid.ny))
    if (hi <= lo).any():
        return None
    m = np.zeros((hi[1] - lo[1], hi[0] - lo[0]), np.uint8)
    cv2.fillPoly(m, [rings[0] - lo], 1)
    for h in rings[1:]:
        cv2.fillPoly(m, [h - lo], 0)
    v = arr[lo[1]:hi[1], lo[0]:hi[0]][m > 0]
    return float(v.mean(dtype=np.float64)) if v.size else None


def mean_along(xy, grid: Grid, arr):
    return float(np.mean(sample(grid, np.asarray(arr, np.float32), xy[:, 0], xy[:, 1])))


def set_conf(f, conf, basis):
    if conf is not None and np.isfinite(conf):
        f.meta['conf'], f.meta['basis'] = float(np.clip(conf, 0.0, 1.0)), basis


def rate_areas(feats, grid: Grid, chance, source):
    """chance: symbol number -> raster with the model's certainty for that symbol."""
    for f in feats:
        if f.kind == 'area' and f.sym in chance:
            f.meta['source'] = source
            set_conf(f, mean_inside(f, grid, chance[f.sym]), 'model')


def rate_rest(feats, grid: Grid, reliable):
    """Contours by the ground below them, point symbols by their score."""
    for f in feats:
        src = f.meta.get('source')
        if f.kind == 'line' and f.sym in CONTOURS and reliable is not None:
            c, r = grid.cols_rows(f.xy[:, 0], f.xy[:, 1])
            set_conf(f, reliable[np.clip(r, 0, grid.ny - 1), np.clip(c, 0, grid.nx - 1)].mean(), 'ground')
        elif f.kind == 'point' and src in ('trees', 'unet') and 'score' in f.meta:
            set_conf(f, f.meta['score'], 'model')
        elif f.kind == 'point' and src == 'geometric' and 'rank' in f.meta:
            k = f.meta['rank'] / 0.7                       # relief divided by the least relief accepted
            set_conf(f, k / (1.0 + k), 'measured')


def write_height(path, z, have, grid: Grid, epsg, res=2.0, nodata=-9999.0):
    """Terrain model as GeoTIFF (float32, Deflate, north up)."""
    f = max(1, int(round(res / grid.res)))
    ny, nx = z.shape[0] // f, z.shape[1] // f
    if not nx or not ny:
        raise ValueError('the map area is too small for a terrain model')
    cut = lambda a: a[:ny * f, :nx * f].reshape(ny, f, nx, f).astype(np.float64)
    w = cut(have).sum(axis=(1, 3))
    s = (cut(z) * cut(have)).sum(axis=(1, 3))
    out = np.where(w > 0, np.round(s / np.maximum(w, 1), 2), nodata).astype('<f4')
    rows = 64
    strips = [zlib.compress(out[r:r + rows].tobytes(), 6) for r in range(0, ny, rows)]
    cell = grid.res * f
    nd = f'{nodata:g}'.encode() + b'\0'
    keys = (1, 1, 0, 3, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, int(epsg))
    n = len(strips)
    tags = [(256, 'I', (nx,)), (257, 'I', (ny,)), (258, 'H', (32,)), (259, 'H', (8,)), (262, 'H', (1,)), (273, 'I', [0] * n), (277, 'H', (1,)),
            (278, 'I', (rows,)), (279, 'I', [len(q) for q in strips]), (339, 'H', (3,)), (33550, 'd', (cell, cell, 0.0)),
            (33922, 'd', (0.0, 0.0, 0.0, grid.x0, grid.y1, 0.0)), (34735, 'H', keys), (42113, 's', nd)]
    code = {'H': (3, 2), 'I': (4, 4), 'd': (12, 8), 's': (2, 1)}

    def pack(offsets):
        ifd, extra = [], b''
        at = 8 + 2 + 12 * len(tags) + 4
        for tag, t, v in tags:
            v = offsets if tag == 273 else v
            raw = v if t == 's' else struct.pack(f'<{len(v)}{t}', *v)
            if len(raw) <= 4:
                val = raw.ljust(4, b'\0')
            else:
                extra += b'\0' * (-(at + len(extra)) % 8)
                val = struct.pack('<I', at + len(extra))
                extra += raw
            ifd.append(struct.pack('<HHI', tag, code[t][0], len(v)) + val)
        return b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(tags)) + b''.join(ifd) + b'\0' * 4 + extra

    start = len(pack([0] * n))
    head = pack([start + sum(len(q) for q in strips[:i]) for i in range(n)])
    Path(path).write_bytes(head + b''.join(strips))


def object_list(objs):
    out = []
    for o in objs:
        f = o.feat
        e = dict(sym=int(o.symbol), src=SOURCES.get(f.meta.get('source'), 'laser'))
        if 'conf' in f.meta:
            e.update(conf=round(f.meta['conf'], 2), basis=f.meta['basis'])
        if 'level' in f.meta:
            e['h'] = round(f.meta['level'], 2)
            if f.meta.get('depression'):
                e['dep'] = True
        p = f.xy[len(f.xy) // 2 if f.kind == 'line' else 0]
        e['at'] = [round(float(p[0]), 1), round(float(p[1]), 1)]
        out.append(e)
    return out


def write(out_dir, name, ocd_path, objs, geo, bounds, interval, dtm, have, grid, epsg, log=print):
    out_dir = Path(out_dir)
    hname, jname, zname = f'{name}_height.tif', f'{name}_objects.json', out_dir / f'{name}_RouteLab.zip'
    items = object_list(objs)
    info = dict(format='automap-objects', version=1, automap=__version__, made=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
                map=Path(ocd_path).name, height=hname, scale=geo.scale, interval=interval, epsg=int(epsg), units='UTM metres (origin, bounds, at)',
                origin=[geo.e0, geo.n0], angle=geo.angle, bounds=[float(v) for v in bounds])
    text = json.dumps(info, ensure_ascii=False)[:-1] + ', "objects": [\n' + ',\n'.join(json.dumps(e) for e in items) + '\n]}\n'
    tif = out_dir / hname
    write_height(tif, dtm, have, grid, epsg)
    with zipfile.ZipFile(zname, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(ocd_path, Path(ocd_path).name)
        z.write(tif, hname)
        z.writestr(jname, text.encode('utf-8'))
    tif.unlink()                                            # it is in the zip
    rated = sum('conf' in e for e in items)
    log(f'Wrote {zname}  (for RouteLab: the map, the terrain model and the source of {len(items)} objects, {rated} with a certainty)')
    return zname
