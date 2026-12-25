"""OpenStreetMap as a source of vector data.

OSM has most of what FOT has (roads, paths, buildings, lakes, watercourses,
railways, power lines, forest and wetland outlines) and often more paths in
forests, with tags that say what kind of way it is (highway=track +
tracktype, path / footway / bridleway, surface, trail_visibility ...).

The data is downloaded from the Overpass API for the map area and kept as a
JSON file next to the input data (`osm_<x0>_<y0>_<x1>_<y1>.json`), so a map
is made from the same data the next time.  An OSM file you saved yourself
works too: an Overpass JSON file (`out geom`) or an `.osm` XML export.

OSM data is (c) OpenStreetMap contributors, ODbL: a map that uses it must say so.

    python -m automap.osm fetch --maps ../maps --out ../data/osm        # for the training maps
    python -m automap.osm fetch --folder ../data/test_sø                # for a map input folder (bounds of the LAZ)
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from .dxf import Feature

ATTRIBUTION = 'Map data (c) OpenStreetMap contributors, ODbL'
ENDPOINTS = ('https://overpass-api.de/api/interpreter',
             'https://overpass.kumi.systems/api/interpreter',
             'https://maps.mail.ru/osm/tools/overpass/api/interpreter')

# ---------------------------------------------------------------------------
# ETRS89 / UTM <-> latitude/longitude (Krueger series; well under 1 mm in the zone)
# ---------------------------------------------------------------------------
_A, _F, _K0 = 6378137.0, 1 / 298.257222101, 0.9996          # GRS80 (ETRS89); WGS84 differs by < 0.1 mm
_N = _F / (2 - _F)
_AA = _A / (1 + _N) * (1 + _N ** 2 / 4 + _N ** 4 / 64)
_ALPHA = (_N / 2 - 2 * _N ** 2 / 3 + 5 * _N ** 3 / 16 + 41 * _N ** 4 / 180,
          13 * _N ** 2 / 48 - 3 * _N ** 3 / 5 + 557 * _N ** 4 / 1440,
          61 * _N ** 3 / 240 - 103 * _N ** 4 / 140,
          49561 * _N ** 4 / 161280)
_BETA = (_N / 2 - 2 * _N ** 2 / 3 + 37 * _N ** 3 / 96 - _N ** 4 / 360,
         _N ** 2 / 48 + _N ** 3 / 15 - 437 * _N ** 4 / 1440,
         17 * _N ** 3 / 480 - 37 * _N ** 4 / 840,
         4397 * _N ** 4 / 161280)
_DELTA = (2 * _N - 2 * _N ** 2 / 3 - 2 * _N ** 3 + 116 * _N ** 4 / 45,
          7 * _N ** 2 / 3 - 8 * _N ** 3 / 5 - 227 * _N ** 4 / 45,
          56 * _N ** 3 / 15 - 136 * _N ** 4 / 35,
          4279 * _N ** 4 / 630)


def to_utm(lat, lon, zone=32):
    lat, lon = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    dl = lon - math.radians(zone * 6 - 183)
    c = 2 * math.sqrt(_N) / (1 + _N)
    t = np.sinh(np.arctanh(np.sin(lat)) - c * np.arctanh(c * np.sin(lat)))
    xi = np.arctan2(t, np.cos(dl))
    eta = np.arctanh(np.sin(dl) / np.sqrt(1 + t * t))
    E = eta.copy(); Nn = xi.copy()
    for j, a in enumerate(_ALPHA, 1):
        E += a * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
        Nn += a * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
    return 500000.0 + _K0 * _AA * E, _K0 * _AA * Nn


def to_latlon(e, n, zone=32):
    xi = np.asarray(n, float) / (_K0 * _AA)
    eta = (np.asarray(e, float) - 500000.0) / (_K0 * _AA)
    xp, ep = xi.copy(), eta.copy()
    for j, b in enumerate(_BETA, 1):
        xp -= b * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
        ep -= b * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
    chi = np.arcsin(np.sin(xp) / np.cosh(ep))
    lat = chi.copy()
    for j, d in enumerate(_DELTA, 1):
        lat += d * np.sin(2 * j * chi)
    lon = math.radians(zone * 6 - 183) + np.arctan2(np.sinh(ep), np.cos(xp))
    return np.degrees(lat), np.degrees(lon)


# ---------------------------------------------------------------------------
# download
# ---------------------------------------------------------------------------
QUERY = """[out:json][timeout:180];
(
  way["highway"]({s},{w},{n},{e});
  way["building"]({s},{w},{n},{e});
  way["natural"]({s},{w},{n},{e});
  way["water"]({s},{w},{n},{e});
  way["waterway"]({s},{w},{n},{e});
  way["landuse"]({s},{w},{n},{e});
  way["leisure"]({s},{w},{n},{e});
  way["barrier"]({s},{w},{n},{e});
  way["railway"]({s},{w},{n},{e});
  way["power"="line"]({s},{w},{n},{e});
  way["man_made"]({s},{w},{n},{e});
  way["amenity"="parking"]({s},{w},{n},{e});
  relation["type"="multipolygon"]["natural"]({s},{w},{n},{e});
  relation["type"="multipolygon"]["landuse"]({s},{w},{n},{e});
  relation["type"="multipolygon"]["water"]({s},{w},{n},{e});
  relation["type"="multipolygon"]["building"]({s},{w},{n},{e});
  relation["type"="multipolygon"]["leisure"]({s},{w},{n},{e});
  node["natural"~"^(tree|stone|rock|spring|peak)$"]({s},{w},{n},{e});
);
out geom;"""


def cache_name(bounds):
    return 'osm_{:.0f}_{:.0f}_{:.0f}_{:.0f}.json'.format(*bounds)


def query(bounds, margin=100.0):
    """The question to the Overpass API for UTM32 bounds."""
    x0, y0, x1, y1 = bounds[0] - margin, bounds[1] - margin, bounds[2] + margin, bounds[3] + margin
    lat, lon = to_latlon(np.array([x0, x1, x0, x1]), np.array([y0, y0, y1, y1]))
    return QUERY.format(s=f'{lat.min():.6f}', w=f'{lon.min():.6f}', n=f'{lat.max():.6f}', e=f'{lon.max():.6f}')


def fetch(bounds, path, margin=100.0, log=print, timeout=240):
    """Download OSM data for UTM32 bounds (x0, y0, x1, y1) into `path` (JSON)."""
    q = query(bounds, margin)
    data = urllib.parse.urlencode({'data': q}).encode()
    last = None
    for url in ENDPOINTS:
        for attempt in range(2):
            try:
                log(f'  downloading OpenStreetMap data from {urllib.parse.urlparse(url).netloc} ...')
                req = urllib.request.Request(url, data=data, headers={'User-Agent': 'AutOmap (orienteering base maps)'})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    raw = r.read()
                d = json.loads(raw)
                if 'elements' not in d:
                    raise ValueError('no elements in the answer')
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_bytes(raw)
                log(f'  {len(d["elements"])} OSM elements saved in {path}')
                return Path(path)
            except urllib.error.HTTPError as e:      # busy server: wait and ask again
                last = e
                if e.code in (429, 502, 503, 504) and attempt == 0:
                    time.sleep(10)
                    continue
                break
            except Exception as e:                   # no network, refused ...: try the next server
                last = e
                break
    raise RuntimeError(f'OpenStreetMap download failed ({type(last).__name__}: {last})')


def find_or_fetch(folder, bounds, download=True, log=print):
    """An OSM file in `folder` that covers `bounds`, else a fresh download into it (None if neither works)."""
    folder = Path(folder)
    best = None
    for p in sorted(folder.glob('*.json')) + sorted(folder.glob('*.osm')):
        if p.suffix == '.json' and not p.name.startswith('osm_'):
            continue
        b = file_bounds(p)
        if b is not None and b[0] <= bounds[0] + 1 and b[1] <= bounds[1] + 1 and b[2] >= bounds[2] - 1 and b[3] >= bounds[3] - 1:
            best = p
            break
    if best is not None:
        return best
    if not download:
        return None
    try:
        return fetch(bounds, folder / cache_name(bounds), log=log)
    except Exception as e:
        log(f'  {e} - OpenStreetMap not used')
        return None


def file_bounds(p):
    """UTM bounds covered by an OSM file (from its name, else from its content)."""
    p = Path(p)
    parts = p.stem.split('_')
    if p.suffix == '.json' and len(parts) == 5 and parts[0] == 'osm':
        try:
            return tuple(float(v) for v in parts[1:])
        except ValueError:
            pass
    try:
        feats = read(p)
    except Exception:
        return None
    if not feats:
        return None
    xy = np.vstack([f.xy for f in feats])
    return (float(xy[:, 0].min()), float(xy[:, 1].min()), float(xy[:, 0].max()), float(xy[:, 1].max()))


# ---------------------------------------------------------------------------
# reading: OSM elements -> features with FOT layer names, tags kept as attributes
# ---------------------------------------------------------------------------
ROAD_HIGHWAYS = {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary', 'secondary_link',
                 'tertiary', 'tertiary_link', 'unclassified', 'residential', 'living_street', 'service', 'track', 'road',
                 'path', 'footway', 'bridleway', 'cycleway', 'steps', 'pedestrian'}


def layer_of(tags, closed):
    """FOT layer name for an OSM way / area, or None."""
    g = tags.get
    hw = g('highway')
    if hw:
        if hw in ROAD_HIGHWAYS and g('area') != 'yes':
            return 'vejmidte'
        return None
    if g('building') and g('building') != 'no':
        return 'bygning'
    nat, lu, ww = g('natural'), g('landuse'), g('waterway')
    if ww in ('stream', 'ditch', 'drain', 'canal', 'river'):
        return 'vandloebsmidte' if not closed or ww != 'riverbank' else 'soe'
    if ww == 'riverbank' or nat == 'water' or lu in ('reservoir', 'basin') or g('water'):
        return 'soe'
    if nat == 'coastline':
        return 'kyst'
    if nat == 'wetland':
        return 'vaadomraade'
    if nat == 'wood' or lu == 'forest':
        return 'skov'
    if lu in ('residential', 'industrial', 'commercial', 'retail', 'garages'):
        return 'lavbebyggelse'
    if lu in ('farmland',):
        return 'osm_farmland'
    if lu in ('meadow', 'grass') or nat in ('grassland', 'heath', 'scrub'):
        return 'osm_open'
    if g('barrier') == 'hedge':
        return 'hegn'
    if g('barrier') == 'fence':
        return 'trafikhegn'
    if g('railway') in ('rail', 'light_rail', 'narrow_gauge', 'preserved'):
        return 'jernbane'
    if g('power') == 'line':
        return 'hoejspaendingsledning'
    if g('amenity') == 'parking':
        return 'parkering'
    if g('man_made') == 'embankment' or g('barrier') == 'ditch':
        return None
    return None


def _ways_to_rings(ways):
    """Join way geometries (list of (n,2)) into closed rings."""
    ways = [w for w in ways if len(w) >= 2]
    rings = []
    while ways:
        cur = ways.pop(0)
        changed = True
        while not np.allclose(cur[0], cur[-1]) and changed:
            changed = False
            for i, w in enumerate(ways):
                if np.allclose(cur[-1], w[0]):
                    cur = np.vstack([cur, w[1:]])
                elif np.allclose(cur[-1], w[-1]):
                    cur = np.vstack([cur, w[::-1][1:]])
                elif np.allclose(cur[0], w[-1]):
                    cur = np.vstack([w, cur[1:]])
                elif np.allclose(cur[0], w[0]):
                    cur = np.vstack([w[::-1], cur[1:]])
                else:
                    continue
                ways.pop(i)
                changed = True
                break
        if len(cur) >= 4:
            if not np.allclose(cur[0], cur[-1]):
                cur = np.vstack([cur, cur[:1]])          # cut at the edge of the download: close it
            rings.append(cur)
    return rings


def _xy(geom):
    lat = np.array([p['lat'] for p in geom]); lon = np.array([p['lon'] for p in geom])
    e, n = to_utm(lat, lon)
    return np.column_stack([e, n])


def _from_elements(elements):
    feats = []
    for el in elements:
        tags = el.get('tags') or {}
        t = el.get('type')
        if t == 'node':
            if tags.get('natural') == 'tree':
                e, n = to_utm(el['lat'], el['lon'])
                feats.append(Feature('trae', 'point', np.array([[float(e), float(n)]]), attrs=dict(tags, source='osm')))
            continue
        if t == 'way':
            if not el.get('geometry'):
                continue
            xy = _xy(el['geometry'])
            closed = len(xy) >= 4 and el['nodes'][0] == el['nodes'][-1] if el.get('nodes') else np.allclose(xy[0], xy[-1])
            layer = layer_of(tags, closed)
            if layer is None:
                continue
            area_layer = layer in ('bygning', 'soe', 'vaadomraade', 'skov', 'lavbebyggelse', 'osm_farmland', 'osm_open', 'parkering')
            if area_layer and closed:
                feats.append(Feature(layer, 'polygon', xy, closed=True, attrs=dict(tags, source='osm')))
            elif not area_layer:
                feats.append(Feature(layer, 'line', xy, closed=closed, attrs=dict(tags, source='osm')))
            continue
        if t == 'relation':
            layer = layer_of(tags, True)
            if layer is None:
                continue
            outer = [_xy(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role', 'outer') in ('outer', '') and m.get('geometry')]
            inner = [_xy(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'inner' and m.get('geometry')]
            outs, ins = _ways_to_rings(outer), _ways_to_rings(inner)
            import cv2
            for o in outs:
                cnt = o.astype(np.float32).reshape(-1, 1, 2)
                holes = [h for h in ins if cv2.pointPolygonTest(cnt, (float(h[0, 0]), float(h[0, 1])), False) >= 0]
                feats.append(Feature(layer, 'polygon', o, closed=True, holes=holes, attrs=dict(tags, source='osm')))
    return feats


def _from_xml(path):
    """.osm XML (export from openstreetmap.org, JOSM ...) -> the same element dicts as Overpass 'out geom'."""
    root = ET.parse(path).getroot()
    nodes = {}
    els = []
    for nd in root.iter('node'):
        lat, lon = float(nd.get('lat')), float(nd.get('lon'))
        nodes[nd.get('id')] = (lat, lon)
        tags = {t.get('k'): t.get('v') for t in nd.findall('tag')}
        if tags:
            els.append(dict(type='node', lat=lat, lon=lon, tags=tags))
    ways = {}
    for w in root.iter('way'):
        refs = [r.get('ref') for r in w.findall('nd')]
        geom = [dict(lat=nodes[r][0], lon=nodes[r][1]) for r in refs if r in nodes]
        ways[w.get('id')] = geom
        els.append(dict(type='way', nodes=refs, geometry=geom, tags={t.get('k'): t.get('v') for t in w.findall('tag')}))
    for r in root.iter('relation'):
        tags = {t.get('k'): t.get('v') for t in r.findall('tag')}
        if tags.get('type') != 'multipolygon':
            continue
        mem = [dict(type='way', role=m.get('role'), geometry=ways.get(m.get('ref'), [])) for m in r.findall('member') if m.get('type') == 'way']
        els.append(dict(type='relation', members=mem, tags=tags))
    return els


def read(path):
    path = Path(path)
    if path.suffix.lower() == '.osm':
        return _from_elements(_from_xml(path))
    d = json.loads(path.read_text(encoding='utf-8'))
    return _from_elements(d.get('elements', []))


# ---------------------------------------------------------------------------
# road / path classes the tags allow
# ---------------------------------------------------------------------------
PAVED = ('asphalt', 'paved', 'concrete', 'paving_stones', 'sett', 'cobblestone', 'concrete:plates', 'concrete:lanes', 'chipseal')
UNPAVED = ('unpaved', 'gravel', 'fine_gravel', 'compacted', 'dirt', 'earth', 'ground', 'grass', 'sand', 'mud', 'woodchips', 'pebblestone')
HW_RANK = {'motorway': 0, 'motorway_link': 0, 'trunk': 0, 'trunk_link': 0, 'primary': 1, 'primary_link': 1, 'secondary': 1, 'secondary_link': 1,
           'tertiary': 2, 'tertiary_link': 2, 'unclassified': 2, 'residential': 2, 'living_street': 2, 'road': 2, 'service': 3,
           'track': 4, 'cycleway': 5, 'pedestrian': 5, 'bridleway': 6, 'footway': 6, 'steps': 6, 'path': 7}
VISIBILITY = {'excellent': 0, 'good': 1, 'intermediate': 2, 'bad': 3, 'horrible': 4, 'no': 5}


def tag_features(tags):
    """Numbers the road model learns from (NaN = not known): highway kind,
    tracktype grade, paved, trail visibility."""
    tags = tags or {}
    hw = tags.get('highway')
    if hw is None:
        return [np.nan] * 4
    tt = (tags.get('tracktype') or '').lower()
    surf = (tags.get('surface') or '').lower()
    return [float(HW_RANK.get(hw, np.nan)), float(tt[5:]) if tt.startswith('grade') and tt[5:].isdigit() else np.nan,
            1.0 if surf in PAVED else 0.0 if surf in UNPAVED else np.nan,
            float(VISIBILITY.get((tags.get('trail_visibility') or '').lower(), np.nan))]


def classes_from_tags(tags):
    """Classes an OSM way can certainly not have are left out; the rest is
    left to the road model (which also sees the tags).  None: no limit."""
    hw = (tags or {}).get('highway')
    if hw is None:
        return None
    paths = {'track', 'footpath', 'small path', 'indistinct path', 'ride', 'none'}
    if hw in ('motorway', 'motorway_link', 'trunk', 'trunk_link'):
        return {'wide road'}
    if hw in ('path', 'footway', 'bridleway', 'steps'):
        return paths
    if hw == 'track' and (tags.get('tracktype') or '').lower() in ('grade4', 'grade5'):
        return paths
    return None


# ---------------------------------------------------------------------------
# combining FOT and OSM
# ---------------------------------------------------------------------------
def merge(fot_feats, osm_feats, road_dist=8.0, cover=0.7, cover_gap=12.0, log=print):
    """FOT first; OSM adds what FOT does not have.
    - roads and paths: only the parts of an OSM way that do not run along a FOT
      centre line (within road_dist) are added, the rest is already there; a FOT centre line that runs along an OSM way gets its tags (so
      that the road model and the tag rules can use them);
    - other layers (buildings, lakes, settlement ...): OSM only where FOT has
      none of that kind of feature at all;
    - wetland, forest, watercourses: both are kept (they are only clues)."""
    from scipy.spatial import cKDTree
    from . import curves, fot
    role = lambda f: fot.LAYER_ROLES.get(f.layer.lower())
    have = {role(f) for f in fot_feats}
    out = list(fot_feats)
    froads = [f for f in fot_feats if role(f) == 'road' and f.kind == 'line']
    oroads = [f for f in osm_feats if role(f) == 'road' and f.kind == 'line']
    n_add = n_tag = 0
    if froads and oroads:
        fp, fi = [], []
        for i, f in enumerate(froads):
            q = curves.resample(f.xy, 2.0) if curves.length(f.xy) > 2 else f.xy
            fp.append(q); fi.append(np.full(len(q), i))
        ftree = cKDTree(np.vstack(fp)); fi = np.concatenate(fi)
        op, oi = [], []
        for i, f in enumerate(oroads):
            q = curves.resample(f.xy, 2.0) if curves.length(f.xy) > 2 else f.xy
            op.append(q); oi.append(np.full(len(q), i))
        otree = cKDTree(np.vstack(op)); oi = np.concatenate(oi)
        # An OSM way is only drawn where FOT has no road/path within road_dist:
        # a way that is only partly covered (FOT cuts the road at every junction,
        # OSM does not; FOT may cover just part of the area) is cut, so nothing
        # is drawn twice.
        covered = lambda pts: np.isfinite(ftree.query(pts, distance_upper_bound=road_dist)[0])
        for f in oroads:
            for q in fot.uncovered_pieces(f.xy, covered, min_covered=cover_gap):
                # a piece that was cut off at a FOT road is joined to it (no gap at the junction)
                dd, jj = ftree.query(q[[0, -1]], distance_upper_bound=road_dist)
                q = q.copy()
                if np.isfinite(dd[0]) and dd[0] > 0.5:
                    q = np.vstack([ftree.data[jj[0]], q])
                if np.isfinite(dd[1]) and dd[1] > 0.5:
                    q = np.vstack([q, ftree.data[jj[1]]])
                out.append(dataclasses.replace(f, xy=q, attrs=dict(f.attrs)))
                n_add += 1
        for f, q in zip(froads, fp):
            d, j = otree.query(q, distance_upper_bound=road_dist)
            ok = np.isfinite(d)
            if ok.mean() >= cover and not f.attrs.get('highway'):
                k = np.bincount(oi[j[ok]]).argmax()
                f.attrs = dict(f.attrs, **{kk: vv for kk, vv in oroads[k].attrs.items() if kk in ('highway', 'tracktype', 'surface', 'trail_visibility', 'width', 'smoothness')})
                f.attrs['source'] = 'fot+osm'
                n_tag += 1
    elif oroads:
        out += oroads; n_add = len(oroads)
    n_other = 0
    for f in osm_feats:
        r = role(f)
        if r == 'road':
            continue
        if r in ('marsh', 'forest', 'stream', 'farmland', 'openland') or r not in have:
            out.append(f); n_other += 1
    out = fot.dedupe_roads(out, 3.0, log)         # OSM ways that lie on top of each other
    log(f'  OpenStreetMap: {n_add} road/path pieces added' + (f', {n_tag} FOT centre lines got OSM tags' if n_tag else '')
        + f', {n_other} other features where FOT has none of their kind (or as clues)')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='automap.osm', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('fetch', help='download OSM data')
    f.add_argument('--maps', help='folder with .ocd training maps: one file per map (bounds of the 1.203 cut area)')
    f.add_argument('--folder', help='map input folder: one file for the area of its LAZ tiles, saved in that folder')
    f.add_argument('--bounds', help='x0,y0,x1,y1 in UTM32 (with --out)')
    f.add_argument('--out', help='where to save (default: the input folder; for --maps: ../data/osm)')
    a = ap.parse_args(argv)
    jobs = []
    if a.maps:
        from .ml import mapdata
        out = Path(a.out or Path(a.maps).parent / 'data' / 'osm')
        for mp in sorted(Path(a.maps).glob('*.ocd')):
            try:
                b = mapdata.read_map(mp).bounds
            except ValueError as e:
                print(e); continue
            jobs.append((mp.stem, b, out))
    if a.folder:
        from . import lidar
        from .pipeline import discover
        inp = discover(a.folder)
        if not inp.point_clouds:
            raise SystemExit(f'no LAZ/LAS in {a.folder}')
        jobs.append((inp.name, lidar.las_bounds(inp.point_clouds), Path(a.out or a.folder)))
    if a.bounds:
        jobs.append(('area', tuple(float(v) for v in a.bounds.split(',')), Path(a.out or '.')))
    if not jobs:
        raise SystemExit('give --maps, --folder or --bounds')
    for name, b, out in jobs:
        print(f'{name}: E {b[0]:.0f}-{b[2]:.0f}, N {b[1]:.0f}-{b[3]:.0f}')
        p = out / cache_name(b)
        if p.exists():
            print(f'  already there: {p}'); continue
        try:
            fetch(b, p)
        except RuntimeError as e:
            print(f'  {e}')
        time.sleep(2)


if __name__ == '__main__':
    main()
