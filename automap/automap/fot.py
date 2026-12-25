"""GeoDanmark / FOT vector data (DXF layers) -> map features."""
from __future__ import annotations
import dataclasses
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy import ndimage as ndi

from . import curves
from .dxf import Feature, ring_area
from .geo import Grid, sample
from .terrain import Feat

# symbol numbers
S_LAKE, S_LAKE_BORDER = 301001, 301002
S_STREAM_BIG, S_STREAM, S_DITCH = 304000, 305000, 306000
S_MARSH = 308000
S_BUILDING, S_BUILDING_MIN = 521000, 521003
S_WIDE_ROAD, S_ROAD, S_TRACK, S_PATH, S_SMALL_PATH, S_INDISTINCT_PATH, S_RIDE = 502002, 503000, 504000, 505000, 506000, 507000, 508000
ROAD_SYMBOLS = {'wide road': S_WIDE_ROAD, 'road': S_ROAD, 'track': S_TRACK, 'footpath': S_PATH, 'small path': S_SMALL_PATH,
                'indistinct path': S_INDISTINCT_PATH, 'ride': S_RIDE}
ROAD_NAMES = {v: k for k, v in ROAD_SYMBOLS.items()}
S_RAILWAY, S_POWERLINE, S_MAJOR_POWERLINE = 509000, 510000, 511000
S_EARTH_BANK, S_EARTH_WALL, S_WALL, S_FENCE, S_HEDGE = 104000, 105100, 513100, 516000, 410002
S_TREE, S_PAVED = 417000, 501001
S_TOWER, S_SMALL_TOWER = 524000, 525000

# layer name (lower case, as exported by mapmagic / GeoDanmark) -> role
LAYER_ROLES = {
    'soe': 'water', 'bassin': 'water', 'hav': 'water', 'havn': 'water',
    'vandloebsmidte': 'stream', 'vandloebskant': 'stream_bank', 'afvandingsgroeft': 'stream',
    'vaadomraade': 'marsh',
    'bygning': 'building', 'drivhus': 'building', 'tank': 'building', 'silo': 'building',
    'vejmidte': 'road', 'vejkant': 'road_edge',
    'jernbane': 'railway', 'jernbanemidte': 'railway',
    'hoejspaendingsledning': 'powerline', 'hojspaendingsledning': 'powerline',
    'skraent': 'ignore',      # FOT slopes are not wanted on the map
     'dige': 'earth_wall', 'hegn': 'hedge', 'trafikhegn': 'fence',
    'trae': 'tree', 'traegruppe': 'tree',
    'telemast': 'tower', 'vindmoelle': 'tower',
    'mast': 'ignore',         # lamp posts and the like: not drawn
    'parkering': 'paved',
    'skov': 'forest', 'brugsgraense': 'landuse', 'bygvaerk': 'structure',
    'lavbebyggelse': 'settlement', 'hoejbebyggelse': 'settlement', 'bykerne': 'settlement', 'industri': 'settlement',
    'erhverv': 'settlement', 'bebyggelse': 'settlement', 'kyst': 'coast',
    'osm_farmland': 'farmland', 'osm_open': 'openland',
}
AREA_ROLES = ('water', 'building', 'marsh', 'paved', 'settlement', 'forest')
S_SETTLEMENT = 520004


def polygonize(feats, log=print):
    """Some exports (the plain GeoDanmark DXF) give lakes, buildings and
    built-up areas as closed lines instead of filled areas.  Turn those into
    polygons; a ring that lies inside another ring of the same layer becomes a
    hole in it (an island in a lake)."""
    out, rings = [], {}
    for f in feats:
        role = LAYER_ROLES.get(f.layer.lower())
        if f.kind == 'line' and role in AREA_ROLES and len(f.xy) >= 4 and np.allclose(f.xy[0], f.xy[-1], atol=0.01):
            if abs(ring_area(f.xy)) >= 1.0:
                rings.setdefault(f.layer.lower(), []).append(f)
            continue
        out.append(f)
    n = 0
    for layer, fs in rings.items():
        fs.sort(key=lambda f: -abs(ring_area(f.xy)))
        cnts = [f.xy.astype(np.float32).reshape(-1, 1, 2) for f in fs]
        polys = []                                    # (feature, holes)
        owner = {}
        for i, f in enumerate(fs):
            pt = (float(f.xy[0, 0]), float(f.xy[0, 1]))
            inside = [j for j in range(i) if cv2.pointPolygonTest(cnts[j], pt, False) > 0]
            if len(inside) % 2 == 1 and inside[-1] in owner:
                polys[owner[inside[-1]]][1].append(f.xy)
            else:
                owner[i] = len(polys)
                polys.append((f, []))
        for f, holes in polys:
            out.append(Feature(f.layer, 'polygon', f.xy, f.z, True, holes, dict(f.attrs)))
            n += 1
    if n:
        log(f'  {n} closed outline(s) in the vector data read as areas (lakes, buildings, built-up areas)')
    return out



