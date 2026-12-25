"""GeoPackage reader (SQLite + WKB), with no GDAL needed.

GeoDanmark downloaded as GeoPackage keeps the attributes that a DXF export
drops - for road centre lines: vejmidtetype (Vej / Sti), vejkategori,
trafikart and overflade (Befæstet / Ubefæstet).  Every feature table of the
file is read; the layer name is the table name (a prefix such as
"geodanmark_" is ignored when the rest is a known GeoDanmark layer).
"""
from __future__ import annotations

import re
import sqlite3
import struct
from pathlib import Path

import numpy as np

from .dxf import Feature


class GpkgError(ValueError):
    pass


def _layer_name(table, known=()):
    t = table.lower()
    if t in known:
        return t
    for tok in reversed([x for x in re.split(r'[^a-z0-9æøå]+', t) if x]):
        if tok in known:
            return tok
    return t


class _Wkb:
    def __init__(self, b, o=0):
        self.b, self.o = b, o

    def geom(self):
        """-> list of (kind, [rings]) ; kind 'point' | 'line' | 'polygon'."""
        b = self.b
        le = b[self.o] == 1
        e = '<' if le else '>'
        t = struct.unpack_from(e + 'I', b, self.o + 1)[0]
        self.o += 5
        has_z = has_m = False
        if t & 0x80000000:
            has_z = True
        if t & 0x40000000:
            has_m = True
        t &= 0x0FFFFFFF
        if t >= 1000:
            k = t // 1000
            has_z |= k in (1, 3)
            has_m |= k in (2, 3)
            t %= 1000
        dim = 2 + has_z + has_m

        def pts(n):
            a = np.frombuffer(b, e + 'f8', n * dim, self.o).reshape(n, dim)[:, :2].astype(np.float64)
            self.o += n * dim * 8
            return a

        def u32():
            v = struct.unpack_from(e + 'I', b, self.o)[0]
            self.o += 4
            return v
        if t == 1:                                   # Point
            return [('point', [pts(1)])]
        if t in (2, 8):                              # LineString, CircularString (vertices kept as a line)
            return [('line', [pts(u32())])]
        if t == 3:                                   # Polygon
            return [('polygon', [pts(u32()) for _ in range(u32())])]
        if t in (4, 5, 6, 7, 9, 11, 12, 15, 16):    # Multi*, collection, compound / multi curves and surfaces
            out = []
            for _ in range(u32()):
                out += self.geom()
            if t == 9:                               # compound curve: one line
                parts = [r[0] for k, r in out if k == 'line']
                if parts:
                    line = parts[0]
                    for p in parts[1:]:
                        line = np.vstack([line, p[1:] if np.allclose(p[0], line[-1]) else p])
                    return [('line', [line])]
            return out
        if t == 10:                                  # CurvePolygon: rings are curves
            rings = []
            for _ in range(u32()):
                g = self.geom()
                rings += [r[0] for k, r in g if k == 'line']
            return [('polygon', rings)] if rings else []
        raise GpkgError(f'geometry type {t} not supported')


def _blob_geom(blob):
    b = bytes(blob)
    if len(b) < 8 or b[:2] != b'GP':
        return _Wkb(b).geom()                        # plain WKB
    flags = b[3]
    if flags & 0x10:                                 # empty geometry
        return []
    env = (flags >> 1) & 0x07
    n_env = {0: 0, 1: 4, 2: 6, 3: 6, 4: 8}.get(env, 0)
    return _Wkb(b, 8 + 8 * n_env).geom()


