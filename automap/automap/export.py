"""Map features (world coordinates) -> OCD objects and file."""
from __future__ import annotations
from pathlib import Path

import numpy as np

from . import curves, ocd
from .terrain import Feat, S_ELONG_KNOLL, S_FORM_SLOPELINE, S_SLOPELINE

DEFAULT_SYMBOLS = Path(__file__).with_name('data') / 'isom2017-2.ocd'

# if a symbol number is missing in the symbol set, try these instead
FALLBACKS = {
    301001: [301000], 301002: [301000], 520004: [520000], 502002: [502000, 503000],
    105100: [105000], 513100: [513000], 410002: [410000], 104000: [104001],
    101001: [], 103001: [], 521003: [521000],
}

# point symbols that show a direction in the terrain; all others stand upright on the map
DIRECTED = {S_SLOPELINE, S_FORM_SLOPELINE, S_ELONG_KNOLL}


class Georef:
    """World (projected, metres) <-> paper (0.01 mm) transform."""

    def __init__(self, scale, bounds, grid_id=2032, angle=0.0):
        """angle (degrees): grid -> magnetic north, east positive (the `a` of the OCAD scale string).
        Paper up is then magnetic north: world offsets from (e0, n0) are turned counter-clockwise by `angle`."""
        self.angle = float(angle)
        self._c, self._s = np.cos(np.radians(self.angle)), np.sin(np.radians(self.angle))
        self.scale = float(scale)
        x0, y0, x1, y1 = bounds
        self.e0 = round((x0 + x1) / 2 / 100.0) * 100.0
        self.n0 = round((y0 + y1) / 2 / 100.0) * 100.0
        self.grid_id = grid_id
        self.k = 100000.0 / self.scale          # 0.01 mm per metre

    def to_paper(self, xy):
        xy = np.asarray(xy, np.float64)
        dx, dy = xy[:, 0] - self.e0, xy[:, 1] - self.n0
        return np.column_stack([(dx * self._c - dy * self._s) * self.k, (dx * self._s + dy * self._c) * self.k])

    def box_mm(self, bounds):
        """Paper box (mm) around a world box; on a turned map that is larger than the box itself."""
        x0, y0, x1, y1 = bounds
        p = self.to_paper([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]) / 100.0
        return (*p.min(axis=0), *p.max(axis=0))

    def mm(self, x, y):
        dx, dy = x - self.e0, y - self.n0
        return ((dx * self._c - dy * self._s) * self.k / 100.0, (dx * self._s + dy * self._c) * self.k / 100.0)


def epsg_to_ocad_grid(epsg):
    """OCAD grid/zone id for the common UTM codes (ETRS89 / WGS84)."""
    if epsg is None:
        return 2032
    if 25828 <= epsg <= 25838:
        return 2000 + epsg - 25800
    if 32601 <= epsg <= 32660:
        return 2000 + epsg - 32600
    return 1000        # unknown: plain metric grid


def _ring_coords(geo: Georef, xy, closed, curve, tol):
    """-> (int coords (n,2), xflags, yflags) for one ring / line."""
    if curve and len(xy) >= 4:
        c, k = curves.fit_bezier(xy, closed=closed, tol=tol, corner_tol=max(2.5 * tol, 0.8))
    else:
        c, k = xy, np.zeros(len(xy), np.uint8)
    pc = np.round(geo.to_paper(c)).astype(np.int64)
    # drop repeated anchors (only between plain points)
    keep = np.ones(len(pc), bool)
    for i in range(1, len(pc)):
        if k[i] == 0 and k[i - 1] == 0 and pc[i, 0] == pc[i - 1, 0] and pc[i, 1] == pc[i - 1, 1]:
            keep[i] = False
    pc, k = pc[keep], k[keep]
    xf = np.where(k == 1, ocd.X_CTL1, np.where(k == 2, ocd.X_CTL2, 0)).astype(np.uint8)
    yf = np.zeros(len(pc), np.uint8)
    return pc, xf, yf


def to_objects(feats, geo: Georef, symbols: set, log=print):
    objs, missing = [], {}
    for f in feats:
        sym = f.sym
        if sym not in symbols:
            alt = next((a for a in FALLBACKS.get(sym, []) if a in symbols), None)
            if alt is None:
                missing[sym] = missing.get(sym, 0) + 1
                continue
            sym = alt
        if f.kind == 'point':
            pc = np.round(geo.to_paper(f.xy[:1])).astype(np.int64)
            turn = geo.angle if f.sym in DIRECTED else 0.0      # the map is turned, so the direction turns with it
            ang = int(round(((f.angle + turn) % 360.0) * 10)) % 3600
            objs.append(ocd.Obj(sym, ocd.T_POINT, pc, np.zeros(1, np.uint8), np.zeros(1, np.uint8), angle=ang, feat=f))
        elif f.kind == 'line':
            pc, xf, yf = _ring_coords(geo, f.xy, f.closed, f.curve, f.tol)
            if len(pc) >= 2:
                objs.append(ocd.Obj(sym, ocd.T_LINE, pc, xf, yf, feat=f))
        elif f.kind == 'area':
            pc, xf, yf = _ring_coords(geo, f.xy, True, f.curve, f.tol)
            if len(pc) < 4:
                continue
            parts = [(pc, xf, yf)]
            for h in f.holes:
                hc, hx, hy = _ring_coords(geo, h, True, f.curve, f.tol)
                if len(hc) >= 4:
                    hy = hy.copy(); hy[0] |= ocd.Y_HOLE
                    parts.append((hc, hx, hy))
            objs.append(ocd.Obj(sym, ocd.T_AREA, np.vstack([q[0] for q in parts]),
                                np.concatenate([q[1] for q in parts]), np.concatenate([q[2] for q in parts]), feat=f))
    for s, n in missing.items():
        log(f'  WARNING: symbol {s // 1000}.{s % 1000:03d} is not in the symbol set - {n} objects skipped')
    return objs


def write_map(path, feats, geo: Georef, templates=(), symbol_file=None, log=print):
    base = ocd.read(symbol_file or DEFAULT_SYMBOLS)
    out = ocd.OcdFile(12)
    out.symbols = base.symbols
    out.strings = [(t, o, s) for (t, o, s) in base.strings if t in (9, 10)]
    out.strings.append((1039, 0, ocd.scale_string(geo.scale, geo.e0, geo.n0, geo.grid_id, getattr(geo, 'angle', 0.0))))
    out.strings.append((1030, 0, ocd.view_string(0, 0, 1.0)))
    for t in templates:
        out.strings.append((8, 0, t))
    out.objects = to_objects(feats, geo, {s.number for s in base.symbols}, log)
    ocd.write(out, path)
    return out
