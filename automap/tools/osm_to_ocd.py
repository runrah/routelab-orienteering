"""OpenStreetMap -> .ocd for a square around two coordinates (no LiDAR needed).

    python tools/osm_to_ocd.py --coords <lat>,<lon> <lat>,<lon> -o MyMap_OSM

* The square is worked out in ETRS89 / UTM zone 32 (OCAD grid 2032, the grid
  your maps use, also for areas far east of the zone: Bornholm, Sweden).
  Origin on a whole 100 m, scale 1:10000, magnetic north up, like the AutOmap output.
* OSM is downloaded from Overpass (needs internet) and saved next to the .ocd
  as osm_<x0>_<y0>_<x1>_<y1>.json; an existing file is used again.  Use
  `--osm file.json|file.osm` for a file you downloaded yourself.
* The result has OSM features only: roads and paths, buildings, water and sea,
  marsh, open land, cultivated land, built-up areas, railway, power lines,
  fences/hedges, trees.  No contours or vegetation (that needs LiDAR).
* Map data (c) OpenStreetMap contributors, ODbL.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automap import curves, export, fot, north, osm          # noqa: E402
from automap.terrain import Feat                      # noqa: E402

ZONE = 32
S_OPEN, S_CULTIVATED = 401000, 412000


# ---------------------------------------------------------------------------
# the square
# ---------------------------------------------------------------------------
def square(coords, margin=100.0, snap=100.0):
    """Smallest square with sides on whole `snap` metres that holds all points with `margin` m to spare."""
    ll = np.array(coords, float)
    e, n = osm.to_utm(ll[:, 0], ll[:, 1], ZONE)
    e, n = np.atleast_1d(e), np.atleast_1d(n)
    side = max(e.max() - e.min(), n.max() - n.min()) + 2 * margin
    side = math.ceil(side / snap) * snap
    cx, cy = (e.min() + e.max()) / 2, (n.min() + n.max()) / 2
    x0 = round((cx - side / 2) / snap) * snap
    y0 = round((cy - side / 2) / snap) * snap
    return (x0, y0, x0 + side, y0 + side), (e, n)


# ---------------------------------------------------------------------------
# clipping to the square
# ---------------------------------------------------------------------------
def _clip_seg(p, q, box):
    x0, y0, x1, y1 = box
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if pp == 0:
            if qq < 0:
                return None
        else:
            t = qq / pp
            if pp < 0:
                if t > t1:
                    return None
                t0 = max(t0, t)
            else:
                if t < t0:
                    return None
                t1 = min(t1, t)
    return t0, t1


def clip_line(xy, box):
    """Polyline -> pieces inside the box (cut exactly on the edge)."""
    pieces, cur = [], []
    for i in range(len(xy) - 1):
        p, q = xy[i], xy[i + 1]
        r = _clip_seg(p, q, box)
        if r is None:
            if len(cur) >= 2:
                pieces.append(np.array(cur))
            cur = []
            continue
        t0, t1 = r
        a = p + (q - p) * t0
        b = p + (q - p) * t1
        if cur and t0 == 0.0:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(np.array(cur))
            cur = [a, b]
        if t1 < 1.0:
            pieces.append(np.array(cur))
            cur = []
    if len(cur) >= 2:
        pieces.append(np.array(cur))
    return pieces


def clip_poly(xy, box):
    """Sutherland-Hodgman against the box; ring in, ring (repeating its first point) or None out."""
    x0, y0, x1, y1 = box
    pts = [tuple(p) for p in (xy[:-1] if np.allclose(xy[0], xy[-1]) else xy)]
    edges = [(lambda p: p[0] >= x0, lambda p, q: (x0, p[1] + (q[1] - p[1]) * (x0 - p[0]) / (q[0] - p[0]))),
             (lambda p: p[0] <= x1, lambda p, q: (x1, p[1] + (q[1] - p[1]) * (x1 - p[0]) / (q[0] - p[0]))),
             (lambda p: p[1] >= y0, lambda p, q: (p[0] + (q[0] - p[0]) * (y0 - p[1]) / (q[1] - p[1]), y0)),
             (lambda p: p[1] <= y1, lambda p, q: (p[0] + (q[0] - p[0]) * (y1 - p[1]) / (q[1] - p[1]), y1))]
    for inside, cut in edges:
        if not pts:
            return None
        out = []
        prev = pts[-1]
        for cur in pts:
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
            prev = cur
        pts = out
    if len(pts) < 3:
        return None
    a = np.array(pts, float)
    return np.vstack([a, a[:1]])


# ---------------------------------------------------------------------------
# roads and paths from the tags
# ---------------------------------------------------------------------------
def road_symbol(tags):
    """ISOM symbol (OCD number) for an OSM highway, or None if it is not drawn."""
    hw = tags.get('highway')
    if tags.get('tunnel') in ('yes', 'building_passage', 'culvert') or hw is None:
        return None
    vis = (tags.get('trail_visibility') or '').lower()
    surf = (tags.get('surface') or '').lower()
    unpaved = surf in osm.UNPAVED
    if hw in ('motorway', 'motorway_link', 'trunk', 'trunk_link'):
        return 502002
    if hw in ('primary', 'primary_link'):
        return 502002
    if hw in ('secondary', 'secondary_link', 'tertiary', 'tertiary_link', 'unclassified', 'residential', 'living_street', 'road'):
        return 504000 if unpaved and hw in ('unclassified', 'road') else 503000
    if hw == 'service':
        return 504000 if unpaved else 503000
    if hw == 'track':
        tt = (tags.get('tracktype') or '').lower()
        return 505000 if tt in ('grade4', 'grade5') else 504000
    if hw in ('cycleway', 'pedestrian', 'steps'):
        return 505000
    if hw in ('footway', 'bridleway', 'path'):
        if vis in ('no',):
            return None
        if vis in ('bad', 'horrible'):
            return 507000
        if vis == 'intermediate' or (hw == 'path' and vis == ''):
            return 506000 if hw == 'path' else 505000
        return 505000
    return None


# ---------------------------------------------------------------------------
# sea from OSM coastlines (land on the left of the way, sea on the right)
# ---------------------------------------------------------------------------
def _chain(ways):
    """Join coastline ways end to start (direction kept) into long lines."""
    key = lambda p: (round(float(p[0]), 3), round(float(p[1]), 3))
    ways = [w for w in ways if len(w) >= 2]
    starts = {}
    for i, w in enumerate(ways):
        starts.setdefault(key(w[0]), []).append(i)
    used = set()
    chains = []
    for i in range(len(ways)):
        if i in used:
            continue
        # walk back to the start of the chain
        first = i
        seen = {i}
        ends = {key(w[-1]): j for j, w in enumerate(ways)}
        while key(ways[first][0]) in ends and ends[key(ways[first][0])] not in seen:
            first = ends[key(ways[first][0])]
            seen.add(first)
        cur = ways[first]
        used.add(first)
        k = first
        while True:
            nxt = [j for j in starts.get(key(cur[-1]), []) if j not in used]
            if not nxt or key(cur[-1]) == key(cur[0]) and len(cur) > 3:
                break
            k = nxt[0]
            used.add(k)
            cur = np.vstack([cur, ways[k][1:]])
        chains.append(cur)
    return chains


def _perim_t(p, box, eps=1e-6):
    x0, y0, x1, y1 = box
    W, H = x1 - x0, y1 - y0
    if abs(p[0] - x0) < eps:
        return p[1] - y0
    if abs(p[1] - y1) < eps:
        return H + (p[0] - x0)
    if abs(p[0] - x1) < eps:
        return H + W + (y1 - p[1])
    return 2 * H + W + (x1 - p[0])


def sea_features(coast_lines, box, log=print):
    """Coastlines -> [Feat]: sea (301.001) plus coast border (301.002), clipped to the box."""
    x0, y0, x1, y1 = box
    W, H = x1 - x0, y1 - y0
    P = 2 * (W + H)
    corners = [(0.0, (x0, y0)), (H, (x0, y1)), (H + W, (x1, y1)), (2 * H + W, (x1, y0))]
    inside = lambda p: x0 + 1e-6 < p[0] < x1 - 1e-6 and y0 + 1e-6 < p[1] < y1 - 1e-6
    crossing, islands, lakes = [], [], []
    for ch in _chain(coast_lines):
        closed = np.allclose(ch[0], ch[-1]) and len(ch) > 3
        ins = np.array([x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in ch])
        if closed and ins.all():
            (islands if curves.ring_area(ch) > 0 else lakes).append(ch)         # CCW ring = land inside
            continue
        if closed:
            out_i = int(np.argmin(ins))                                           # start the line outside the box
            ch = np.vstack([ch[out_i:-1], ch[:out_i + 1]])
        for piece in clip_line(ch, box):
            if curves.length(piece) < 0.5:
                continue
            crossing.append(piece)
    crossing = [c for c in crossing if not inside(c[0]) and not inside(c[-1])]      # both ends on the edge
    out, borders = [], []
    polys = []
    if crossing:
        ent = [(_perim_t(c[0], box), i) for i, c in enumerate(crossing)]
        used = set()
        for i0 in range(len(crossing)):
            if i0 in used:
                continue
            ring = []
            i = i0
            ok = True
            while True:
                used.add(i)
                ring.append(crossing[i])
                t_exit = _perim_t(crossing[i][-1], box)
                # next entry clockwise (increasing t) from the exit point
                cand = sorted(((t - t_exit) % P, j) for t, j in ent)
                dt, j = cand[0][0], cand[0][1]
                # corners between the exit and the next entry
                for _, pc in sorted(((tc - t_exit) % P, pc) for tc, pc in corners if 0 < (tc - t_exit) % P < dt):
                    ring.append(np.array([pc], float))
                if j == i0:
                    break
                if j in used:
                    ok = False
                    break
                i = j
            if ok:
                polys.append(np.vstack(ring + [ring[0][:1]]))
            else:
                log('  WARNING: the coastline does not close at the edge of the square - part of the sea skipped')
        borders += crossing
    elif islands:                       # islands, nothing else: the square is sea
        polys.append(np.array([(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)], float))
    for lk in lakes:
        polys.append(lk)
    islands = [i for i in islands if abs(curves.ring_area(i)) > 8]
    for poly in polys:
        holes = []
        cnt = poly.astype(np.float32).reshape(-1, 1, 2)
        for isl in islands:
            if cv2.pointPolygonTest(cnt, (float(isl[0, 0]), float(isl[0, 1])), False) > 0:
                holes.append(isl)
        out.append(Feat(fot.S_LAKE, 'area', poly, holes=holes, closed=True, curve=False))
    for isl in islands:
        borders.append(isl)
    for b in borders:
        out.append(Feat(fot.S_LAKE_BORDER, 'line', b, closed=bool(np.allclose(b[0], b[-1]) and len(b) > 3), curve=False))
    return out


# ---------------------------------------------------------------------------
def convert(feats, box, scale, log=print):
    """OSM features (fot.Feature layers) -> map features clipped to `box`."""
    clipped, coast, extra, roads = [], [], [], []
    for f in feats:
        layer = f.layer.lower()
        if layer == 'kyst':
            coast.append(f.xy)
            continue
        if f.kind == 'point':
            x, y = f.xy[0]
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                clipped.append(f)
        elif f.kind == 'polygon':
            r = clip_poly(f.xy, box)
            if r is None:
                continue
            holes = [h2 for h in f.holes for h2 in [clip_poly(h, box)] if h2 is not None]
            g = type(f)(f.layer, 'polygon', r, closed=True, holes=holes, attrs=f.attrs)
            if layer in ('osm_open', 'osm_farmland'):
                extra.append(Feat(S_OPEN if layer == 'osm_open' else S_CULTIVATED, 'area', r, holes=holes, closed=True, curve=False))
            else:
                clipped.append(g)
        else:
            for piece in clip_line(f.xy, box):
                g = type(f)(f.layer, 'line', piece, closed=False, attrs=f.attrs)
                (roads if layer == 'vejmidte' else clipped).append(g)
    p = fot.FotParams(scale=scale, harmonise_roads=False, classify_roads=False)
    pad = (box[0] - 1, box[1] - 1, box[2] + 1, box[3] + 1)
    out = fot.build(clipped, pad, p=p, log=log, skip_roles=('road',))
    out += extra
    n = {}
    for f in roads:
        sym = road_symbol(f.attrs)
        if sym is None or curves.length(f.xy) < 8:
            continue
        q = curves.smooth(curves.resample(f.xy, 1.0), 1.0, 1.0) if len(f.xy) > 2 else f.xy
        q[0], q[-1] = f.xy[0], f.xy[-1]                     # keep the cut exactly on the frame
        out.append(Feat(sym, 'line', q, tol=0.3, meta=dict(road=True)))
        n[sym] = n.get(sym, 0) + 1
    if coast:
        out += sea_features(coast, box, log)
    log('  roads/paths: ' + (', '.join(f'{v} x {k // 1000}.{k % 1000:03d}' for k, v in sorted(n.items())) or 'none'))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--coords', nargs='+', required=True, help='lat,lon lat,lon ...: the square must contain all of them')
    ap.add_argument('-o', '--out', default='osm_map', help='output folder (name of the .ocd = folder name)')
    ap.add_argument('--name', help='file name without .ocd')
    ap.add_argument('--osm', help='use this OSM file (.json from Overpass "out geom", or .osm) instead of downloading')
    ap.add_argument('--scale', type=float, default=10000.0)
    ap.add_argument('--margin', type=float, default=100.0, help='metres between the coordinates and the edge (default 100)')
    ap.add_argument('--bounds', help='x0,y0,x1,y1 (UTM32): use this square instead of working one out')
    ap.add_argument('--symbols', help='symbol set (.ocd 11/12); default the AutOmap ISOM 2017-2 set')
    ap.add_argument('--north', default='magnetic', help="what is up on the map: magnetic (default), grid or a number of degrees from grid north")
    a = ap.parse_args(argv)

    pts = [tuple(float(v) for v in c.split(',')) for c in a.coords]
    box, (e, n) = square(pts, a.margin)
    if a.bounds:
        box = tuple(float(v) for v in a.bounds.split(','))
    for (la, lo), ee, nn in zip(pts, e, n):
        print(f'  {la:.6f}, {lo:.6f}  ->  E {ee:.1f}  N {nn:.1f}   (ETRS89 / UTM 32N)')
    print(f'square: E {box[0]:.0f} - {box[2]:.0f}, N {box[1]:.0f} - {box[3]:.0f}  ({box[2] - box[0]:.0f} m x {box[3] - box[1]:.0f} m)')
    sw = osm.to_latlon(box[0], box[1], ZONE); ne = osm.to_latlon(box[2], box[3], ZONE)
    print(f'        lat/lon: SW {float(sw[0]):.5f}, {float(sw[1]):.5f}   NE {float(ne[0]):.5f}, {float(ne[1]):.5f}')

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.osm:
        src = Path(a.osm)
    else:
        src = osm.find_or_fetch(out, box)
        if src is None:
            raise SystemExit('No OpenStreetMap data: the download failed. Save an export yourself (openstreetmap.org > Export, or '
                             'overpass-turbo.eu) and run again with --osm <file>.')
    feats = osm.read(src)
    print(f'{len(feats)} OSM features read from {src}')
    mf = convert(feats, box, a.scale)
    geo = export.Georef(a.scale, box, 2032, north.map_angle(a.north, box, 2032))
    name = a.name or out.resolve().name
    path = out / f'{name}.ocd'
    export.write_map(path, mf, geo, symbol_file=a.symbols)
    print(f'wrote {path}   (grid origin E {geo.e0:.0f} N {geo.n0:.0f}, 1:{a.scale:g}, grid id 2032)')
    print(osm.ATTRIBUTION)


if __name__ == '__main__':
    main()
