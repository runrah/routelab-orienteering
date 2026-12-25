"""Simple raster preview renderer for OCD maps (not print quality).

Draws areas (fill, hatch, dot structures), lines (solid, dashed, double,
point symbols along the line) and point symbols in the colour order of the
file.  Good enough to judge a generated map without opening OCAD/Mapper.
"""
from __future__ import annotations
import math

import cv2
import numpy as np

from . import ocd

SHIFT = 4          # sub-pixel bits for cv2 drawing
SC = 1 << SHIFT


def cmyk_to_bgr(c, m, y, k):
    c, m, y, k = [v / 100.0 for v in (c, m, y, k)]
    r = 255 * (1 - c) * (1 - k)
    g = 255 * (1 - m) * (1 - k)
    b = 255 * (1 - y) * (1 - k)
    return (b, g, r)


def flatten(coords, xf, yf, steps=8):
    """Resolve bezier control points. Returns list of parts (float arrays);
    a new part starts at every hole flag."""
    parts, cur = [], []
    n = len(coords)
    i = 0
    P = coords.astype(np.float64)
    while i < n:
        if yf[i] & ocd.Y_HOLE and cur:
            parts.append(np.array(cur))
            cur = []
        if xf[i] & ocd.X_CTL1 and i + 2 < n and cur:
            p0 = np.array(cur[-1]); p1 = P[i]; p2 = P[i + 1]; p3 = P[i + 2]
            t = np.linspace(0, 1, steps + 1)[1:, None]
            pts = ((1 - t) ** 3) * p0 + 3 * ((1 - t) ** 2) * t * p1 + 3 * (1 - t) * t * t * p2 + (t ** 3) * p3
            cur.extend(pts.tolist())
            i += 3
            continue
        cur.append(P[i].tolist())
        i += 1
    if cur:
        parts.append(np.array(cur))
    return parts


def _dash(pts, on, off, phase_center=True):
    """Split polyline (float px) into dashes of length `on` separated by `off`."""
    seg = np.diff(pts, axis=0)
    sl = np.hypot(seg[:, 0], seg[:, 1])
    L = sl.sum()
    if L <= 0 or on <= 0:
        return [pts]
    n = max(1, int(round((L + off) / (on + off))))
    on2 = (L - (n - 1) * off) / n
    if on2 <= 0:
        return [pts]
    cum = np.concatenate([[0], np.cumsum(sl)])
    out = []
    for k in range(n):
        a = k * (on2 + off); b = a + on2
        ia = np.searchsorted(cum, a, 'right') - 1
        ib = np.searchsorted(cum, b, 'left')
        ia = min(max(ia, 0), len(sl) - 1); ib = min(max(ib, 1), len(sl))
        pa = pts[ia] + seg[ia] * ((a - cum[ia]) / max(sl[ia], 1e-9))
        pb = pts[ib - 1] + seg[ib - 1] * ((b - cum[ib - 1]) / max(sl[ib - 1], 1e-9))
        mid = pts[ia + 1:ib]
        out.append(np.vstack([pa, mid, pb]))
    return out


def _along(pts, dist, start=None):
    """Points + tangent angles every `dist` px along a polyline."""
    seg = np.diff(pts, axis=0)
    sl = np.hypot(seg[:, 0], seg[:, 1])
    L = sl.sum()
    if L <= 0 or dist <= 0:
        return []
    n = max(1, int(round(L / dist)))
    d = L / n
    cum = np.concatenate([[0], np.cumsum(sl)])
    out = []
    for k in range(n):
        a = (k + 0.5) * d
        i = min(np.searchsorted(cum, a, 'right') - 1, len(sl) - 1)
        p = pts[i] + seg[i] * ((a - cum[i]) / max(sl[i], 1e-9))
        out.append((p, math.atan2(seg[i, 1], seg[i, 0])))
    return out


