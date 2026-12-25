"""Trained models: loading and applying them to new LiDAR data."""
from __future__ import annotations
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from . import features as F

DEFAULT_DIR = Path(__file__).resolve().parents[1] / 'data' / 'models'
HILL_CLASSES = ['none', 'knoll', 'boulder']
HOLE_CLASSES = ['none', 'depression', 'pit']


def load(folder=None, log=print):
    """dict with any of 'points', 'roads', 'veg'; empty if nothing usable."""
    folder = Path(folder) if folder else DEFAULT_DIR
    out = {}
    if not folder.is_dir():
        return out
    ready = {}
    if (folder / 'trees.json').exists():                     # the same models as plain numbers (automap.ml.forest)
        from . import forest
        ready = forest.load(folder)
    try:
        import joblib
    except ImportError:
        joblib = None
    if joblib is None and not ready:
        log('  (scikit-learn/joblib not installed - trained models not used)')
        return out
    for name in ('points', 'roads', 'veg', 'marsh', 'under'):
        p = folder / f'{name}.joblib'
        if name in ready or p.exists():
            try:
                out[name] = ready[name] if name in ready else joblib.load(p)
                if name == 'roads' and out[name].get('version', 1) >= 2:
                    from . import roads as R
                    if not set(out[name].get('features', [])) <= set(R.FEATURES):
                        del out[name]
                        log(f'  {p.name} was trained with another set of measurements - not used; run automap.ml.train again')
                        continue
                if name in ('marsh', 'under', 'veg'):
                    feats = list(out[name].get('features', F.VEG_FEATURES))
                    known = set(F.VEG_FEATURES) | set(F.MARSH_TERRAIN) | set(F.FOT_FEATURES) | set(F.OSM_FEATURES) | set(F.ORTHO_FEATURES)
                    if not set(feats) <= known or (name != 'veg' and not set(F.MARSH_TERRAIN) <= set(feats)):
                        del out[name]
                        log(f'  {p.name} was trained with another set of measurements - not used; run automap.ml.train again')
                        continue
                if name == 'points':
                    for key in ('hill', 'hole'):
                        if key in out[name] and list(out[name][key].get('features', [])) != list(F.POINT_FEATURES):
                            del out[name]
                            log(f'  {p.name} was trained with an older set of measurements - not used; run automap.ml.train again')
                            break
            except Exception as e:      # version mismatch etc.
                log(f'  could not load {p.name} ({type(e).__name__}: {e}) - using the built-in rules instead; retrain with automap.ml.train')
    return out


def _proba(model, X, classes):
    """Probabilities in the order of `classes` (a model may not have seen all)."""
    p = model.predict_proba(X)
    out = np.zeros((len(X), len(classes)), np.float32)
    for j, c in enumerate(model.classes_):
        out[:, classes.index(c)] = p[:, j]
    return out


def predict_points(L, m, exclude=None, min_dist=10.0, scale=1.0):
    """-> list of (label, x, y, score, major, minor, rank).  scale < 1 lowers
    the threshold (more symbols), scale > 1 raises it.  rank = score divided
    by the threshold (1 = only just accepted)."""
    res = []
    for sign, key, classes in ((1, 'hill', HILL_CLASSES), (-1, 'hole', HOLE_CLASSES)):
        if key not in m:
            continue
        xy, X = F.point_candidates(L, sign)
        if len(xy) == 0:
            continue
        score = _proba(m[key]['model'], X, ['none', 'symbol'])[:, 1]
        ok = score >= m[key]['threshold'] * scale
        kind = m[key].get('kind')
        lab = np.array([m[key]['default']] * len(xy), dtype=object)
        if kind is not None and ok.any():
            lab[ok] = kind.predict(X[ok])
        if exclude is not None:
            c, r = L.grid.cols_rows(xy[:, 0], xy[:, 1])
            ok &= ~exclude[np.clip(r, 0, L.grid.ny - 1), np.clip(c, 0, L.grid.nx - 1)]
        for i in np.nonzero(ok)[0]:
            res.append((str(lab[i]), float(xy[i, 0]), float(xy[i, 1]), float(score[i]), float(X[i, 3]), float(X[i, 4]),
                        float(score[i] / max(m[key]['threshold'] * scale, 1e-6))))
    # keep the most certain symbol where several crowd together
    res.sort(key=lambda t: -t[3])
    kept = []
    for t in res:
        if all((t[1] - k[1]) ** 2 + (t[2] - k[2]) ** 2 >= min_dist ** 2 for k in kept):
            kept.append(t)
    return kept


