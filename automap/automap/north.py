"""Magnetic north: how far the map has to be turned so that it points straight up.

An orienteering map has magnetic north up, the data has the north of the UTM grid up.  The angle between them is

    declination (magnetic north seen from true north)  -  convergence (grid north seen from true north)

Both depend on the place, and the declination also on the date (about +0.2 degrees a year in Denmark).
The declination comes from the World Magnetic Model 2025 (NOAA / BGS, public domain), valid 2025-2030.
No internet and no extra package is needed.
"""
from __future__ import annotations
import datetime
import math

from . import osm

WMM_EPOCH, WMM_END = 2025.0, 2030.0
# n m g h dg dh (nT, nT per year)
_WMM = """
    1 0 -29351.8 0.0 12.0 0.0;  1 1 -1410.8 4545.4 9.7 -21.5;  2 0 -2556.6 0.0 -11.6 0.0;
    2 1 2951.1 -3133.6 -5.2 -27.7;  2 2 1649.3 -815.1 -8.0 -12.1;  3 0 1361.0 0.0 -1.3 0.0;
    3 1 -2404.1 -56.6 -4.2 4.0;  3 2 1243.8 237.5 0.4 -0.3;  3 3 453.6 -549.5 -15.6 -4.1;
    4 0 895.0 0.0 -1.6 0.0;  4 1 799.5 278.6 -2.4 -1.1;  4 2 55.7 -133.9 -6.0 4.1;
    4 3 -281.1 212.0 5.6 1.6;  4 4 12.1 -375.6 -7.0 -4.4;  5 0 -233.2 0.0 0.6 0.0;
    5 1 368.9 45.4 1.4 -0.5;  5 2 187.2 220.2 0.0 2.2;  5 3 -138.7 -122.9 0.6 0.4;
    5 4 -142.0 43.0 2.2 1.7;  5 5 20.9 106.1 0.9 1.9;  6 0 64.4 0.0 -0.2 0.0;
    6 1 63.8 -18.4 -0.4 0.3;  6 2 76.9 16.8 0.9 -1.6;  6 3 -115.7 48.8 1.2 -0.4;
    6 4 -40.9 -59.8 -0.9 0.9;  6 5 14.9 10.9 0.3 0.7;  6 6 -60.7 72.7 0.9 0.9;
    7 0 79.5 0.0 -0.0 0.0;  7 1 -77.0 -48.9 -0.1 0.6;  7 2 -8.8 -14.4 -0.1 0.5;
    7 3 59.3 -1.0 0.5 -0.8;  7 4 15.8 23.4 -0.1 0.0;  7 5 2.5 -7.4 -0.8 -1.0;
    7 6 -11.1 -25.1 -0.8 0.6;  7 7 14.2 -2.3 0.8 -0.2;  8 0 23.2 0.0 -0.1 0.0;
    8 1 10.8 7.1 0.2 -0.2;  8 2 -17.5 -12.6 0.0 0.5;  8 3 2.0 11.4 0.5 -0.4;
    8 4 -21.7 -9.7 -0.1 0.4;  8 5 16.9 12.7 0.3 -0.5;  8 6 15.0 0.7 0.2 -0.6;
    8 7 -16.8 -5.2 -0.0 0.3;  8 8 0.9 3.9 0.2 0.2;  9 0 4.6 0.0 -0.0 0.0;
    9 1 7.8 -24.8 -0.1 -0.3;  9 2 3.0 12.2 0.1 0.3;  9 3 -0.2 8.3 0.3 -0.3;
    9 4 -2.5 -3.3 -0.3 0.3;  9 5 -13.1 -5.2 0.0 0.2;  9 6 2.4 7.2 0.3 -0.1;
    9 7 8.6 -0.6 -0.1 -0.2;  9 8 -8.7 0.8 0.1 0.4;  9 9 -12.9 10.0 -0.1 0.1;
    10 0 -1.3 0.0 0.1 0.0;  10 1 -6.4 3.3 0.0 0.0;  10 2 0.2 0.0 0.1 -0.0;
    10 3 2.0 2.4 0.1 -0.2;  10 4 -1.0 5.3 -0.0 0.1;  10 5 -0.6 -9.1 -0.3 -0.1;
    10 6 -0.9 0.4 0.0 0.1;  10 7 1.5 -4.2 -0.1 0.0;  10 8 0.9 -3.8 -0.1 -0.1;
    10 9 -2.7 0.9 -0.0 0.2;  10 10 -3.9 -9.1 -0.0 -0.0;  11 0 2.9 0.0 0.0 0.0;
    11 1 -1.5 0.0 -0.0 -0.0;  11 2 -2.5 2.9 0.0 0.1;  11 3 2.4 -0.6 0.0 -0.0;
    11 4 -0.6 0.2 0.0 0.1;  11 5 -0.1 0.5 -0.1 -0.0;  11 6 -0.6 -0.3 0.0 -0.0;
    11 7 -0.1 -1.2 -0.0 0.1;  11 8 1.1 -1.7 -0.1 -0.0;  11 9 -1.0 -2.9 -0.1 0.0;
    11 10 -0.2 -1.8 -0.1 0.0;  11 11 2.6 -2.3 -0.1 0.0;  12 0 -2.0 0.0 0.0 0.0;
    12 1 -0.2 -1.3 0.0 -0.0;  12 2 0.3 0.7 -0.0 0.0;  12 3 1.2 1.0 -0.0 -0.1;
    12 4 -1.3 -1.4 -0.0 0.1;  12 5 0.6 -0.0 -0.0 -0.0;  12 6 0.6 0.6 0.1 -0.0;
    12 7 0.5 -0.1 -0.0 -0.0;  12 8 -0.1 0.8 0.0 0.0;  12 9 -0.4 0.1 0.0 -0.0;
    12 10 -0.2 -1.0 -0.1 -0.0;  12 11 -1.3 0.1 -0.0 0.0;  12 12 -0.7 0.2 -0.1 -0.1;
"""
_COF = [(int(r[0]), int(r[1])) + tuple(float(v) for v in r[2:]) for r in (p.split() for p in _WMM.split(';')) if r]


