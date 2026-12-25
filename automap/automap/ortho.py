"""Ortho photos as an input for the trained models.

A photo is brought onto the 1 m vegetation grid as four bands: mean red,
green and blue, and how much the brightness varies inside the cell
(texture; measured on 0.5 m pixels).  The models get colour ratios rather
than raw colours, and brightness relative to the whole photo, because photos
from different flights and seasons differ a lot in plain colour.

The mapmagic download has a winter photo (OrthoWinter_*.zip, JPEG 0.25 m +
world file).  Any georeferenced photo works: JPEG/PNG + world file, or a
GeoTIFF, in ETRS89 / UTM 32.  The file name must contain "ortho" or "orto"
(ortofoto).
"""
from __future__ import annotations

import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ndi

from .geo import Grid

IMG_EXT = ('.jpg', '.jpeg', '.png', '.tif', '.tiff')
WORLD_EXT = {'.jpg': '.jgw', '.jpeg': '.jgw', '.png': '.pgw', '.tif': '.tfw', '.tiff': '.tfw'}

FEATURES = ['o_red', 'o_green', 'o_exg', 'o_bright', 'o_tex', 'o_tex_6', 'o_exg_6', 'o_bright_6', 'o_dark_frac_6']


@dataclass
class Ortho:
    fine: np.ndarray       # (3, H, W) uint8 RGB on the 0.5 m terrain grid (what the neural network sees)
    fine_valid: np.ndarray  # (H, W) bool
    rgb: np.ndarray = None   # (3, ny, nx) uint8 mean colour on the 1 m vegetation grid
    tex: np.ndarray = None   # (ny, nx) uint8: brightness spread inside the 1 m cell (x4)
    valid: np.ndarray = None  # (ny, nx) bool

    def __post_init__(self):
        if self.rgb is None:
            self.rgb, self.tex, self.valid = _coarse(self.fine, self.fine_valid)


def _coarse(fine, fvalid, f=2):
    """0.5 m pixels -> 1 m cells: mean colour, brightness spread, valid."""
    _, H, W = fine.shape
    h, w = H // f, W // f
    blk = fine[:, :h * f, :w * f].astype(np.float32).reshape(3, h, f, w, f)
    mean = blk.mean(axis=(2, 4))
    sd = blk.mean(axis=0).std(axis=(1, 3))
    valid = fvalid[:h * f, :w * f].reshape(h, f, w, f).all(axis=(1, 3))
    return np.clip(mean, 0, 255).astype(np.uint8), np.clip(sd * 4, 0, 255).astype(np.uint8), valid


# ---------------------------------------------------------------------------
# finding and opening photos
# ---------------------------------------------------------------------------
def _world(text, w, h):
    v = [float(t) for t in text.split()[:6]]
    a, d, b, e, c, f = v
    return (abs(a), abs(e), c - abs(a) / 2, f + abs(e) / 2)       # px, py, west edge, north edge


