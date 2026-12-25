"""Polyline utilities: resampling, smoothing, simplification and Bezier fitting."""
from __future__ import annotations
import numpy as np
from scipy import ndimage as ndi


def length(p):
    d = np.diff(p, axis=0)
    return float(np.hypot(d[:, 0], d[:, 1]).sum())


def ring_area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def is_closed(p, tol=1e-6):
    return len(p) > 3 and abs(p[0, 0] - p[-1, 0]) <= tol and abs(p[0, 1] - p[-1, 1]) <= tol


def resample(p, step, closed=False):
    """Resample to (approximately) constant spacing. Closed input must repeat
    the first point at the end; the output does too."""
    d = np.diff(p, axis=0)
    sl = np.hypot(d[:, 0], d[:, 1])
    keep = np.concatenate([[True], sl > 1e-9])
    p = p[keep]
    d = np.diff(p, axis=0)
    sl = np.hypot(d[:, 0], d[:, 1])
    cum = np.concatenate([[0.0], np.cumsum(sl)])
    L = cum[-1]
    if L <= 0:
        return p
    n = max(int(round(L / step)), 4 if closed else 1)
    t = np.linspace(0.0, L, n + 1)
    return np.column_stack([np.interp(t, cum, p[:, 0]), np.interp(t, cum, p[:, 1])])


def smooth(p, sigma, step, closed=False):
    """Gaussian smoothing along the line; p must be evenly sampled with `step`.
    Open lines keep their end points."""
    s = sigma / step
    if s <= 0.05 or len(p) < 5:
        return p
    if closed:
        q = p[:-1]
        if len(q) < 4:
            return p
        out = np.column_stack([ndi.gaussian_filter1d(q[:, 0], s, mode='wrap'),
                               ndi.gaussian_filter1d(q[:, 1], s, mode='wrap')])
        return np.vstack([out, out[:1]])
    # point-reflect about the end points so they stay fixed
    k = min(len(p) - 1, int(np.ceil(4 * s)))
    head = 2 * p[0] - p[k:0:-1]
    tail = 2 * p[-1] - p[-2:-k - 2:-1]
    q = np.vstack([head, p, tail])
    out = np.column_stack([ndi.gaussian_filter1d(q[:, 0], s, mode='nearest'),
                           ndi.gaussian_filter1d(q[:, 1], s, mode='nearest')])[k:k + len(p)]
    out[0], out[-1] = p[0], p[-1]
    return out


def simplify_idx(p, tol):
    """Douglas-Peucker; returns indices of kept vertices."""
    n = len(p)
    if n <= 2:
        return np.arange(n)
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        seg = p[b] - p[a]
        q = p[a + 1:b] - p[a]
        L = np.hypot(seg[0], seg[1])
        if L < 1e-12:
            d = np.hypot(q[:, 0], q[:, 1])
        else:
            d = np.abs(seg[0] * q[:, 1] - seg[1] * q[:, 0]) / L
        i = int(np.argmax(d))
        if d[i] > tol:
            m = a + 1 + i
            keep[m] = True
            stack.append((a, m)); stack.append((m, b))
    return np.nonzero(keep)[0]


def simplify(p, tol):
    return p[simplify_idx(p, tol)]