def year_of(date=None):
    d = date or datetime.date.today()
    start = datetime.date(d.year, 1, 1)
    return d.year + (d - start).days / (datetime.date(d.year + 1, 1, 1) - start).days


def declination(lat, lon, year):
    """Degrees, east positive, at sea level."""
    a, f = 6378.137, 1 / 298.257223563
    e2 = f * (2 - f)
    la, lo = math.radians(lat), math.radians(lon)
    rc = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    p, z = rc * math.cos(la), rc * (1 - e2) * math.sin(la)
    r = math.hypot(p, z)
    phi = math.asin(z / r)                                  # geocentric latitude
    ct, st = math.sin(phi), max(math.cos(phi), 1e-10)       # cos / sin of the colatitude
    # Schmidt semi-normalised Legendre functions P[n][m] and their derivative by colatitude
    N = 12
    P = [[0.0] * (N + 2) for _ in range(N + 1)]
    D = [[0.0] * (N + 2) for _ in range(N + 1)]
    P[0][0] = 1.0
    for n in range(1, N + 1):
        for m in range(n + 1):
            if n == m:
                k = math.sqrt((2 * n - 1) / (2 * n)) if n > 1 else 1.0
                P[n][m] = k * st * P[n - 1][m - 1]
                D[n][m] = k * (st * D[n - 1][m - 1] + ct * P[n - 1][m - 1])
            else:
                q = math.sqrt(n * n - m * m)
                k1, k2 = (2 * n - 1) / q, math.sqrt((n - 1) ** 2 - m * m) / q if n - 1 > m else 0.0
                P2, D2 = (P[n - 2][m], D[n - 2][m]) if n > 1 else (0.0, 0.0)
                P[n][m] = k1 * ct * P[n - 1][m] - k2 * P2
                D[n][m] = k1 * (ct * D[n - 1][m] - st * P[n - 1][m]) - k2 * D2
    dt = year - WMM_EPOCH
    bn = be = bd = 0.0
    for n, m, g, h, dg, dh in _COF:
        g, h = g + dt * dg, h + dt * dh
        s = (6371.2 / r) ** (n + 2)
        c, si = math.cos(m * lo), math.sin(m * lo)
        bn += s * (g * c + h * si) * D[n][m]                # north  = +dV/dcolatitude / r
        be += s * m * (g * si - h * c) * P[n][m] / st
        bd -= s * (n + 1) * (g * c + h * si) * P[n][m]
    d = la - phi                                            # geocentric -> geodetic
    x = bn * math.cos(d) + bd * math.sin(d)
    return math.degrees(math.atan2(be, x))


def convergence(e, n, zone):
    """Degrees from true north to the north of the UTM grid, east positive."""
    la0, lo0 = (float(v) for v in osm.to_latlon(e, n - 50.0, zone))
    la1, lo1 = (float(v) for v in osm.to_latlon(e, n + 50.0, zone))
    la, e2 = math.radians((la0 + la1) / 2), 0.00669438       # e2: a degree of latitude is not quite as long as one along the equator
    k = (1 - e2 * math.sin(la) ** 2) / (1 - e2)
    return math.degrees(math.atan2(k * (lo1 - lo0) * math.cos(la), la1 - la0))


def map_angle(want, bounds, grid_id=2032, date=None, log=print):
    """Degrees from grid north to the north of the map (east positive) for export.Georef.
    want: 'magnetic', 'grid' (0) or a number of degrees."""
    w = str(want).strip().lower()
    if w == 'grid':
        log('North: the north of the UTM grid is up (north=grid)')
        return 0.0
    if w != 'magnetic':
        try:
            ang = float(w)
        except ValueError:
            raise SystemExit(f'north={want}: use magnetic, grid or a number of degrees') from None
        if not abs(ang) <= 180:
            raise SystemExit(f'north={want}: the angle must be between -180 and 180 degrees')
        log(f'North: map turned {ang:.2f} degrees from the UTM grid (north={want})')
        return ang
    zone = grid_id - 2000
    if not 1 <= zone <= 60:
        log('  WARNING: the UTM zone of the data is not known, so magnetic north cannot be worked out - the north of the grid is up. '
            'Give the angle yourself with --set north=<degrees>')
        return 0.0
    e, n = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    lat, lon = (float(v) for v in osm.to_latlon(e, n, zone))
    year = year_of(date)
    if not WMM_EPOCH <= year <= WMM_END:
        log(f'  WARNING: the magnetic model in automap/north.py is made for {WMM_EPOCH:.0f}-{WMM_END:.0f}; the angle for {year:.0f} is less certain')
    dec, con = declination(lat, lon, year), convergence(e, n, zone)
    ang = round(dec - con, 2)
    log(f'North: magnetic north is up. Map turned {ang:.2f} degrees from the UTM grid '
        f'(declination {dec:.2f}, grid convergence {con:.2f}, {year:.1f})')
    return ang