def _geo_of(path, member=None, zf=None):
    """(px, py, x0, y1, w, h) of an image file (or zip member)."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    suf = Path(member or path).suffix.lower()
    if zf is not None:
        names = zf.namelist()
        stem = member[:-len(suf)]
        wf = next((n for n in names if n.lower() in (stem.lower() + WORLD_EXT.get(suf, '.wld'), stem.lower() + '.wld')), None)
        with zf.open(member) as fh:
            im = Image.open(fh)
            w, h = im.size
            tags = getattr(im, 'tag_v2', {}) or {}
        if wf is None and 33550 not in tags:
            return None
        if wf is not None:
            px, py, x0, y1 = _world(zf.read(wf).decode('latin-1'), w, h)
            return px, py, x0, y1, w, h
    else:
        with Image.open(path) as im:
            w, h = im.size
            tags = getattr(im, 'tag_v2', {}) or {}
        for ext in (WORLD_EXT.get(suf, '.wld'), '.wld'):
            wf = Path(path).with_suffix(ext)
            if wf.exists():
                px, py, x0, y1 = _world(wf.read_text(encoding='latin-1'), w, h)
                return px, py, x0, y1, w, h
    sc, tie = tags.get(33550), tags.get(33922)
    if sc and tie:
        return float(sc[0]), float(sc[1]), float(tie[3]) - float(tie[0]) * float(sc[0]), float(tie[4]) + float(tie[1]) * float(sc[1]), w, h
    return None


class ImageIndex:
    """Ortho photos (also inside .zip files) in some folders, found by position."""

    def __init__(self, dirs, log=print, names=('ortho', 'orto')):
        self.items = []      # (path, member or None, (px, py, x0, y1, w, h))
        for d in dirs:
            d = Path(d)
            files = [d] if d.is_file() else sorted(d.rglob('*'))
            for p in files:
                low = p.name.lower()
                if not p.is_file() or not any(n in low for n in names):
                    continue
                try:
                    if p.suffix.lower() == '.zip':
                        with zipfile.ZipFile(p) as z:
                            for m in z.namelist():
                                if m.lower().endswith(IMG_EXT):
                                    g = _geo_of(p, m, z)
                                    if g:
                                        self.items.append((p, m, g))
                    elif p.suffix.lower() in IMG_EXT:
                        g = _geo_of(p)
                        if g:
                            self.items.append((p, None, g))
                except Exception as e:
                    log(f'  {p.name}: not readable as an ortho photo ({type(e).__name__}: {e})')
        if self.items:
            log(f'{len(self.items)} ortho photo(s) found')

    def overlapping(self, bounds):
        out = []
        for p, m, (px, py, x0, y1, w, h) in self.items:
            if x0 < bounds[2] and x0 + w * px > bounds[0] and y1 > bounds[1] and y1 - h * py < bounds[3]:
                out.append((p, m, (px, py, x0, y1, w, h)))
        return out


def _open(p, m):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    if m is None:
        return Image.open(p), None
    td = tempfile.TemporaryDirectory()
    q = Path(td.name) / Path(m).name
    with zipfile.ZipFile(p) as z:
        q.write_bytes(z.read(m))
    return Image.open(q), td


# ---------------------------------------------------------------------------
# photo -> 1 m grid
# ---------------------------------------------------------------------------
def to_grid(items, grid: Grid, log=print) -> Ortho:
    """The photo(s) resampled onto `grid` (the 0.5 m terrain grid; the 1 m
    vegetation grid gets the block means)."""
    ny, nx = grid.shape
    out = np.zeros((3, ny, nx), np.uint8)
    valid = np.zeros((ny, nx), bool)
    fine = grid.res
    for p, m, (px, py, x0, y1, w, h) in items:
        im, td = _open(p, m)
        try:
            # JPEG: let the decoder shrink the picture while reading (much less memory)
            scale = 1
            while px * scale * 2 <= fine + 1e-9 and w // (scale * 2) > 0:
                scale *= 2
            if scale > 1 and im.format == 'JPEG':
                im.draft('RGB', (w // scale, h // scale))
            im = im.convert('RGB')
            W, H = im.size
            spx, spy = px * w / W, py * h / H
            gx0, gy1 = grid.x0, grid.y1
            gx1, gy0 = gx0 + nx * fine, gy1 - ny * fine
            c0 = int(np.floor((max(gx0, x0) - x0) / spx)); c1 = int(np.ceil((min(gx1, x0 + W * spx) - x0) / spx))
            r0 = int(np.floor((y1 - min(gy1, y1)) / spy)); r1 = int(np.ceil((y1 - max(gy0, y1 - H * spy)) / spy))
            if c1 <= c0 or r1 <= r0:
                continue
            arr = np.asarray(im.crop((c0, r0, c1, r1)), np.uint8)
            del im
            fx0 = max(gx0, x0 + c0 * spx); fy1 = min(gy1, y1 - r0 * spy)
            fc0 = int(round((fx0 - gx0) / fine)); fr0 = int(round((gy1 - fy1) / fine))
            fc1 = min(nx, int(np.floor((min(gx1, x0 + c1 * spx) - gx0) / fine)))
            fr1 = min(ny, int(np.floor((gy1 - max(gy0, y1 - r1 * spy)) / fine)))
            if fc1 <= fc0 or fr1 <= fr0:
                continue
            if spx < fine * 0.75:                                   # still finer than the target: smooth first
                arr = cv2.GaussianBlur(arr, (0, 0), 0.4 * fine / spx)
            xs = ((gx0 + (np.arange(fc0, fc1) + 0.5) * fine - (x0 + c0 * spx)) / spx - 0.5).astype(np.float32)
            for a0 in range(fr0, fr1, 2048):                        # in strips: the coordinate tables of a big map are large
                a1 = min(fr1, a0 + 2048)
                ys = (((y1 - r0 * spy) - (gy1 - (np.arange(a0, a1) + 0.5) * fine)) / spy - 0.5).astype(np.float32)
                mx, my = np.meshgrid(xs, ys)
                f = cv2.remap(arr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                sl = (slice(a0, a1), slice(fc0, fc1))
                new = ~valid[sl] & (f.astype(np.int32).sum(axis=2) > 3)          # pure black = no photo
                for k in range(3):
                    out[k][sl][new] = f[..., k][new]
                valid[sl] |= new
            del arr
        finally:
            if td is not None:
                td.cleanup()
    return Ortho(out, valid)


def is_ortho_name(name):
    n = name.lower()
    return 'ortho' in n or 'orto' in n          # (Danish downloads say "ortofoto")


def from_images(geo_images, grid: Grid, log=print):
    """From the pipeline's template images: those with "ortho" in the name (grid: the 0.5 m terrain grid)."""
    items = []
    for g in geo_images:
        if is_ortho_name(g.path.name) and g.path.suffix.lower() in IMG_EXT:
            items.append((g.path, None, (g.px, g.py, g.x0, g.y1, g.width, g.height)))
    if not items:
        return None
    o = to_grid(items, grid, log)
    if o.valid.mean() < 0.05:
        return None
    log(f'  ortho photo: {o.valid.mean():.0%} of the area covered')
    return o