def predict_road(xy, L, m, veg_block, allowed=None):
    """Class name for a centre line (pieces vote with their probabilities)."""
    pieces = F.line_pieces(xy)
    if not pieces:
        return None
    X = np.array([F.road_features(q, L, veg_block) for q in pieces])
    P = _proba(m['model'], X, F.ROAD_CLASSES)
    w = np.array([len(q) for q in pieces], np.float32)[:, None]
    lp = (np.log(P + 1e-4) * w).sum(axis=0)
    if allowed:
        for j, c in enumerate(F.ROAD_CLASSES):
            if c not in allowed:
                lp[j] = -np.inf
    return F.ROAD_CLASSES[int(np.argmax(lp))]


def _columns(L, m, fot=None, ortho=None):
    """Feature rasters for model m, with the optional inputs it was trained without set to 0."""
    names = list(m.get('features', F.VEG_FEATURES))
    off = set(m.get('zero_features', ()))
    if not m.get('use_fot', True):
        off |= set(F.FOT_FEATURES) | set(F.OSM_FEATURES)
    chans = F.model_channels(L, names, fot, ortho)
    return [np.zeros_like(c) if n in off else c for n, c in zip(names, chans)]


def predict_veg(L, m, smooth=1.0, bias=None, ortho=None, with_prob=False):
    """Class raster (0 forest .. 5 fight) on L.vgrid; with_prob: also the (6, ny, nx) weights it was chosen from."""
    chans = _columns(L, m, None, ortho)
    ny, nx = chans[0].shape
    model = m['model']
    P = np.zeros((6, ny, nx), np.float32)
    rows = max(1, 400000 // nx)
    for r0 in range(0, ny, rows):
        blk = np.column_stack([c[r0:r0 + rows].ravel() for c in chans])
        p = model.predict_proba(blk)
        for j, c in enumerate(model.classes_):
            P[int(c), r0:r0 + rows] = p[:, j].reshape(-1, nx)
    prior = np.asarray(m.get('prior_correction', np.ones(6)), np.float32)[:, None, None]
    P = P * prior
    if bias is not None:
        P = P * np.asarray(bias, np.float32)[:, None, None]
    for k in range(6):
        P[k] = ndi.gaussian_filter(P[k], smooth / L.vgrid.res, mode='nearest')
    cls = P.argmax(axis=0).astype(np.uint8)
    return (cls, P) if with_prob else cls


def predict_marsh(L, m, fot=None, ortho=None):
    """(p_marsh, p_indistinct) on L.vgrid, each 0..1.  The undergrowth model
    is of the same kind: (p_407, p_409)."""
    model = m['model']
    vg = L.vgrid
    chans = _columns(L, m, fot, ortho)
    out = np.zeros((3, vg.ny, vg.nx), np.float32)
    rows = max(1, 300000 // vg.nx)
    cl = [int(c) for c in model.classes_]
    for r0 in range(0, vg.ny, rows):
        blk = np.column_stack([c[r0:r0 + rows].ravel() for c in chans])
        p = model.predict_proba(blk)
        for j, c in enumerate(cl):
            out[c, r0:r0 + rows] = p[:, j].reshape(-1, vg.nx)
    return out[1], out[2]
