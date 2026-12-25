"""Road and path classes for centre lines (FOT vejmidte), learned from maps.

Version 2 (AutOmap 0.8) learns on the FOT centre lines themselves - the lines
the program has to classify when it makes a map - labelled with the class the
mapper used for the same road on the training map.  Besides the LiDAR profile
across the line (features.road_features) it looks at the surroundings:
houses nearby, open land, how the line is connected (a through road or a
dead end), how long it is, and how wide a band it leaves in the intensity
image and in the terrain model.  A FOT line the mapper did not draw at all is
labelled 'none'.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from .. import curves
from ..geo import sample
from . import features as F

CONTEXT = ['houses_25', 'houses_75', 'open_40', 'deg_min', 'deg_max', 'line_len', 'net_len', 'int_width', 'bed_width', 'bends']
OSM = ['osm_kind', 'osm_tracktype', 'osm_paved', 'osm_visibility', 'osm_only']     # NaN where there are no OSM tags
CONTEXT = CONTEXT + OSM
FEATURES = list(F.ROAD_FEATURES) + CONTEXT
CLASSES = list(F.ROAD_CLASSES) + ['none']
ORDER = {c: i for i, c in enumerate(F.ROAD_CLASSES)}


# ---------------------------------------------------------------------------
def network(lines, tol=3.0):
    """For every line: (number of other lines at its start, ... at its end,
    total length of the connected network, capped at 5 km)."""
    n = len(lines)
    if n == 0:
        return np.zeros((0, 3))
    pts, own = [], []
    for i, xy in enumerate(lines):
        q = curves.resample(xy, 2.0) if curves.length(xy) > 2.0 else np.asarray(xy, float)
        pts.append(q); own.append(np.full(len(q), i))
    pts, own = np.vstack(pts), np.concatenate(own)
    tree = cKDTree(pts)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    deg = np.zeros((n, 2))
    for i, xy in enumerate(lines):
        for k, e in enumerate((xy[0], xy[-1])):
            other = {int(own[j]) for j in tree.query_ball_point(e, tol)} - {i}
            deg[i, k] = len(other)
            for j in other:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b
    lens = np.array([curves.length(xy) for xy in lines])
    roots = np.array([find(i) for i in range(n)])
    tot = np.bincount(roots, weights=lens, minlength=n)
    return np.column_stack([deg, np.minimum(tot[roots], 5000.0)])


def context_rasters(L):
    """Houses (building-class returns) and open land around every 1 m cell."""
    vg = L.vgrid
    b = (L.building > 0).astype(np.float32)
    k25, k75, k40 = (max(3, int(round(2 * r / vg.res)) | 1) for r in (25.0, 75.0, 40.0))
    open_ = (L.chm < 2.0).astype(np.float32)
    return dict(houses_25=ndi.uniform_filter(b, k25) * (k25 * vg.res) ** 2 / 100.0,      # building area in 100 m2
                houses_75=ndi.uniform_filter(b, k75) * (k75 * vg.res) ** 2 / 100.0,
                open_40=ndi.uniform_filter(open_, k40))


def piece_features(q, L, vb, ctx, net_row, line_len, tags=None):
    from .. import fot
    base = F.road_features(q, L, vb)
    vals = [float(np.mean(sample(L.vgrid, ctx[k], q[:, 0], q[:, 1], 0))) for k in ('houses_25', 'houses_75', 'open_40')]
    w, _ = fot.road_profile(q, L.intensity, L.grid)
    bed = fot.road_bed(q, L.dtm, L.grid)
    k = np.abs(curves.curvature(curves.smooth(q, 4.0, 3.0))) if len(q) >= 5 else np.zeros(1)
    from .. import osm
    t = tags or {}
    ext = vals + [min(net_row[0], net_row[1]), max(net_row[0], net_row[1]), line_len, net_row[2], w, bed, float(np.mean(k) * 100.0)]
    ext += osm.tag_features(t) + [1.0 if t.get('source') == 'osm' else 0.0 if t.get('highway') else np.nan]
    return np.concatenate([base, np.array(ext, np.float32)]).astype(np.float32)


def line_table(lines, L, vb=None, ctx=None, tags=None):
    """Features of every piece of every line -> (X, line index of each piece, piece list).
    tags: attributes / OSM tags of every line (optional)."""
    vb = F.veg_block_raster(L) if vb is None else vb
    ctx = context_rasters(L) if ctx is None else ctx
    net = network(lines)
    X, owner, pieces = [], [], []
    for i, xy in enumerate(lines):
        ln = curves.length(xy)
        for q in F.line_pieces(xy):
            X.append(piece_features(q, L, vb, ctx, net[i], ln, tags[i] if tags is not None else None)); owner.append(i); pieces.append(q)
    X = np.array(X, np.float32).reshape(-1, len(FEATURES))
    return X, np.array(owner, np.int64), pieces


# ---------------------------------------------------------------------------
def label_pieces(pieces, map_lines, radius=7.0, on=0.6, off=0.2):
    """Class the mapper used along each piece: the nearest mapped road or path
    within `radius` m.  'none' where (almost) nothing is mapped along it,
    None (not used) in between."""
    rl = [(lab, xy) for lab, xy in map_lines if lab in ORDER]
    if not rl:
        return [None] * len(pieces)
    pts, lab = [], []
    for c, xy in rl:
        q = curves.resample(xy, 1.5)
        pts.append(q); lab += [ORDER[c]] * len(q)
    tree = cKDTree(np.vstack(pts))
    lab = np.array(lab)
    out = []
    for q in pieces:
        d, j = tree.query(q, distance_upper_bound=radius)
        hit = np.isfinite(d)
        f = hit.mean()
        if f >= on:
            out.append(F.ROAD_CLASSES[int(np.bincount(lab[j[hit]], minlength=len(F.ROAD_CLASSES)).argmax())])
        elif f <= off:
            out.append('none')
        else:
            out.append(None)
    return out


# ---------------------------------------------------------------------------
# what GeoDanmark attributes allow (GeoPackage input only)
# ---------------------------------------------------------------------------
def attr_classes(attrs):
    """Classes a FOT road may have, from its GeoDanmark attributes; None when
    the attributes say nothing (DXF input has none)."""
    if not attrs:
        return None
    if 'vejmidtetype' not in attrs and 'vejkategori' not in attrs and attrs.get('highway'):
        from .. import osm
        return osm.classes_from_tags(attrs)
    a = {k.lower(): str(v).strip().lower() for k, v in attrs.items() if v is not None}
    typ, kat, art, ovf = a.get('vejmidtetype', ''), a.get('vejkategori', ''), a.get('trafikart', ''), a.get('overflade', '')
    if not (typ or kat or art or ovf):
        return None
    if art in ('motorvej', 'motortrafikvej') or kat in ('hovedrute', 'gennemfartsrute', 'fordelingsrute', 'stor vej'):
        return {'wide road'}
    paved = ovf.startswith('befæst') or ovf.startswith('befaest')
    unpaved = ovf.startswith('ubefæst') or ovf.startswith('ubefaest')
    if typ == 'vej' or kat in ('mellem vej', 'lille vej', 'adgangsvej', 'anden vej'):
        if kat == 'mellem vej':
            return {'wide road', 'road'}
        if unpaved:
            return {'road', 'track', 'none'}
        if paved:
            return {'wide road', 'road', 'track'}
        return {'wide road', 'road', 'track', 'none'}
    if typ == 'sti' or kat in ('hovedsti', 'mindre sti', 'cykelsti langs vej', 'cykelbane langs vej') or art in ('sti', 'gangsti', 'cykelsti'):
        if kat in ('cykelsti langs vej', 'cykelbane langs vej'):
            return {'none', 'footpath', 'track'}          # drawn as part of the road, or as a path beside it
        if paved:
            return {'track', 'footpath', 'none'}
        return {'track', 'footpath', 'small path', 'indistinct path', 'ride', 'none'}
    return None


# ---------------------------------------------------------------------------
def predict(lines, L, m, attrs=None, allowed=None, log=None, with_conf=False):
    """Class name per line (or 'none').  m: the dict in roads.joblib (v2).
    with_conf: also a list with how certain the class is, 0..1 (None where there is no class)."""
    if not lines:
        return ([], []) if with_conf else []
    X, owner, _ = line_table(lines, L, tags=attrs)
    for j in m.get('zero_columns', ()):
        X[:, j] = 0.0
    names = list(m.get('features', FEATURES))
    if names != FEATURES:                                  # a model from an older version: its own columns
        X = X[:, [FEATURES.index(n) for n in names]]
    model = m['model']
    P = model.predict_proba(X) if len(X) else np.zeros((0, len(model.classes_)))
    cls = list(model.classes_)
    out, conf = [], []
    for i, xy in enumerate(lines):
        rows = owner == i
        if not rows.any():
            out.append(None)
            conf.append(None)
            continue
        w = np.array([1.0] * rows.sum())
        lp = (np.log(P[rows] + 1e-4) * w[:, None]).sum(axis=0)
        ok = set(cls)
        if allowed:
            ok &= set(allowed) | {'none'}
        a = attr_classes(attrs[i]) if attrs is not None else None
        if a:
            ok &= a
        if not m.get('drop_unmapped', False):
            ok.discard('none')
        if not ok:
            ok = set(cls) - {'none'}
        for j, c in enumerate(cls):
            if c not in ok:
                lp[j] = -np.inf
        j = int(np.argmax(lp))
        out.append(cls[j])
        q = np.exp((lp - lp[j]) / rows.sum())                  # per piece, so that long lines are not certain just because they are long
        conf.append(float(1.0 / q.sum()))
    return (out, conf) if with_conf else out