def save(path, o: Ortho):
    np.savez_compressed(path, fine=o.fine, fine_valid=o.fine_valid)


def load(path, grid: Grid = None, vgrid: Grid = None):
    d = np.load(path, allow_pickle=False)
    if 'fine' not in d.files:
        return None                                                 # (written by an older version)
    o = Ortho(d['fine'], d['fine_valid'])
    if grid is not None and o.fine_valid.shape != grid.shape:
        return None
    if vgrid is not None and o.valid.shape != vgrid.shape:
        o.rgb, o.tex, o.valid = (_fit(a, vgrid.shape) for a in (o.rgb, o.tex, o.valid))
    return o


def _fit(a, shape):
    out = np.zeros(a.shape[:-2] + tuple(shape), a.dtype)
    h, w = min(shape[0], a.shape[-2]), min(shape[1], a.shape[-1])
    out[..., :h, :w] = a[..., :h, :w]
    return out


def write_for_sample(path, ml, grid, index: ImageIndex, log=print):
    items = index.overlapping(grid.bounds)
    if not items:
        log(f'  no ortho photo covers {ml.name}')
        return False
    o = to_grid(items, grid, log)
    if o.valid.mean() < 0.05:
        log(f'  ortho photo covers too little of {ml.name}')
        return False
    save(path, o)
    log(f'  ortho: {o.valid.mean():.0%} of the sample covered, from ' + ', '.join(sorted({p.name for p, _, _ in items})))
    return True


# ---------------------------------------------------------------------------
# what the models see
# ---------------------------------------------------------------------------
def feature_channels(o: Ortho, vgrid: Grid):
    """FEATURES rasters (float32, NaN where there is no photo)."""
    ny, nx = vgrid.shape
    if o is None:
        for _ in FEATURES:
            yield np.full((ny, nx), np.nan, np.float32)
        return
    res = vgrid.res
    r, g, b = (o.rgb[k].astype(np.float32) for k in range(3))
    s = r + g + b + 1.0
    v = o.valid
    bright = s / 3.0
    med = float(np.median(bright[v][::7])) if v.any() else 1.0
    G = lambda a, sg: ndi.gaussian_filter(a, sg / res, mode='nearest')
    nan = lambda a: np.where(v, a, np.nan).astype(np.float32)
    exg = (2 * g - r - b) / s
    yield nan(G(r / s, 0.7))
    yield nan(G(g / s, 0.7))
    yield nan(G(exg, 0.7))
    yield nan(G(bright / max(med, 1.0), 0.7))
    yield nan(G(o.tex.astype(np.float32) / 4.0, 1.0))
    m6 = G(bright, 3.0)
    yield nan(np.sqrt(np.maximum(G(bright * bright, 3.0) - m6 * m6, 0)) / max(med, 1.0))
    yield nan(G(exg, 3.0))
    yield nan(m6 / max(med, 1.0))
    yield nan(G((bright < 0.6 * med).astype(np.float32), 3.0))


NET_CHANNELS = ['ortho_red', 'ortho_green', 'ortho_bright', 'ortho_detail', 'ortho_have']


def net_inputs(o: Ortho, shape):
    """The ortho layers of the neural network on the 0.5 m grid, roughly -2..2
    (all 0 without a photo: 'ortho_have' tells the network which it is)."""
    out = np.zeros((len(NET_CHANNELS),) + tuple(shape), np.float16)
    if o is None:
        return out
    f = _fit(o.fine, shape).astype(np.float32)
    v = _fit(o.fine_valid, shape)
    s = f.sum(axis=0) + 1.0
    bright = s / 3.0
    med = float(np.median(bright[v][::11])) if v.any() else 1.0
    out[0] = np.where(v, np.clip((f[0] / s - 1 / 3) * 10, -2, 2), 0)
    out[1] = np.where(v, np.clip((f[1] / s - 1 / 3) * 10, -2, 2), 0)
    out[2] = np.where(v, np.clip(bright / max(med, 1.0) - 1.0, -2, 2), 0)
    det = bright - ndi.gaussian_filter(bright, 4.0, mode='nearest')            # 2 m: paths, ditches, edges
    out[3] = np.where(v, np.clip(det / max(med, 1.0) * 4, -2, 2), 0)
    out[4] = v
    return out
