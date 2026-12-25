"""Grid / georeferencing helpers and small raster utilities."""
from __future__ import annotations
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi


@dataclass
class Grid:
    """North-up raster grid. Row 0 is the northern edge."""
    x0: float      # west edge
    y1: float      # north edge
    res: float
    nx: int
    ny: int

    @property
    def x1(self):
        return self.x0 + self.nx * self.res

    @property
    def y0(self):
        return self.y1 - self.ny * self.res

    @property
    def shape(self):
        return (self.ny, self.nx)

    @property
    def bounds(self):
        return (self.x0, self.y0, self.x1, self.y1)

    def cols_rows(self, x, y):
        c = np.floor((np.asarray(x) - self.x0) / self.res).astype(np.int64)
        r = np.floor((self.y1 - np.asarray(y)) / self.res).astype(np.int64)
        return c, r

    def frac_cr(self, x, y):
        """Continuous pixel-centre coordinates (col, row) for world x, y."""
        return (np.asarray(x) - self.x0) / self.res - 0.5, (self.y1 - np.asarray(y)) / self.res - 0.5

    def to_world(self, rows, cols):
        """World coords of (fractional) pixel-centre indices."""
        return self.x0 + (np.asarray(cols) + 0.5) * self.res, self.y1 - (np.asarray(rows) + 0.5) * self.res

    def with_res(self, res):
        f = res / self.res
        return Grid(self.x0, self.y1, res, int(round(self.nx / f)), int(round(self.ny / f)))

    @staticmethod
    def from_bounds(x0, y0, x1, y1, res):
        return Grid(float(x0), float(y1), float(res), int(round((x1 - x0) / res)), int(round((y1 - y0) / res)))


def sample(grid: Grid, arr, x, y, order=1):
    """Sample raster at world coordinates (bilinear by default)."""
    c, r = grid.frac_cr(x, y)
    scalar = np.ndim(c) == 0
    out = ndi.map_coordinates(arr, [np.atleast_1d(r), np.atleast_1d(c)], order=order, mode='nearest')
    return float(out[0]) if scalar else out


def fill_holes(z, valid, max_sigma=64.0):
    """Fill invalid cells by normalised convolution with growing kernels
    (smooth interpolation over gaps of any size)."""
    z = np.where(valid, z, 0).astype(np.float32)
    w = valid.astype(np.float32)
    out = z.copy()
    done = valid.copy()
    sigma = 1.0
    while not done.all() and sigma <= max_sigma:
        num = ndi.gaussian_filter(z, sigma, mode='nearest')
        den = ndi.gaussian_filter(w, sigma, mode='nearest')
        ok = (~done) & (den > 0.05)
        out[ok] = num[ok] / den[ok]
        done |= ok
        sigma *= 2
    if not done.all():
        # whatever is left: nearest valid value
        idx = ndi.distance_transform_edt(~done, return_distances=False, return_indices=True)
        out = out[tuple(idx)]
    return out


def resize_mean(arr, factor):
    """Downsample by integer factor with block mean."""
    ny, nx = arr.shape
    ny2, nx2 = ny // factor, nx // factor
    return arr[:ny2 * factor, :nx2 * factor].reshape(ny2, factor, nx2, factor).mean(axis=(1, 3))


def hillshade(z, res, az=315.0, alt=45.0, zf=2.0):
    gy, gx = np.gradient(z * zf, res)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(gy, -gx)   # rows grow southwards
    azr, altr = np.radians(360.0 - az + 90.0), np.radians(alt)
    hs = np.sin(altr) * np.sin(slope) + np.cos(altr) * np.cos(slope) * np.cos(azr - aspect)
    return np.clip(hs * 255, 0, 255).astype(np.uint8)


def disk(radius_px):
    r = int(np.ceil(radius_px))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return (xx * xx + yy * yy) <= radius_px * radius_px + 0.25