def read(path, known_layers=(), log=print, want_epsg=25832) -> list:
    """All features of all feature tables of a GeoPackage, as dxf.Feature with
    .attrs filled in."""
    path = Path(path)
    con = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    try:
        cur = con.cursor()
        tabs = cur.execute("SELECT c.table_name, g.column_name, g.srs_id FROM gpkg_contents c "
                           "JOIN gpkg_geometry_columns g ON g.table_name = c.table_name "
                           "WHERE c.data_type = 'features'").fetchall()
        srs = {}
        try:
            for sid, org, code in cur.execute('SELECT srs_id, organization, organization_coordsys_id FROM gpkg_spatial_ref_sys'):
                srs[sid] = (str(org).upper(), code)
        except sqlite3.Error:
            pass
        feats, skipped = [], []
        for table, gcol, sid in tabs:
            org, code = srs.get(sid, ('', None))
            if want_epsg and code not in (None, want_epsg) and org in ('EPSG', ''):
                skipped.append(f'{table} (EPSG:{code})')
                continue
            layer = _layer_name(table, known_layers)
            cols = [r[1] for r in cur.execute(f'PRAGMA table_info("{table}")')]
            acols = [c for c in cols if c != gcol]
            q = 'SELECT "{}"{} FROM "{}"'.format(gcol, ''.join(f', "{c}"' for c in acols), table)
            for row in cur.execute(q):
                if row[0] is None:
                    continue
                try:
                    geoms = _blob_geom(row[0])
                except (GpkgError, struct.error, ValueError):
                    continue
                attrs = {c.lower(): v for c, v in zip(acols, row[1:]) if v is not None and not isinstance(v, (bytes, memoryview))}
                for kind, rings in geoms:
                    if not rings or len(rings[0]) == 0:
                        continue
                    if kind == 'polygon':
                        rr = [r if np.allclose(r[0], r[-1]) else np.vstack([r, r[:1]]) for r in rings if len(r) >= 3]
                        if rr:
                            feats.append(Feature(layer, 'polygon', rr[0], closed=True, holes=rr[1:], attrs=attrs))
                    elif kind == 'line':
                        if len(rings[0]) >= 2:
                            feats.append(Feature(layer, 'line', rings[0], closed=bool(np.allclose(rings[0][0], rings[0][-1])), attrs=attrs))
                    else:
                        feats.append(Feature(layer, 'point', rings[0][:1], attrs=attrs))
        if skipped:
            log(f'  {path.name}: layers in another coordinate system left out: ' + ', '.join(skipped[:6]))
        return feats
    finally:
        con.close()


# ---------------------------------------------------------------------------
# writing (only used by the self test)
# ---------------------------------------------------------------------------
def _wkb(kind, rings):
    if kind == 'point':
        return struct.pack('<BIdd', 1, 1, *rings[0][0])
    if kind == 'line':
        r = np.asarray(rings[0], '<f8')
        return struct.pack('<BII', 1, 1002, len(r)) + np.column_stack([r, np.zeros(len(r))]).astype('<f8').tobytes()
    out = struct.pack('<BII', 1, 3, len(rings))
    for r in rings:
        out += struct.pack('<I', len(r)) + np.asarray(r, '<f8').tobytes()
    return out


def write_test_file(path, layers):
    """layers: {table: [(kind, rings, attrs), ...]} -> minimal GeoPackage."""
    path = Path(path)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    c = con.cursor()
    c.execute('CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT, srs_id INTEGER PRIMARY KEY, organization TEXT, organization_coordsys_id INTEGER, definition TEXT)')
    c.execute("INSERT INTO gpkg_spatial_ref_sys VALUES ('ETRS89 / UTM 32N', 25832, 'EPSG', 25832, '')")
    c.execute('CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT, identifier TEXT)')
    c.execute('CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, geometry_type_name TEXT, srs_id INTEGER, z INTEGER, m INTEGER)')
    for table, rows in layers.items():
        keys = sorted({k for _, _, a in rows for k in a})
        c.execute(f'CREATE TABLE "{table}" (fid INTEGER PRIMARY KEY, geom BLOB' + ''.join(f', "{k}" TEXT' for k in keys) + ')')
        c.execute('INSERT INTO gpkg_contents VALUES (?, ?, ?)', (table, 'features', table))
        c.execute('INSERT INTO gpkg_geometry_columns VALUES (?, ?, ?, ?, 0, 0)', (table, 'geom', 'GEOMETRY', 25832))
        for kind, rings, a in rows:
            blob = b'GP' + bytes([0, 0b00000011]) + struct.pack('<i', 25832) + struct.pack('<4d', 0, 0, 0, 0) + _wkb(kind, rings)
            c.execute(f'INSERT INTO "{table}" (geom' + ''.join(f', "{k}"' for k in keys) + ') VALUES (?' + ', ?' * len(keys) + ')',
                      [blob] + [a.get(k) for k in keys])
    con.commit()
    con.close()
