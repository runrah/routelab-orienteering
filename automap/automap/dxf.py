"""Tiny tolerant DXF reader: just enough for GeoDanmark/FOT and contour
exports (POINT, LINE, POLYLINE, LWPOLYLINE, HATCH, INSERT)."""
from __future__ import annotations
import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Feature:
    layer: str
    kind: str                 # 'point' | 'line' | 'polygon'
    xy: np.ndarray            # (n,2) float64; for polygons the outer ring
    z: float = float('nan')   # elevation if constant / available
    closed: bool = False
    holes: list = field(default_factory=list)
    attrs: dict = field(default_factory=dict)   # attributes (GeoPackage input only)


def _pairs(text):
    lines = text.splitlines()
    out = []
    for i in range(0, len(lines) - 1, 2):
        try:
            out.append((int(lines[i].strip()), lines[i + 1].strip()))
        except ValueError:
            continue
    return out


def _decode(raw: bytes) -> str:
    for enc in ('utf-8', 'cp1252'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode('latin-1', 'replace')


def read_dxf_text(text) -> list:
    p = _pairs(text)
    n = len(p)
    # jump to ENTITIES section
    i = 0
    while i < n - 1 and not (p[i] == (0, 'SECTION') and p[i + 1] == (2, 'ENTITIES')):
        i += 1
    i += 2
    feats = []

    def entity_end(j):
        j += 1
        while j < n and p[j][0] != 0:
            j += 1
        return j

    while i < n:
        code, val = p[i]
        if code != 0:
            i += 1
            continue
        if val in ('ENDSEC', 'EOF'):
            break
        j = entity_end(i)
        body = p[i + 1:j]
        layer = next((v for c, v in body if c == 8), '')
        if val == 'POINT' or val == 'INSERT':
            x = next((float(v) for c, v in body if c == 10), None)
            y = next((float(v) for c, v in body if c == 20), None)
            z = next((float(v) for c, v in body if c == 30), float('nan'))
            if x is not None and y is not None:
                feats.append(Feature(layer, 'point', np.array([[x, y]]), z))
        elif val == 'LINE':
            d = {c: float(v) for c, v in body if c in (10, 20, 11, 21, 30)}
            if all(k in d for k in (10, 20, 11, 21)):
                feats.append(Feature(layer, 'line', np.array([[d[10], d[20]], [d[11], d[21]]]), d.get(30, float('nan'))))
        elif val == 'LWPOLYLINE':
            xs = [float(v) for c, v in body if c == 10]
            ys = [float(v) for c, v in body if c == 20]
            flag = next((int(v) for c, v in body if c == 70), 0)
            z = next((float(v) for c, v in body if c == 38), float('nan'))
            if len(xs) >= 2 and len(xs) == len(ys):
                feats.append(Feature(layer, 'line', np.column_stack([xs, ys]), z, bool(flag & 1)))
        elif val == 'POLYLINE':
            flag = next((int(v) for c, v in body if c == 70), 0)
            pts, zs = [], []
            k = j
            while k < n and p[k] == (0, 'VERTEX'):
                e = entity_end(k)
                vb = p[k + 1:e]
                x = next((float(v) for c, v in vb if c == 10), None)
                y = next((float(v) for c, v in vb if c == 20), None)
                zz = next((float(v) for c, v in vb if c == 30), float('nan'))
                if x is not None and y is not None:
                    pts.append((x, y)); zs.append(zz)
                k = e
            if k < n and p[k] == (0, 'SEQEND'):
                k = entity_end(k)
            j = k
            if len(pts) >= 2:
                zs = np.array(zs)
                z = float(zs[0]) if np.all(zs == zs[0]) else float(np.nanmean(zs)) if np.isfinite(zs).any() else float('nan')
                feats.append(Feature(layer, 'line', np.array(pts), z, bool(flag & 1)))
        elif val == 'HATCH':
            # boundary loops start at code 91 (number of loops)
            k = next((idx for idx, (c, v) in enumerate(body) if c == 91), None)
            rings = []
            if k is not None:
                nloops = int(body[k][1])
                k += 1
                for _ in range(nloops):
                    while k < len(body) and body[k][0] != 92:
                        k += 1
                    if k >= len(body):
                        break
                    btype = int(body[k][1]); k += 1
                    xs, ys = [], []
                    if btype & 2:      # polyline boundary
                        while k < len(body) and body[k][0] != 93:
                            k += 1
                        nv = int(body[k][1]); k += 1
                        while k < len(body) and len(ys) < nv:
                            c, v = body[k]
                            if c == 10:
                                xs.append(float(v))
                            elif c == 20:
                                ys.append(float(v))
                            elif c in (92, 97):
                                break
                            k += 1
                    else:              # edge boundary: use line edges / end points
                        while k < len(body) and body[k][0] != 93:
                            k += 1
                        ne = int(body[k][1]); k += 1
                        got = 0
                        while k < len(body) and got < ne and body[k][0] not in (97, 92):
                            c, v = body[k]
                            if c == 72:
                                got += 1
                            elif c == 10:
                                xs.append(float(v))
                            elif c == 20:
                                ys.append(float(v))
                            k += 1
                    if len(xs) >= 3 and len(xs) == len(ys):
                        rings.append(np.column_stack([xs, ys]))
            if rings:
                areas = [abs(ring_area(r)) for r in rings]
                o = int(np.argmax(areas))
                feats.append(Feature(layer, 'polygon', rings[o], closed=True,
                                     holes=[r for idx, r in enumerate(rings) if idx != o]))
        i = j
    return feats


def ring_area(r):
    x, y = r[:, 0], r[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def read(path) -> list:
    """Read a .dxf file or every .dxf inside a .zip."""
    path = Path(path)
    feats = []
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.lower().endswith('.dxf'):
                    feats += read_dxf_text(_decode(z.read(name)))
    else:
        feats += read_dxf_text(_decode(path.read_bytes()))
    return feats
