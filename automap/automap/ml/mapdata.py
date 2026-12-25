"""Read an existing orienteering map (.ocd) as training labels in world coordinates."""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .. import ocd, render
from ..geo import Grid

CUT_SYMBOL = 1203          # "1.2.3 cut": private area symbol marking the part of the map to learn from

# land-cover classes (raster label values)
FOREST, OPEN, ROUGH, SLOW, WALK, FIGHT, IGNORE = 0, 1, 2, 3, 4, 5, 255
VEG_NAMES = ['forest', 'open', 'rough open', 'slow', 'walk', 'fight']


def _is(desc, *words):
    d = desc.lower()
    return all(w in d for w in words)


def veg_class(sym: ocd.Symbol):
    """Land-cover class of an area symbol, None if it is not a land-cover symbol.
    Goes by ISOM number first, by name for odd numbering."""
    if sym.type != ocd.T_AREA:
        return None
    n, d = sym.number // 1000, sym.description.lower()
    if n in (301, 302, 307, 501, 520, 521, 522, 526, 206, 214) or 'water' in d or 'paved' in d or 'building' in d or 'shall not' in d:
        return IGNORE
    if 'one direction' in d or 'good visib' in d or 'undergrowth' in d:
        return None                      # hatch overlays do not change the base class
    if n in (401, 412, 413, 414) or (n == 402 and 'rough' not in d):
        return OPEN
    if n in (403, 404):
        return ROUGH
    if n == 406:
        return SLOW
    if n == 408:
        return WALK
    if n == 410 and 'fallen' not in d:
        return FIGHT
    return None


# point symbols we try to learn: ISOM number -> label
POINT_LABELS = {109: 'knoll', 110: 'knoll', 111: 'depression', 112: 'pit',
                204: 'boulder', 205: 'boulder', 207: 'boulder', 417: 'tree', 418: 'bush', 419: 'vegfeature'}
# line symbols: ISOM number -> label
LINE_LABELS = {502: 'wide road', 503: 'road', 504: 'track', 505: 'footpath', 506: 'small path',
               507: 'indistinct path', 508: 'ride', 304: 'stream', 305: 'stream', 306: 'ditch',
               105: 'earth wall', 106: 'earth wall', 107: 'gully', 108: 'gully',
               101: 'contour', 102: 'contour', 103: 'form line'}


@dataclass
class MapLabels:
    name: str
    scale: float
    cut: np.ndarray                       # world polygon (n,2)
    points: list = field(default_factory=list)    # (label, x, y)
    lines: list = field(default_factory=list)     # (label, xy world)
    areas: list = field(default_factory=list)     # (veg class, colour rank, [rings world])
    under: list = field(default_factory=list)     # (1 = undergrowth slow 407, 2 = undergrowth walk 409, [rings world])
    marsh: list = field(default_factory=list)     # (1 = marsh 308 / uncrossable marsh 307, 2 = indistinct marsh 310, [rings world])

    @property
    def bounds(self):
        return (self.cut[:, 0].min(), self.cut[:, 1].min(), self.cut[:, 0].max(), self.cut[:, 1].max())


class MapGeoref:
    def __init__(self, f: ocd.OcdFile):
        sp = f.scale_par()
        self.scale = float(sp.get('m', 10000))
        self.x0, self.y0 = float(sp.get('x', 0)), float(sp.get('y', 0))
        # 'a' is the angle from paper-up to grid north, so paper -> world turns by -a.
        # (Checked on one map: with -2.2 deg 78 % of the mapped knolls sit on a
        # LiDAR bump, with +2.2 deg 16 %.)
        a = -math.radians(float(sp.get('a', 0)))
        self.ca, self.sa = math.cos(a), math.sin(a)
        self.k = self.scale / 100000.0          # metres per 0.01 mm

    def to_world(self, c):
        c = np.asarray(c, np.float64) * self.k
        return np.column_stack([self.x0 + c[:, 0] * self.ca - c[:, 1] * self.sa,
                                self.y0 + c[:, 0] * self.sa + c[:, 1] * self.ca])