class Renderer:
    def __init__(self, f: ocd.OcdFile, bbox, px_per_mm=12.0, supersample=2, background=(255, 255, 255)):
        """bbox = (xmin, ymin, xmax, ymax) in paper mm."""
        self.f = f
        self.ppm = px_per_mm * supersample
        self.ss = supersample
        self.x0, self.y0, self.x1, self.y1 = bbox
        self.w = int(math.ceil((self.x1 - self.x0) * self.ppm))
        self.h = int(math.ceil((self.y1 - self.y0) * self.ppm))
        self.img = np.full((self.h, self.w, 3), background, np.uint8)
        cols = f.colors()
        self.rank = {c['number']: i for i, c in enumerate(cols)}      # 0 = top
        self.bgr = {c['number']: cmyk_to_bgr(c['c'], c['m'], c['y'], c['k']) for c in cols}
        self.sym = f.symbol_by_number()
        self.layers = {}   # color -> list of draw closures

    # coordinate transform: 0.01 mm paper -> px
    def tp(self, pts):
        p = np.asarray(pts, np.float64)
        out = np.empty_like(p)
        out[:, 0] = (p[:, 0] / 100.0 - self.x0) * self.ppm
        out[:, 1] = (self.y1 - p[:, 1] / 100.0) * self.ppm
        return out

    def u(self, v):  # 0.01 mm -> px
        return v / 100.0 * self.ppm

    def add(self, color, fn):
        if color in self.bgr:
            self.layers.setdefault(color, []).append(fn)

    # primitives ---------------------------------------------------------
    def _poly(self, parts_px, color):
        arr = [np.round(p * SC).astype(np.int32) for p in parts_px if len(p) >= 3]
        if arr:
            self.add(color, lambda img, a=arr, c=self.bgr[color]: cv2.fillPoly(img, a, c, cv2.LINE_AA, SHIFT))

    def _line(self, pts_px, color, width_px, closed=False):
        if len(pts_px) < 2:
            return
        t = max(1, int(round(width_px)))
        a = [np.round(pts_px * SC).astype(np.int32)]
        self.add(color, lambda img, a=a, c=self.bgr[color], t=t, cl=closed: cv2.polylines(img, a, cl, c, t, cv2.LINE_AA, SHIFT))

    def _dot(self, p_px, color, diam_px):
        r = max(diam_px / 2.0, 0.6)
        c = (int(round(p_px[0] * SC)), int(round(p_px[1] * SC)))
        self.add(color, lambda img, c=c, r=int(round(r * SC)), col=self.bgr[color]: cv2.circle(img, c, r, col, -1, cv2.LINE_AA, SHIFT))

    def _circle(self, p_px, color, diam_px, lw_px):
        c = (int(round(p_px[0] * SC)), int(round(p_px[1] * SC)))
        r = int(round(max((diam_px - lw_px) / 2.0, 0.5) * SC))
        t = max(1, int(round(lw_px)))
        self.add(color, lambda img, c=c, r=r, col=self.bgr[color], t=t: cv2.circle(img, c, r, col, t, cv2.LINE_AA, SHIFT))

    def _elements(self, els, origin_px, angle_rad):
        """Draw point-symbol elements at origin (px) rotated by angle (ccw, paper)."""
        ca, sa = math.cos(angle_rad), math.sin(angle_rad)
        for e in els:
            p = e['pts'].astype(np.float64)
            if len(p) == 0:
                continue
            parts = flatten(p, e['xf'], e['yf']) if len(p) > 1 else [p]
            tr = []
            for q in parts:
                x = (q[:, 0] * ca - q[:, 1] * sa) / 100.0 * self.ppm + origin_px[0]
                y = -(q[:, 0] * sa + q[:, 1] * ca) / 100.0 * self.ppm + origin_px[1]
                tr.append(np.column_stack([x, y]))
            col = e['color']
            if e['type'] == 4:
                self._dot(tr[0][0], col, self.u(e['diameter']))
            elif e['type'] == 3:
                self._circle(tr[0][0], col, self.u(e['diameter']), self.u(e['line_width']))
            elif e['type'] == 2:
                self._poly(tr, col)
            elif e['type'] == 1:
                for q in tr:
                    self._line(q, col, self.u(e['line_width']))

    # objects ------------------------------------------------------------
    def draw_object(self, o: ocd.Obj):
        s = self.sym.get(o.symbol)
        if s is None or s.status == 2 or len(o.coords) == 0:
            return
        if o.type == ocd.T_POINT and s.type == ocd.T_POINT:
            self._elements(s.info.get('elements', []), self.tp(o.coords[:1])[0], math.radians(o.angle / 10.0))
            return
        parts = [self.tp(p) for p in flatten(o.coords, o.xflags, o.yflags)]
        if s.type == ocd.T_AREA:
            self._area(s, parts, o)
        elif s.type == ocd.T_LINE:
            for p in parts:
                self._linesym(s, p)

    def _area(self, s, parts, o):
        i = s.info
        if not i:
            return
        if i.get('fill_on') and i.get('fill_color') in self.bgr:
            self._poly(parts, i['fill_color'])
        need_mask = i.get('hatch_mode') or i.get('structure_mode')
        if not need_mask:
            return
        allp = np.vstack(parts)
        x0, y0 = np.floor(allp.min(0)).astype(int) - 2
        x1, y1 = np.ceil(allp.max(0)).astype(int) + 2
        x0c, y0c, x1c, y1c = max(x0, 0), max(y0, 0), min(x1, self.w), min(y1, self.h)
        if x1c <= x0c or y1c <= y0c:
            return
        mask = np.zeros((y1c - y0c, x1c - x0c), np.uint8)
        cv2.fillPoly(mask, [np.round((p - (x0c, y0c)) * SC).astype(np.int32) for p in parts if len(p) >= 3], 255, cv2.LINE_8, SHIFT)
        if i.get('hatch_mode') and i.get('hatch_color') in self.bgr:
            pat = np.zeros_like(mask)
            for ang in ([i['hatch_angle1']] + ([i['hatch_angle2']] if i['hatch_mode'] == 2 else [])):
                a = math.radians(ang / 10.0)
                d = self.u(i['hatch_dist']); lw = max(1, int(round(self.u(i['hatch_width']))))
                # lines in direction (cos a, -sin a) in px space, spaced by d along the normal
                nx, ny = math.sin(a), math.cos(a)
                H, W = mask.shape
                cs = [(x0c + cx) * nx + (y0c + cy) * ny for cx, cy in ((0, 0), (W, 0), (0, H), (W, H))]
                k0, k1 = int(math.floor(min(cs) / d)), int(math.ceil(max(cs) / d))
                dx, dy = math.cos(a), -math.sin(a)
                R = W + H
                for k in range(k0, k1 + 1):
                    px = k * d * nx - x0c; py = k * d * ny - y0c
                    # move to the mask centre along the line direction
                    t = (W / 2 - px) * dx + (H / 2 - py) * dy
                    cx, cy = px + t * dx, py + t * dy
                    cv2.line(pat, (int((cx - R * dx) * SC), int((cy - R * dy) * SC)), (int((cx + R * dx) * SC), int((cy + R * dy) * SC)), 255, lw, cv2.LINE_AA, SHIFT)
            m = cv2.bitwise_and(pat, mask)
            col = i['hatch_color']
            self.add(col, lambda img, m=m, c=np.array(self.bgr[col]), r=(y0c, y1c, x0c, x1c): _blend(img, m, c, r))
        if i.get('structure_mode') and i.get('elements'):
            sw, sh = self.u(i['structure_width']), self.u(i['structure_height'])
            if sw < 1 or sh < 1:
                return
            a = math.radians(i.get('structure_angle', 0) / 10.0)
            ca, sa = math.cos(a), math.sin(a)
            H, W = mask.shape
            R = int((W + H) / min(sw, sh)) + 2
            # grid anchored at paper origin
            cxp, cyp = x0c + W / 2, y0c + H / 2
            for r in range(-R, R + 1):
                off = (sw / 2 if (i['structure_mode'] == 2 and r % 2) else 0)
                for c in range(-R, R + 1):
                    gx, gy = c * sw + off, r * sh
                    px = round(cxp / sw) * sw + gx * ca + gy * sa
                    py = round(cyp / sh) * sh - gx * sa + gy * ca
                    ix, iy = int(px - x0c), int(py - y0c)
                    if 0 <= ix < W and 0 <= iy < H and mask[iy, ix]:
                        self._elements(i['elements'], (px, py), a)

    def _linesym(self, s, p):
        i = s.info
        if not i or len(p) < 2:
            return
        dm = i.get('double_mode', 0)
        if dm:
            wfill = self.u(i['double_width'])
            wl, wr = self.u(i['double_left_width']), self.u(i['double_right_width'])
            if i.get('double_left_color') in self.bgr and wl > 0:
                self._line(p, i['double_left_color'], wfill + wl + wr)
            if (i.get('double_flags', 0) & 1) and i.get('double_color') in self.bgr:
                self._line(p, i['double_color'], wfill)
            elif wl > 0:
                # no fill: draw white-ish centre in the same layer as the border (approximation)
                pass
        w = self.u(i.get('width', 0))
        col = i.get('color')
        if w > 0 and col in self.bgr and not dm:
            ml, mg = i.get('main_length', 0), i.get('main_gap', 0)
            if ml > 0 and mg > 0:
                for d in _dash(p, self.u(ml), self.u(mg)):
                    self._line(d, col, w)
            else:
                self._line(p, col, w)
        prim = i.get('primary')
        if prim and i.get('main_length', 0) > 0:
            for (q, ang) in _along(p, self.u(i['main_length'])):
                self._elements(prim, q, -ang)

    def render(self, objects=None):
        for o in (objects if objects is not None else self.f.objects):
            self.draw_object(o)
        for col in sorted(self.layers, key=lambda c: -self.rank[c]):
            for fn in self.layers[col]:
                fn(self.img)
        img = self.img
        if self.ss > 1:
            img = cv2.resize(img, (self.w // self.ss, self.h // self.ss), interpolation=cv2.INTER_AREA)
        return img


def _blend(img, m, c, r):
    y0, y1, x0, x1 = r
    roi = img[y0:y1, x0:x1].astype(np.float32)
    a = (m.astype(np.float32) / 255.0)[..., None]
    img[y0:y1, x0:x1] = (roi * (1 - a) + c * a).astype(np.uint8)


def render_file(f: ocd.OcdFile, bbox=None, px_per_mm=12.0, supersample=2, skip_symbols=()):
    objs = [o for o in f.objects if o.symbol not in skip_symbols]
    if bbox is None:
        allc = np.vstack([o.coords for o in objs if len(o.coords)])
        mn, mx = allc.min(0) / 100.0, allc.max(0) / 100.0
        bbox = (mn[0], mn[1], mx[0], mx[1])
    r = Renderer(f, bbox, px_per_mm, supersample)
    return r.render(objs)