def curvature(p):
    """Signed curvature of an evenly sampled line (1/units)."""
    d1 = np.gradient(p, axis=0)
    d2 = np.gradient(d1, axis=0)
    return (d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / (np.hypot(d1[:, 0], d1[:, 1]) ** 3 + 1e-12)


# ----------------------------------------------------------------------
# Bezier fitting (Schneider-style with tangents taken from the dense curve)
# ----------------------------------------------------------------------
def _bez(P0, P1, P2, P3, t):
    t = t[:, None]
    return ((1 - t) ** 3) * P0 + 3 * ((1 - t) ** 2) * t * P1 + 3 * (1 - t) * t * t * P2 + (t ** 3) * P3


def _fit_segment(pts, t0, t1):
    """Least-squares handle lengths for fixed end tangents. Returns (P1, P2, max_err, argmax)."""
    P0, P3 = pts[0], pts[-1]
    chord = np.hypot(*(P3 - P0))
    d = np.hypot(*np.diff(pts, axis=0).T)
    u = np.concatenate([[0.0], np.cumsum(d)])
    if u[-1] <= 0:
        return P0.copy(), P3.copy(), 0.0, 0
    u /= u[-1]
    b0 = (1 - u) ** 3; b1 = 3 * (1 - u) ** 2 * u; b2 = 3 * (1 - u) * u * u; b3 = u ** 3
    A1 = b1[:, None] * t0
    A2 = b2[:, None] * t1
    C00 = (A1 * A1).sum(); C01 = (A1 * A2).sum(); C11 = (A2 * A2).sum()
    R = pts - (b0 + b1)[:, None] * P0 - (b2 + b3)[:, None] * P3
    X0 = (A1 * R).sum(); X1 = (A2 * R).sum()
    det = C00 * C11 - C01 * C01
    if abs(det) > 1e-12:
        a1 = (X0 * C11 - X1 * C01) / det
        a2 = (C00 * X1 - C01 * X0) / det
    else:
        a1 = a2 = -1
    # t1 points "forward" at the end point, so the 2nd handle is P3 - a*t1 => a2 from LSQ is negative
    a2 = -a2
    lo, hi = 0.05 * chord, 1.5 * chord
    if not (lo < a1 < hi) or not (lo < a2 < hi):
        a1 = a2 = chord / 3.0
    P1 = P0 + t0 * a1
    P2 = P3 - t1 * a2
    err = np.hypot(*(_bez(P0, P1, P2, P3, u) - pts).T)
    i = int(np.argmax(err))
    return P1, P2, float(err[i]), i


def fit_bezier(p, closed=False, tol=0.5, corner_tol=1.0, max_seg=80.0):
    """Fit a cubic Bezier spline to a dense, smooth polyline.

    Returns (coords, kinds) where kinds is 0 = anchor, 1 = first control
    point, 2 = second control point (OCD convention).  For closed curves the
    first anchor is repeated at the end."""
    n = len(p)
    if n < 3:
        return p.copy(), np.zeros(n, np.uint8)
    if closed and n < 6:
        return p.copy(), np.zeros(n, np.uint8)
    # tangents of the dense curve
    if closed:
        q = p[:-1]
        tang = np.roll(q, -1, axis=0) - np.roll(q, 1, axis=0)
        tang = np.vstack([tang, tang[:1]])
    else:
        tang = np.gradient(p, axis=0)
    nrm = np.hypot(tang[:, 0], tang[:, 1])
    nrm[nrm == 0] = 1
    tang = tang / nrm[:, None]

    idx = list(simplify_idx(p, corner_tol))
    if closed and len(idx) < 4:
        idx = sorted(set(idx) | {n // 3, (2 * n) // 3})
    segs = [(idx[i], idx[i + 1]) for i in range(len(idx) - 1)]
    out_c, out_k = [p[0]], [0]
    stack = segs[::-1]
    guard = 0
    while stack:
        a, b = stack.pop()
        guard += 1
        pts = p[a:b + 1]
        if b - a < 2:
            if b - a == 1:
                out_c.append(p[b]); out_k.append(0)   # straight piece
            continue
        P1, P2, err, i = _fit_segment(pts, tang[a], tang[b])
        too_long = np.hypot(*(p[b] - p[a])) > max_seg
        if (err > tol or too_long) and b - a >= 4 and guard < 100000:
            m = a + (i if 1 <= i < b - a else (b - a) // 2)
            if too_long and err <= tol:
                m = (a + b) // 2
            stack.append((m, b)); stack.append((a, m))
            continue
        out_c += [P1, P2, p[b]]
        out_k += [1, 2, 0]
    return np.array(out_c), np.array(out_k, np.uint8)


def flatten_bezier(c, k, steps=8):
    out = [c[0]]
    i = 1
    while i < len(c):
        if k[i] == 1 and i + 2 < len(c) + 0:
            t = np.linspace(0, 1, steps + 1)[1:]
            out.extend(_bez(np.asarray(out[-1]), c[i], c[i + 1], c[i + 2], t))
            i += 3
        else:
            out.append(c[i]); i += 1
    return np.array(out)