def read_map(path) -> MapLabels:
    f = ocd.read(path)
    g = MapGeoref(f)
    sym = f.symbol_by_number()
    cuts = [o for o in f.objects if o.symbol == CUT_SYMBOL]
    if not cuts:
        raise ValueError(f'{path}: no object with symbol 1.203 (cut) found')
    cut = g.to_world(render.flatten(cuts[0].coords, cuts[0].xflags, cuts[0].yflags)[0])
    rank = {c['number']: i for i, c in enumerate(f.colors())}
    ml = MapLabels(Path(path).stem, g.scale, cut)
    cutc = cut.astype(np.float32).reshape(-1, 1, 2)
    for o in f.objects:
        s = sym.get(o.symbol)
        if s is None or o.symbol == CUT_SYMBOL or len(o.coords) == 0:
            continue
        n = s.number // 1000
        if o.type == ocd.T_POINT:
            lab = POINT_LABELS.get(n)
            if lab:
                x, y = g.to_world(o.coords[:1])[0]
                if cv2.pointPolygonTest(cutc, (float(x), float(y)), False) >= 0:
                    ml.points.append((lab, x, y))
        elif o.type == ocd.T_LINE:
            lab = LINE_LABELS.get(n)
            if lab and s.type == ocd.T_LINE:
                for part in render.flatten(o.coords, o.xflags, o.yflags, steps=10):
                    w = g.to_world(part)
                    m = w.mean(0)
                    if cv2.pointPolygonTest(cutc, (float(m[0]), float(m[1])), False) >= 0:
                        ml.lines.append((lab, w))
        elif o.type == ocd.T_AREA:
            if s.type == ocd.T_AREA and n in (307, 308, 310):
                ml.marsh.append((2 if n == 310 else 1, [g.to_world(p) for p in render.flatten(o.coords, o.xflags, o.yflags, steps=6)]))
            if s.type == ocd.T_AREA and n in (407, 409):
                ml.under.append((1 if n == 407 else 2, [g.to_world(p) for p in render.flatten(o.coords, o.xflags, o.yflags, steps=6)]))
            vc = veg_class(s)
            if vc is not None:
                rings = [g.to_world(p) for p in render.flatten(o.coords, o.xflags, o.yflags, steps=6)]
                col = s.info.get('fill_color', 0) if s.info.get('fill_on') else (s.colors[0] if s.colors else 0)
                ml.areas.append((vc, rank.get(col, 0), rings))
    return ml


def rasterize_cut(ml: MapLabels, grid: Grid):
    m = np.zeros(grid.shape, np.uint8)
    c, r = grid.frac_cr(ml.cut[:, 0], ml.cut[:, 1])
    cv2.fillPoly(m, [np.round(np.column_stack([c + 0.5, r + 0.5])).astype(np.int32)], 1)
    return m.astype(bool)


def rasterize_veg(ml: MapLabels, grid: Grid):
    """Land-cover label raster: areas painted bottom colour first, like the
    map is printed; outside the cut = IGNORE."""
    lab = np.zeros(grid.shape, np.uint8)
    for vc, rk, rings in sorted(ml.areas, key=lambda a: -a[1]):
        pts = []
        for ring in rings:
            c, r = grid.frac_cr(ring[:, 0], ring[:, 1])
            pts.append(np.round(np.column_stack([c + 0.5, r + 0.5]) * 16).astype(np.int32))
        cv2.fillPoly(lab, pts, int(vc), cv2.LINE_8, 4)
    lab[~rasterize_cut(ml, grid)] = IGNORE
    return lab


def rasterize_marsh(ml: MapLabels, grid: Grid):
    """Marsh as a raster: 0 none, 1 marsh, 2 indistinct marsh."""
    return rasterize_under(ml, grid, [(3 - v, r) for v, r in ml.marsh], flip=True)


def rasterize_under(ml: MapLabels, grid: Grid, items=None, flip=False):
    """Undergrowth hatch (407 / 409) as a raster: 0 none, 1 slow, 2 walk."""
    lab = np.zeros(grid.shape, np.uint8)
    for level, rings in sorted(ml.under if items is None else items, key=lambda a: a[0]):
        pts = []
        for ring in rings:
            c, r = grid.frac_cr(ring[:, 0], ring[:, 1])
            pts.append(np.round(np.column_stack([c + 0.5, r + 0.5]) * 16).astype(np.int32))
        cv2.fillPoly(lab, pts, int(3 - level if flip else level), cv2.LINE_8, 4)
    return lab