@dataclass
class FotParams:
    min_lake_area: float = 30.0
    min_building_area: float = 6.0
    min_line_len: float = 12.0
    hedge_min_len: float = 25.0
    min_building_mm: float = 0.5         # a smaller building (side, mm on the map) is drawn with the minimum-size symbol
    scale: float = 10000.0
    smooth_sigma: float = 1.5            # smoothing of natural lines (streams, shores)
    road_widths: tuple = (4.5, 3.0, 2.0)  # visible width (m) limits: road / vehicle track / footpath / small path
    default_path: int = 505000           # symbol for roads/paths that cannot be measured
    classify_roads: bool = True
    harmonise_roads: bool = True         # one class along a road between junctions; wide road only in built-up areas


def dedupe(feats):
    seen, out = set(), []
    for f in feats:
        key = (f.layer, f.kind, len(f.xy), round(float(f.xy[:, 0].sum()), 2), round(float(f.xy[:, 1].sum()), 2))
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def cut_line(xy, s0, s1):
    """The part of polyline xy between arc lengths s0 and s1 (original vertices kept)."""
    d = np.hypot(*np.diff(xy, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    s0, s1 = max(0.0, s0), min(cum[-1], s1)
    inner = (cum > s0) & (cum < s1)
    pts = [[np.interp(s0, cum, xy[:, 0]), np.interp(s0, cum, xy[:, 1])]]
    pts += xy[inner].tolist()
    pts.append([np.interp(s1, cum, xy[:, 0]), np.interp(s1, cum, xy[:, 1])])
    return np.array(pts, float)


def _runs(mask):
    """(start, end) index pairs (end exclusive) of the True runs of a boolean array."""
    m = np.concatenate([[False], mask, [False]]).astype(np.int8)
    d = np.diff(m)
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def uncovered_pieces(xy, covered_fn, step=2.0, min_covered=10.0, min_piece=8.0):
    """The parts of a line that no other line covers.

    covered_fn(points) -> boolean array: is each point within the tolerance of
    another line.  A covered stretch shorter than min_covered (a junction where
    two lines run together for a moment, or a crossing) does not count as
    covered, so lines stay connected at junctions.  A piece keeps one sample
    (about `step` m) of the covered stretch on each side, so it still reaches
    the line it branches off.  Returns a list of polylines: [xy] unchanged when
    nothing is covered, [] when everything is."""
    L = float(np.hypot(*np.diff(xy, axis=0).T).sum())
    if L <= 0:
        return [xy]
    n = max(int(np.ceil(L / step)), 1)
    s = np.linspace(0.0, L, n + 1)
    d = np.hypot(*np.diff(xy, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(d)])
    pts = np.column_stack([np.interp(s, cum, xy[:, 0]), np.interp(s, cum, xy[:, 1])])
    cov = np.asarray(covered_fn(pts), bool)
    if not cov.any():
        return [xy]
    if cov.all():
        return []
    for a, b in _runs(cov):
        if (s[b - 1] - s[a]) + step < min_covered:
            cov[a:b] = False
    if not cov.any():
        return [xy]
    out = []
    for a, b in _runs(~cov):
        a0, b0 = max(a - 1, 0), min(b, n)              # one covered sample on each side
        if s[b0] - s[a0] >= min_piece:
            out.append(cut_line(xy, s[a0], s[b0]))
    return out


def dedupe_roads(feats, dist=3.0, log=print, roles=('road',)):
    """Two centre lines that run on top of each other (the same road given by
    two FOT files that overlap, by FOT and OSM, or twice by OSM) are drawn
    once: the line that comes first in the list wins, the later one keeps only
    what the earlier ones do not cover."""
    from scipy.spatial import cKDTree
    idx = [i for i, f in enumerate(feats) if f.kind == 'line' and LAYER_ROLES.get(f.layer.lower()) in roles and len(f.xy) >= 2]
    if len(idx) < 2:
        return feats
    samples, owner = [], []
    for k, i in enumerate(idx):
        q = curves.resample(feats[i].xy, 2.0) if curves.length(feats[i].xy) > 2 else feats[i].xy
        samples.append(q); owner.append(np.full(len(q), k))
    P, O = np.vstack(samples), np.concatenate(owner)
    tree = cKDTree(P)
    new = {}
    n_drop = n_cut = 0
    removed = 0.0
    for k, i in enumerate(idx):
        f = feats[i]

        def covered(pts, k=k):
            hits = tree.query_ball_point(pts, dist)
            return np.array([any(O[j] < k for j in h) for h in hits], bool)
        pieces = uncovered_pieces(f.xy, covered)
        if len(pieces) == 1 and pieces[0] is f.xy:
            continue
        L0 = curves.length(f.xy)
        kept = sum(curves.length(q) for q in pieces)
        removed += max(L0 - kept, 0.0)
        new[i] = [dataclasses.replace(f, xy=q, attrs=dict(f.attrs)) for q in pieces]
        n_drop += not pieces
        n_cut += bool(pieces)
    if not new:
        return feats
    out = []
    for i, f in enumerate(feats):
        out += new.get(i, [f])
    log(f'  Overlapping roads/paths: {n_drop} duplicate line(s) removed, {n_cut} trimmed ({removed:.0f} m drawn twice dropped)')
    return out


def rasterize(feats, grid: Grid, roles):
    """Boolean mask of polygon features with the given roles."""
    m = np.zeros(grid.shape, np.uint8)
    for f in feats:
        if f.kind != 'polygon' or LAYER_ROLES.get(f.layer.lower()) not in roles:
            continue
        rings = [f.xy] + list(f.holes)
        pts = []
        for r in rings:
            c, rr = grid.frac_cr(r[:, 0], r[:, 1])
            pts.append(np.round(np.column_stack([c + 0.5, rr + 0.5]) * 16).astype(np.int32))
        cv2.fillPoly(m, pts, 1, cv2.LINE_8, 4)
    return m.astype(bool)


def _clip_line(xy, bounds):
    """Split a polyline at the map frame; returns list of pieces inside."""
    x0, y0, x1, y1 = bounds
    inside = (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
    if inside.all():
        return [xy]
    out, cur = [], []
    for i in range(len(xy)):
        if inside[i]:
            cur.append(xy[i])
        elif cur:
            out.append(np.array(cur)); cur = []
    if cur:
        out.append(np.array(cur))
    return [o for o in out if len(o) >= 2]


def road_profile(xy, inten, grid: Grid, half=8.0, step=3.0):
    """Width (m) and contrast of the band that a road or path leaves in the
    LiDAR ground-intensity image.  Returns (width, contrast); width is nan
    when nothing distinct is visible."""
    q = curves.resample(xy, step)
    if len(q) < 4:
        return np.nan, 0.0
    t = np.gradient(q, axis=0)
    n = np.column_stack([-t[:, 1], t[:, 0]])
    n /= (np.hypot(n[:, 0], n[:, 1])[:, None] + 1e-12)
    offs = np.arange(-half, half + 0.01, 0.5)
    prof = np.array([sample(grid, inten, q[:, 0] + o * n[:, 0], q[:, 1] + o * n[:, 1]) for o in offs])
    med = np.median(prof, axis=1)
    med = ndi.uniform_filter1d(med, 3, mode='nearest')
    ic = len(offs) // 2
    centre = med[ic - 1:ic + 2].mean()
    left, right = med[offs <= -5.0].mean(), med[offs >= 5.0].mean()
    # compare with the side that differs least (roads often follow a boundary)
    far = left if abs(centre - left) < abs(centre - right) else right
    contrast = centre - far
    if abs(contrast) < 0.07:
        return np.nan, float(contrast)
    rel = (med - far) / contrast
    inside = rel > 0.5
    i0 = ic
    while i0 > 0 and inside[i0 - 1]:
        i0 -= 1
    i1 = ic
    while i1 < len(offs) - 1 and inside[i1 + 1]:
        i1 += 1
    return float((i1 - i0 + 1) * 0.5), float(contrast)


def road_bed(xy, dtm, grid: Grid, half=7.0, step=3.0):
    """Width (m) of a built road bed in the terrain model: the flat strip
    around the centre line that is bounded by shoulders or ditches on both
    sides.  nan if there is no such strip."""
    q = curves.resample(xy, step)
    if len(q) < 4:
        return np.nan
    t = np.gradient(q, axis=0)
    n = np.column_stack([-t[:, 1], t[:, 0]])
    n /= (np.hypot(n[:, 0], n[:, 1])[:, None] + 1e-12)
    offs = np.arange(-half, half + 0.01, 0.5)
    z = np.array([sample(grid, dtm, q[:, 0] + o * n[:, 0], q[:, 1] + o * n[:, 1]) for o in offs])
    ic = len(offs) // 2
    dz = np.median(np.abs(z - z[ic]), axis=1)
    flat = dz < 0.12
    i0 = ic
    while i0 > 0 and flat[i0 - 1]:
        i0 -= 1
    i1 = ic
    while i1 < len(offs) - 1 and flat[i1 + 1]:
        i1 += 1
    if i0 < 4 or i1 > len(offs) - 5:
        return np.nan                       # flat all the way: nothing to see
    if dz[i0 - 4:i0].max() < 0.2 or dz[i1 + 1:i1 + 5].max() < 0.2:
        return np.nan                       # no shoulder on one side
    return float((i1 - i0 + 1) * 0.5)


_ROAD_ORDER = [S_INDISTINCT_PATH, S_SMALL_PATH, S_PATH, S_TRACK, S_ROAD, S_WIDE_ROAD]


def _harmonise_roads(feats, cap_wide=True):
    """FOT cuts a road into many short pieces and each piece was classified
    on its own.  Pieces that follow each other without a junction in between
    get one common class (the length-weighted middle one).  With cap_wide
    (the older road models) nothing outside built-up areas is drawn wider
    than 'road'."""
    roads = [f for f in feats if f.meta.get('road') and f.sym in _ROAD_ORDER]
    if not roads:
        return
    key = lambda p: (int(round(p[0])), int(round(p[1])))
    ends = {}
    for i, f in enumerate(roads):
        for p in (f.xy[0], f.xy[-1]):
            ends.setdefault(key(p), []).append(i)
    parent = list(range(len(roads)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for ids in ends.values():
        if len(ids) == 2 and ids[0] != ids[1]:          # exactly two pieces meet: same road
            parent[find(ids[0])] = find(ids[1])
    groups = {}
    for i in range(len(roads)):
        groups.setdefault(find(i), []).append(i)
    for ids in groups.values():
        rank = np.array([_ROAD_ORDER.index(roads[i].sym) for i in ids])
        w = np.array([curves.length(roads[i].xy) for i in ids])
        o = np.argsort(rank)
        cw = np.cumsum(w[o])
        r = int(rank[o][np.searchsorted(cw, 0.5 * cw[-1])])
        if cap_wide and not any(roads[i].meta.get('urban') for i in ids):
            r = min(r, _ROAD_ORDER.index(S_ROAD))
        for i in ids:
            roads[i].sym = _ROAD_ORDER[r]


def build(feats, grid_bounds, dtm=None, dtm_grid: Grid = None, intensity=None, int_valid=None,
          settlement=None, set_grid: Grid = None, p: FotParams = FotParams(), log=print, road_fn=None, skip_roles=()):
    """Translate FOT features into map features (world coordinates)."""
    out = []
    counts = {}

    def add(f, name):
        out.append(f)
        counts[name] = counts.get(name, 0) + 1

    def in_settlement(xy):
        if settlement is None:
            return False
        c, r = set_grid.cols_rows(xy[:, 0], xy[:, 1])
        ok = (c >= 0) & (c < set_grid.nx) & (r >= 0) & (r < set_grid.ny)
        if not ok.any():
            return False
        return settlement[r[ok], c[ok]].mean() > 0.5

    def each():
        """Every vector feature in turn; what was drawn from it remembers whether it is FOT or OpenStreetMap."""
        for f in feats:
            n = len(out)
            yield f
            src = f.attrs.get('source')
            for ft in out[n:]:
                ft.meta['source'] = src if src in ('osm', 'fot+osm') else 'fot'

    banks = [f for f in feats if LAYER_ROLES.get(f.layer.lower()) == 'stream_bank']
    bank_pts = np.vstack([curves.resample(f.xy, 2.0) for f in banks]) if banks else None
    bank_tree = None
    if bank_pts is not None:
        from scipy.spatial import cKDTree
        bank_tree = cKDTree(bank_pts)

    for f in each():
        role = LAYER_ROLES.get(f.layer.lower())
        if role is None or role in ('ignore', 'forest', 'landuse', 'structure', 'stream_bank', 'coast', 'road_edge') or role in skip_roles:
            continue
        if f.kind == 'polygon':
            area = abs(ring_area(f.xy))
            ring = np.vstack([f.xy, f.xy[:1]]) if not np.allclose(f.xy[0], f.xy[-1]) else f.xy
            holes = [np.vstack([h, h[:1]]) if not np.allclose(h[0], h[-1]) else h for h in f.holes]
            if role == 'water':
                if area < p.min_lake_area:
                    continue
                q = curves.smooth(curves.resample(ring, 1.0, True), p.smooth_sigma, 1.0, True)
                hs = [curves.smooth(curves.resample(h, 1.0, True), p.smooth_sigma, 1.0, True) for h in holes if abs(ring_area(h)) > 20]
                add(Feat(S_LAKE, 'area', q, holes=hs, closed=True, tol=0.3), 'lake')
                add(Feat(S_LAKE_BORDER, 'line', q, closed=True, tol=0.3), 'lake border')
                for h in hs:
                    out.append(Feat(S_LAKE_BORDER, 'line', h, closed=True, tol=0.3))
            elif role == 'marsh':
                q = curves.smooth(curves.resample(ring, 1.0, True), 2.0, 1.0, True)
                add(Feat(S_MARSH, 'area', q, holes=holes, closed=True, tol=0.5), 'marsh')
            elif role == 'building':
                if area < p.min_building_area:
                    continue
                if area < (p.min_building_mm * p.scale / 1000.0) ** 2:
                    add(Feat(S_BUILDING_MIN, 'point', ring[:-1].mean(axis=0)[None, :]), 'small building')
                else:
                    add(Feat(S_BUILDING, 'area', ring, holes=holes, closed=True, curve=False), 'building')
            elif role == 'settlement':
                # private ground: straight edges and corners, as the plots are
                add(Feat(S_SETTLEMENT, 'area', curves.simplify(ring, 1.0), holes=[curves.simplify(h, 1.0) for h in holes],
                         closed=True, curve=False), 'built-up area')
            elif role == 'paved':
                add(Feat(S_PAVED, 'area', ring, holes=holes, closed=True, curve=False), 'paved area')
        elif f.kind == 'point':
            if role == 'tree':
                if not in_settlement(f.xy):
                    add(Feat(S_TREE, 'point', f.xy), 'tree')
            elif role == 'tower':
                add(Feat(S_TOWER, 'point', f.xy), 'tower')
            elif role == 'small_tower':
                add(Feat(S_SMALL_TOWER, 'point', f.xy), 'tower')
        else:
            for xy in _clip_line(f.xy, grid_bounds):
                L = curves.length(xy)
                if L < p.min_line_len:
                    continue
                if role == 'stream':
                    q = curves.resample(xy, 1.0)
                    sym = S_STREAM
                    if bank_tree is not None:
                        d, _ = bank_tree.query(q)
                        if np.median(d) < 6.0:
                            sym = S_STREAM_BIG
                    # channels in a forest are dug straight: straight stretches and sharp corners
                    add(Feat(sym, 'line', curves.simplify(xy, 1.5), curve=False), 'watercourse')
                elif role == 'road':
                    sym = p.default_path
                    ins = in_settlement(xy)
                    everywhere = getattr(road_fn, 'everywhere', False)
                    learned = road_fn(xy) if (road_fn is not None and (everywhere or not ins)) else None
                    sure = road_fn.sure(xy) if (learned is not None and hasattr(road_fn, 'sure')) else None
                    if learned == 'none':
                        continue                                   # the trained model says mappers leave this one out
                    if learned in ROAD_SYMBOLS:
                        sym = ROAD_SYMBOLS[learned]
                    elif p.classify_roads and intensity is not None:
                        ok = True
                        if int_valid is not None:
                            c_, r_ = dtm_grid.cols_rows(xy[:, 0], xy[:, 1])
                            c_ = np.clip(c_, 0, dtm_grid.nx - 1); r_ = np.clip(r_, 0, dtm_grid.ny - 1)
                            ok = int_valid[r_, c_].mean() > 0.6
                        if ok:
                            w, _ = road_profile(xy, intensity, dtm_grid)
                            wb = road_bed(xy, dtm, dtm_grid) if dtm is not None else np.nan
                            a, b, c = p.road_widths
                            rank = 0                                   # 0 small path .. 3 road
                            if np.isfinite(w):
                                rank = 3 if w >= a else 2 if w >= b else 1 if w >= c else 0
                            if np.isfinite(wb):
                                rank = max(rank, 2 if wb >= b else 1)   # a road bed alone never makes a 'road'
                            sym = (S_SMALL_PATH, S_PATH, S_TRACK, S_ROAD)[rank]
                        # GeoDanmark attributes (GeoPackage input) say what the line may be
                        from .ml.roads import attr_classes
                        allowed = attr_classes(f.attrs)
                        if allowed:
                            allowed = [c for c in ROAD_SYMBOLS if c in allowed]
                            if allowed and ROAD_NAMES.get(sym) not in allowed:
                                cur = _ROAD_ORDER.index(sym) if sym in _ROAD_ORDER else 2
                                sym = min((ROAD_SYMBOLS[c] for c in allowed if ROAD_SYMBOLS[c] in _ROAD_ORDER),
                                          key=lambda v: abs(_ROAD_ORDER.index(v) - cur), default=sym)
                    if ins and not (everywhere and learned in ROAD_SYMBOLS):
                        sym = S_ROAD
                    q = curves.smooth(curves.resample(xy, 1.0), 1.0, 1.0)
                    out.append(Feat(sym, 'line', q, tol=0.3, meta=dict(road=True, urban=bool(ins))))
                    if sure is not None:
                        out[-1].meta.update(conf=sure, basis='class')
                elif role == 'railway':
                    add(Feat(S_RAILWAY, 'line', xy, tol=0.3), 'railway')
                elif role == 'powerline':
                    add(Feat(S_MAJOR_POWERLINE, 'line', xy, curve=False), 'power line')
                elif role == 'bank':
                    q = curves.resample(xy, 1.0)
                    if dtm is not None and len(q) >= 3:
                        # tags are drawn on the right-hand side: make that the downhill side
                        t = np.gradient(q, axis=0)
                        nr = np.column_stack([t[:, 1], -t[:, 0]])
                        nr /= (np.hypot(nr[:, 0], nr[:, 1])[:, None] + 1e-12)
                        zr = sample(dtm_grid, dtm, q[:, 0] + 2 * nr[:, 0], q[:, 1] + 2 * nr[:, 1])
                        zl = sample(dtm_grid, dtm, q[:, 0] - 2 * nr[:, 0], q[:, 1] - 2 * nr[:, 1])
                        if np.median(zr - zl) > 0:
                            q = q[::-1]
                    add(Feat(S_EARTH_BANK, 'line', q, tol=0.3), 'earth bank')
                elif role == 'earth_wall':
                    add(Feat(S_EARTH_WALL, 'line', xy, tol=0.3), 'earth wall')
                elif role == 'fence':
                    add(Feat(S_FENCE, 'line', xy, curve=False), 'fence')
                elif role == 'hedge':
                    if L < p.hedge_min_len or in_settlement(xy):
                        continue
                    add(Feat(S_HEDGE, 'line', xy, tol=0.3), 'hedge')
    if p.harmonise_roads:
        _harmonise_roads(out, cap_wide=not getattr(road_fn, 'everywhere', False))
    for ft in out:
        if ft.meta.get('road'):
            nm = ROAD_NAMES.get(ft.sym, 'road')
            counts[nm] = counts.get(nm, 0) + 1
    log('  FOT: ' + (', '.join(f'{v} {k}' for k, v in sorted(counts.items())) or 'nothing usable'))
    return out


# ---------------------------------------------------------------------------
# reading any vector file, and keeping FOT with a training sample
# ---------------------------------------------------------------------------
VECTOR_EXT = ('.dxf', '.gpkg', '.zip')


def read_vectors(path, log=print):
    """Features of a .dxf, a .gpkg, or a .zip holding either."""
    import tempfile
    import zipfile
    from pathlib import Path
    from . import dxf, gpkg
    path = Path(path)
    suf = path.suffix.lower()
    if suf == '.gpkg':
        return gpkg.read(path, tuple(LAYER_ROLES), log)
    if suf == '.zip':
        out = []
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if any(n.lower().endswith('.dxf') for n in names):
                out += dxf.read(path)
            for n in names:
                if n.lower().endswith('.gpkg'):
                    with tempfile.TemporaryDirectory() as td:
                        q = Path(td) / Path(n).name
                        q.write_bytes(z.read(n))
                        out += gpkg.read(q, tuple(LAYER_ROLES), log)
        return out
    return dxf.read(path)


def extent(feats):
    if not feats:
        return None
    xy = np.vstack([f.xy for f in feats])
    return (float(xy[:, 0].min()), float(xy[:, 1].min()), float(xy[:, 0].max()), float(xy[:, 1].max()))


def clip_features(feats, bounds, margin=0.0):
    """Features whose bounding box touches bounds (expanded by margin)."""
    x0, y0, x1, y1 = bounds[0] - margin, bounds[1] - margin, bounds[2] + margin, bounds[3] + margin
    out = []
    for f in feats:
        a, b = f.xy.min(axis=0), f.xy.max(axis=0)
        if a[0] <= x1 and b[0] >= x0 and a[1] <= y1 and b[1] >= y0:
            out.append(f)
    return out


def save_features(path, feats):
    """Vector features -> .npz (no pickle): one row per ring."""
    import json
    rings, owner, part = [], [], []
    for i, f in enumerate(feats):
        for k, r in enumerate([f.xy] + list(f.holes)):
            rings.append(np.asarray(r, np.float64).reshape(-1, 2)); owner.append(i); part.append(k)
    np.savez_compressed(
        path, layer=np.array([f.layer for f in feats]), kind=np.array([f.kind for f in feats]),
        z=np.array([f.z for f in feats], np.float64), closed=np.array([f.closed for f in feats], bool),
        attrs=np.array([json.dumps(f.attrs, ensure_ascii=False, default=str) for f in feats]),
        ring_owner=np.array(owner, np.int64), ring_part=np.array(part, np.int64),
        ring_len=np.array([len(r) for r in rings], np.int64),
        xy=np.vstack(rings) if rings else np.zeros((0, 2)))


def load_features(path):
    import json
    d = np.load(path, allow_pickle=False)
    n = len(d['layer'])
    outer = [None] * n
    holes = [[] for _ in range(n)]
    xy = d['xy']
    o = 0
    for i, k, ln in zip(d['ring_owner'], d['ring_part'], d['ring_len']):
        r = xy[o:o + ln].copy(); o += ln
        if k == 0:
            outer[i] = r
        else:
            holes[i].append(r)
    return [Feature(str(d['layer'][i]), str(d['kind'][i]), outer[i], float(d['z'][i]), bool(d['closed'][i]), holes[i],
                    json.loads(str(d['attrs'][i]))) for i in range(n) if outer[i] is not None]
