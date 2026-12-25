"""Train AutOmap's models from samples made by automap.ml.dataset.

    python -m automap.ml.train --data dataset --out automap/data/models

The ground is cut into 250 m blocks; 70 % of the blocks are used for training,
15 % for validation (choosing thresholds) and 15 % are a test set the models
never see.  --test-maps keeps whole maps out as well.
"""
from __future__ import annotations
import argparse
import gc
import time
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from . import dataset, mapdata
from . import features as F
from . import models as M


def _rss():
    """Resident memory in MB (0 where the system does not say)."""
    try:
        with open('/proc/self/status') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return 0.0


class SampleSet:
    """The samples on disk, read one at a time.

    Six maps of LiDAR rasters are several GB, so only one is held in memory:
    `load(i)` reads a sample and the caller drops it before taking the next.
    The small part of every sample (name, symbols, lines) stays in `meta`.
    """

    def __init__(self, files):
        self.files = list(files)
        self.meta = [dataset.load_meta(f) for f in self.files]

    def __len__(self):
        return len(self.files)

    def load(self, i):
        gc.collect()
        return dataset.load_sample(self.files[i])


def _gbt(**kw):
    from sklearn.ensemble import HistGradientBoostingClassifier
    p = dict(max_iter=250, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=12, l2_regularization=1.0, random_state=0)
    p.update(kw)
    return HistGradientBoostingClassifier(**p)


def _optional_inputs(X, names, have, rng, share=None):
    """Cells of a map that has an optional input (FOT, ortho) are partly shown
    as if it were missing, so that the model also works for maps without it.
    have: {'fot': bool, 'ortho': bool} for this map."""
    share = F.FOT_MISSING_SHARE if share is None else share
    for g, cols in F.OPTIONAL_GROUPS.items():
        idx = [i for i, n in enumerate(names) if n in cols]
        if not idx:
            continue
        if have.get(g):
            X[np.ix_(rng.random(len(X)) < share, idx)] = np.nan
    return X


def _unused_columns(X, names):
    """Columns that are missing everywhere (no map had that input): set to 0
    (an all-missing column cannot be learned) and listed in the model."""
    off = [n for i, n in enumerate(names) if np.isnan(X[:, i]).all()]
    for n in off:
        X[:, names.index(n)] = 0.0
    return off


def _split(s, x, y, test_maps):
    sp = F.split_of(s.name, x, y)
    if any(t.lower() in s.name.lower() for t in test_maps):
        sp[:] = 2
    return sp


# ---------------------------------------------------------------------------
def point_tables(samples, test_maps, log, dome_tile=0):
    """{'hill': dict(X, y, split, xy, map), 'hole': ...}, and the mapped symbols."""
    kinds = (('hill', 1, M.HILL_CLASSES), ('hole', -1, M.HOLE_CLASSES))
    acc = {key: dict(X=[], y=[], split=[], xy=[], map=[]) for key, _, _ in kinds}
    truth = []
    # one map at a time, and both signs while it is loaded
    for mi in range(len(samples)):
        s = samples.load(mi)
        found = []
        for key, sign, classes in kinds:
            xy, X = F.point_candidates(s.L, sign, dome_tile)
            vg = s.L.vgrid
            c, r = vg.cols_rows(xy[:, 0], xy[:, 1])
            inside = s.cover[np.clip(r, 0, vg.ny - 1), np.clip(c, 0, vg.nx - 1)]
            xy, X = xy[inside], X[inside]
            y = np.zeros(len(xy), np.int64)
            for ci, cname in enumerate(classes[1:], 1):
                mp = np.array([[px, py] for (l, px, py) in s.points if l == cname]).reshape(-1, 2)
                # give priority to the candidates not yet taken by the other class
                idx = F.match_points(xy, np.where(y == 0, X[:, 0], -9.0), mp)
                y[idx[idx >= 0]] = ci
                for (px, py), j in zip(mp, idx):
                    truth.append((key, cname, mi, px, py, j >= 0))
            a = acc[key]
            a['X'].append(X); a['y'].append(y)
            a['split'].append(_split(s, xy[:, 0], xy[:, 1], test_maps))
            a['xy'].append(xy); a['map'].append(np.full(len(xy), mi))
            found.append(f'{len(xy)} {key}')
        log(f'  [{mi + 1}/{len(samples)}] {s.name}: ' + ' + '.join(found) + f' candidates   ({_rss():.0f} MB)')
        s = None
    out = {}
    for key, _, classes in kinds:
        a = acc[key]
        out[key] = dict(X=np.vstack(a['X']), y=np.concatenate(a['y']), split=np.concatenate(a['split']),
                        xy=np.vstack(a['xy']), map=np.concatenate(a['map']))
        t = out[key]
        log(f'  {key} candidates: {len(t["y"])}, of which mapped: ' + ', '.join(f'{(t["y"] == i).sum()} {c}' for i, c in enumerate(classes) if i))
    return out, truth


def _nms(xy, score, mapid, min_dist=10.0):
    order = np.argsort(-score)
    keep = []
    for i in order:
        if all(mapid[i] != mapid[k] or (xy[i, 0] - xy[k, 0]) ** 2 + (xy[i, 1] - xy[k, 1]) ** 2 >= min_dist ** 2 for k in keep[-400:]):
            keep.append(i)
    return np.array(keep, np.int64)


def _point_scores(t, pred_mask, truth_xy, truth_map, radius=10.0):
    """precision / recall of predicted symbols against mapped ones."""
    from scipy.spatial import cKDTree
    tp_pred = tp_truth = 0
    npred = int(pred_mask.sum())
    for mi in np.unique(np.concatenate([t['map'][pred_mask], truth_map])) if (npred or len(truth_map)) else []:
        p = t['xy'][pred_mask & (t['map'] == mi)]
        q = truth_xy[truth_map == mi]
        if len(p) and len(q):
            tp_pred += int((cKDTree(q).query(p)[0] <= radius).sum())
            tp_truth += int((cKDTree(p).query(q)[0] <= radius).sum())
    prec = tp_pred / npred if npred else 0.0
    rec = tp_truth / len(truth_xy) if len(truth_xy) else 0.0
    return prec, rec, npred


def train_points(samples, test_maps, log, dome_tile=0):
    tables, truth = point_tables(samples, test_maps, log, dome_tile)
    out = {}
    for key, classes in (('hill', M.HILL_CLASSES), ('hole', M.HOLE_CLASSES)):
        t = tables[key]
        dev = t['split'] != 2                      # training + validation blocks
        if (t['y'][dev] > 0).sum() < 10:
            log(f'  {key}: too few mapped symbols to learn from'); continue
        ylab = np.array(classes)[t['y']]
        ybin = np.where(t['y'] > 0, 'symbol', 'none')
        det = dict(class_weight='balanced', max_iter=120, max_leaf_nodes=6, min_samples_leaf=15, learning_rate=0.05, l2_regularization=3.0)
        tr_xy = np.array([[x, y] for (k, c, mi, x, y, ok) in truth if k == key]).reshape(-1, 2)
        tr_map = np.array([mi for (k, c, mi, x, y, ok) in truth if k == key], np.int64)
        tsplit = np.zeros(len(tr_xy), np.int8)
        for mi in range(len(samples)):
            m = tr_map == mi
            if m.any():
                tsplit[m] = _split(samples.meta[mi], tr_xy[m, 0], tr_xy[m, 1], test_maps)
        # scores for the development blocks from 5-fold cross-validation over blocks
        # (each block is scored by a model that did not see it) -> pick the threshold
        from sklearn.model_selection import GroupKFold
        grp = (t['map'] * 1000003 + np.floor(t['xy'][:, 0] / F.BLOCK).astype(np.int64) * 1009 + np.floor(t['xy'][:, 1] / F.BLOCK).astype(np.int64))
        score = np.zeros(len(ylab), np.float32)
        di = np.nonzero(dev)[0]
        for a_, b_ in GroupKFold(n_splits=min(5, len(np.unique(grp[di])))).split(di, groups=grp[di]):
            mdl = _gbt(**det).fit(t['X'][di[a_]], ybin[di[a_]])
            score[di[b_]] = M._proba(mdl, t['X'][di[b_]], ['none', 'symbol'])[:, 1]

        def drawn(mask, thr):
            m = mask & (score >= thr)
            k = _nms(t['xy'][m], score[m], t['map'][m]); mm = np.zeros(len(score), bool); mm[np.nonzero(m)[0][k]] = True
            return mm
        best = (0.5, -1.0)
        for thr in np.concatenate([np.arange(0.30, 0.96, 0.04)]):
            p, r, _ = _point_scores(t, drawn(dev, thr), tr_xy[tsplit != 2], tr_map[tsplit != 2])
            f1 = 2 * p * r / (p + r + 1e-9)
            if f1 > best[1]:
                best = (float(thr), f1)
        thr = best[0]
        res = {'cross-validation': _point_scores(t, drawn(dev, thr), tr_xy[tsplit != 2], tr_map[tsplit != 2])}
        model = _gbt(**det).fit(t['X'][dev], ybin[dev])
        pos = dev & (t['y'] > 0)
        kind = None
        if len(np.unique(ylab[pos])) > 1:
            kind = _gbt(max_iter=40, max_leaf_nodes=4, min_samples_leaf=5, learning_rate=0.08, l2_regularization=3.0).fit(t['X'][pos], ylab[pos])
        test = t['split'] == 2
        if test.any():
            score[test] = M._proba(model, t['X'][test], ['none', 'symbol'])[:, 1]
            res['test'] = _point_scores(t, drawn(test, thr), tr_xy[tsplit == 2], tr_map[tsplit == 2])
            # the old fixed rule for comparison: at least 0.6 m high, small and steep
            rule = test & (t['X'][:, F.POINT_FEATURES.index('dome')] >= 0.6) & (t['X'][:, 1] <= 130) & (t['X'][:, 6] >= 0.12)
            res['test (old rule)'] = _point_scores(t, rule, tr_xy[tsplit == 2], tr_map[tsplit == 2])
        n_t = int((tsplit == 2).sum())
        reach = ', '.join(f"{c} {np.mean([ok for (k, c2, mi, x, y, ok) in truth if k == key and c2 == c]):.0%} of {sum(1 for (k, c2, *_r) in truth if k == key and c2 == c)}" for c in classes[1:] if any(k == key and c2 == c for (k, c2, *_r) in truth))
        log(f'  {key}: threshold {thr:.2f}; mapped symbols with a bump/hole in the LiDAR within 8 m: {reach}')
        for name, (p, r, n) in res.items():
            log(f'     {name:24s} precision {p:4.0%}  recall {r:4.0%}  ({n} symbols drawn' + (f', {n_t} on the map)' if name.startswith('test') else ')'))
        out[key] = dict(model=model, kind=kind, default=classes[1], threshold=thr, classes=classes, features=F.POINT_FEATURES)
    return out


# ---------------------------------------------------------------------------
def _fot_road_lines(s):
    """FOT (and OSM) centre lines inside the sample's grid, cut at its frame, with their attributes / tags."""
    from .. import curves, fot
    out = []
    for f in s.vectors():
        if f.kind == 'line' and fot.LAYER_ROLES.get(f.layer.lower()) == 'road':
            out += [(xy, f.attrs) for xy in fot._clip_line(f.xy, s.L.grid.bounds) if curves.length(xy) >= 12.0]
    return out


def train_roads(samples, test_maps, log):
    """Road classes.  Maps with FOT data: learned on the FOT centre lines,
    labelled with what the mapper drew along them (see ml/roads.py).  Maps
    without: learned on the mapped lines themselves."""
    from . import roads as R
    Xs, ys, sps, n_fot = [], [], [], 0
    for mi in range(len(samples)):
        s = samples.load(mi)
        L = s.L
        if s.fot or s.osm:
            lt = _fot_road_lines(s)
            lines = [xy for xy, _ in lt]
            X, owner, pieces = R.line_table(lines, L, tags=[a for _, a in lt])
            labs = R.label_pieces(pieces, s.lines)
            n_fot += 1
        else:
            lines = [w for lab, w in s.lines if lab in F.ROAD_CLASSES]
            X, owner, pieces = R.line_table(lines, L)
            labs = [lab for lab, w in s.lines if lab in F.ROAD_CLASSES]
            labs = [labs[i] for i in owner]
        for x, lab, q in zip(X, labs, pieces):
            if lab is None:
                continue
            c, r = L.vgrid.cols_rows(q[:, 0], q[:, 1])
            ok = (c >= 0) & (c < L.vgrid.nx) & (r >= 0) & (r < L.vgrid.ny)
            if not ok.all() or s.cover[r, c].mean() < 0.8:
                continue
            m = q[len(q) // 2]
            Xs.append(x); ys.append(lab); sps.append(_split(s, m[0], m[1], test_maps)[0])
        src = ' + '.join(n for n, v in (('FOT', s.fot), ('OSM', s.osm)) if v)
        log(f'  {s.name}: ' + (f'{len(lines)} centre lines from {src}' if src else f'{len(lines)} mapped roads and paths (no FOT/OSM data for this map)'))
        s = None
    if len(ys) < 50:
        log('  roads: too few roads/paths'); return None
    X, y, sp = np.array(Xs), np.array(ys), np.array(sps)
    zero = [j for j in range(X.shape[1]) if np.isnan(X[:, j]).all()]
    X[:, zero] = 0.0
    if not any(R.FEATURES.index(n) in zero for n in R.OSM):
        log('  (with OpenStreetMap tags)')
    model = _gbt(class_weight='balanced', max_iter=200, min_samples_leaf=8).fit(X[sp == 0], y[sp == 0])
    log(f'  roads: {len(y)} pieces of {F.PIECE:.0f} m ({n_fot} map(s) with FOT); classes: ' + ', '.join(f'{(y == c).sum()} {c}' for c in R.CLASSES if (y == c).any()))
    for name, k in (('validation', 1), ('test', 2)):
        m = (sp == k) & (y != 'none')
        if m.sum() == 0:
            continue
        P = model.predict_proba(X[m])
        cl = list(model.classes_)
        if 'none' in cl:
            P[:, cl.index('none')] = 0
        pred = np.array(cl)[P.argmax(axis=1)]
        d = np.abs(np.array([R.ORDER[a] for a in pred]) - np.array([R.ORDER[a] for a in y[m]]))
        vals, cnt = np.unique(y[(sp == 0) & (y != 'none')], return_counts=True)
        base = (y[m] == vals[cnt.argmax()]).mean()
        log(f'     {name:11s} exact class {np.mean(pred == y[m]):4.0%}, within one class {np.mean(d <= 1):4.0%}   (always "{vals[cnt.argmax()]}": {base:.0%}; {m.sum()} pieces)')
        if k == 2:
            for c in F.ROAD_CLASSES:
                mc = y[m] == c
                if mc.sum() >= 5:
                    log(f'        {c:16s} {mc.sum():4d} pieces, drawn as: ' + ', '.join(f'{cc} {np.mean(pred[mc] == cc):.0%}' for cc in F.ROAD_CLASSES if np.mean(pred[mc] == cc) >= 0.05))
    return dict(model=model, classes=R.CLASSES, features=R.FEATURES, version=2, drop_unmapped=False, zero_columns=zero)


# ---------------------------------------------------------------------------
def train_veg(samples, test_maps, log, per_map=250000, seed=0):
    from .. import vegetation
    rng = np.random.default_rng(seed)
    Xs, ys, sps, rule = [], [], [], []
    for mi in range(len(samples)):
        s = samples.load(mi)
        ok = np.nonzero((s.veg != mapdata.IGNORE).ravel())[0]
        if len(ok) == 0:
            s = None
            continue
        pick = rng.choice(ok, min(per_map, len(ok)), replace=False)
        del ok
        r, c = np.unravel_index(pick, s.veg.shape)
        x, y = s.L.vgrid.to_world(r, c)
        # take the sampled cells channel by channel: the whole stack of
        # features is >1 GB for a big map, the sampled columns are ~20 MB
        names = F.VEG_MODEL_FEATURES
        cols = [ch.ravel()[pick] for ch in F.model_channels(s.L, names, None, s.ortho)]
        Xs.append(_optional_inputs(np.column_stack(cols).astype(np.float32, copy=False), names, dict(ortho=s.ortho is not None), rng)); del cols
        ys.append(s.veg.ravel()[pick]); sps.append(_split(s, x, y, test_maps))
        rule.append(vegetation.classify(s.L, vegetation.VegParams()).ravel()[pick])
        s = None
    X, y, sp, rule = np.vstack(Xs), np.concatenate(ys), np.concatenate(sps), np.concatenate(rule)
    off = _unused_columns(X, F.VEG_MODEL_FEATURES)
    if not off:
        log('  (with the ortho photo)')
    tr = sp == 0
    model = _gbt(max_iter=200, max_leaf_nodes=31, min_samples_leaf=50).fit(X[tr], y[tr])
    log(f'  land cover: {len(y)} sampled cells; map shares: ' + ', '.join(f'{mapdata.VEG_NAMES[k]} {(y == k).mean():.0%}' for k in range(6)))
    for name, k in (('validation', 1), ('test', 2)):
        m = sp == k
        if m.sum() == 0:
            continue
        pred = model.predict(X[m])
        log(f'     {name:11s} agreement with the map: model {np.mean(pred == y[m]):4.0%}, old thresholds {np.mean(rule[m] == y[m]):4.0%}')
        if k == 2:
            for c in range(6):
                mc = y[m] == c
                if mc.sum() > 200:
                    log(f'        {mapdata.VEG_NAMES[c]:11s} found {np.mean(pred[mc] == c):4.0%} (old {np.mean(rule[m][mc] == c):4.0%}); share on map {mc.mean():4.0%}, drawn by model {np.mean(pred == c):4.0%}')
    return dict(model=model, classes=mapdata.VEG_NAMES, features=F.VEG_MODEL_FEATURES, zero_features=off)


def train_marsh(samples, test_maps, log, per_map=200000, seed=0, attr='marsh', names=('marsh', 'indistinct marsh'), use_fot=True):
    """Per-cell model for an area symbol (marsh, or undergrowth with
    attr='under'), the way the ChatGPT version learns areas: cells well inside
    a mapped area (2 m in from the edge) are positives, cells more than 4 m
    outside are negatives, the band in between is left out."""
    what = names[0]
    rng = np.random.default_rng(seed)
    Xs, ys, sps, ws = [], [], [], []
    for mi in range(len(samples)):
        s = samples.load(mi)
        truth = getattr(s, attr, None)
        if truth is None:
            log(f'  {s.name}: no {what} labels - run automap.ml.dataset --relabel'); s = None; continue
        res = s.L.vgrid.res
        k_in, k_out = max(1, int(round(2.0 / res))), max(1, int(round(4.0 / res)))
        lab = np.zeros(truth.shape, np.uint8)
        use = s.veg != mapdata.IGNORE
        for v in (1, 2):
            core = ndi.binary_erosion(truth == v, iterations=k_in)
            lab[core] = v
        guard = ndi.binary_dilation(truth > 0, iterations=k_out) & (lab == 0)
        use &= ~guard
        ok = np.flatnonzero(use.ravel())
        if len(ok) == 0:
            s = None; continue
        pos = np.flatnonzero((use & (lab > 0)).ravel())
        neg = np.flatnonzero((use & (lab == 0)).ravel())
        pp = rng.choice(pos, min(per_map // 3, len(pos)), replace=False) if len(pos) else pos.astype(np.int64)
        nn = rng.choice(neg, min(per_map, len(neg)), replace=False)
        pick = np.concatenate([pp, nn])
        # weights that undo the sampling, so that scores are those of the whole map
        ws.append(np.concatenate([np.full(len(pp), len(pos) / max(len(pp), 1)), np.full(len(nn), len(neg) / max(len(nn), 1))]))
        r, c = np.unravel_index(pick, lab.shape)
        x, y = s.L.vgrid.to_world(r, c)
        fn = F.MARSH_FEATURES
        vec = s.vectors() if use_fot else None
        cols = [ch.ravel()[pick] for ch in F.model_channels(s.L, fn, vec, s.ortho)]
        Xs.append(_optional_inputs(np.column_stack(cols).astype(np.float32, copy=False), fn,
                                   dict(fot=bool(s.fot) and use_fot, osm=bool(s.osm) and use_fot, ortho=s.ortho is not None), rng)); del cols
        ys.append(lab.ravel()[pick]); sps.append(_split(s, x, y, test_maps))
        s = None
    if not Xs:
        log(f'  {what}: no samples'); return None
    X, y, sp, w = np.vstack(Xs), np.concatenate(ys), np.concatenate(sps), np.concatenate(ws)
    off = _unused_columns(X, F.MARSH_FEATURES)
    if set(F.FOT_FEATURES) <= set(off):
        use_fot = False
    if not set(F.ORTHO_FEATURES) & set(off):
        log(f'  ({what} with the ortho photo)')
    if (y[sp == 0] > 0).sum() < 200:
        log(f'  {what}: too few {what} cells to learn from'); return None
    model = _gbt(max_iter=200, max_leaf_nodes=31, min_samples_leaf=50, class_weight='balanced').fit(X[sp == 0], y[sp == 0])
    log(f'  {what}: {len(y)} sampled cells; {names[0]} {(y == 1).sum()}, {names[1]} {(y == 2).sum()}')
    best = 0.5
    for name, k in (('validation', 1), ('test', 2)):
        m = sp == k
        if m.sum() == 0 or (y[m] > 0).sum() == 0:
            continue
        P = model.predict_proba(X[m])
        cl = list(model.classes_)
        pm = 1.0 - P[:, cl.index(0)] if 0 in cl else np.ones(m.sum())
        wk, t_ = w[m], y[m] > 0
        if k == 1:                         # threshold with the best F1 on validation blocks (whole-map weights)
            f1s = []
            for thr in np.arange(0.3, 0.97, 0.025):
                pr = pm >= thr
                tp = wk[pr & t_].sum()
                f1s.append((2 * tp / max(wk[pr].sum() + wk[t_].sum(), 1e-9), thr))
            best = float(max(f1s)[1])
        pr = pm >= best
        tp = wk[pr & t_].sum()
        log(f'     {name:11s} any {what}, measured over the whole blocks: precision {tp / max(wk[pr].sum(), 1e-9):4.0%}, '
            f'recall {tp / max(wk[t_].sum(), 1e-9):4.0%} (threshold {best:.2f})')
    return dict(model=model, threshold=best, features=F.MARSH_FEATURES, use_fot=use_fot, zero_features=off)


# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(prog='automap.ml.train', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', default='dataset', help='folder with the .npz samples from automap.ml.dataset')
    ap.add_argument('--out', default=str(M.DEFAULT_DIR), help='where to write the models (default: inside the program, so they are used automatically)')
    ap.add_argument('--test-maps', nargs='*', default=[], help='part of the name of maps to keep completely out of training')
    ap.add_argument('--only', nargs='*', choices=('points', 'roads', 'veg', 'marsh', 'under'), help='train only these')
    ap.add_argument('--dome-tile', type=int, default=0, metavar='N',
                    help='compute the "dome" point feature on N x N tiles instead of the whole map '
                         '(try 3072 if the run still runs out of memory; a few per mille of the '
                         'candidates on a tile seam then get a slightly lower dome value)')
    a = ap.parse_args(argv)
    import joblib
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    lines = []

    def log(msg):
        print(msg, flush=True); lines.append(msg)
    files = dataset.sample_files(a.data)
    if not files:
        raise SystemExit(f'no samples in {a.data} - run automap.ml.dataset first')
    samples = SampleSet(files)
    for m in samples.meta:
        log(f'{m.name}: {m.cover_m2 / 1e6:.2f} km2, {len(m.points)} point symbols, {len(m.lines)} lines' + ('   [test only]' if any(t.lower() in m.name.lower() for t in a.test_maps) else ''))
    todo = a.only or ('points', 'roads', 'veg', 'marsh', 'under')
    t0 = time.time()
    if 'points' in todo:
        log('Point symbols'); m = train_points(samples, a.test_maps, log, a.dome_tile)
        if m:
            joblib.dump(m, out / 'points.joblib', compress=3)
    if 'roads' in todo:
        log('Roads and paths'); m = train_roads(samples, a.test_maps, log)
        if m:
            joblib.dump(m, out / 'roads.joblib', compress=3)
    if 'veg' in todo:
        log('Land cover'); m = train_veg(samples, a.test_maps, log)
        if m:
            joblib.dump(m, out / 'veg.joblib', compress=3)
    if 'marsh' in todo:
        log('Marsh'); m = train_marsh(samples, a.test_maps, log)
        if m:
            joblib.dump(m, out / 'marsh.joblib', compress=3)
        gc.collect()
    if 'under' in todo:
        log('Undergrowth'); m = train_marsh(samples, a.test_maps, log, attr='under', names=('undergrowth (407)', 'dense undergrowth (409)'), use_fot=False)
        if m:
            joblib.dump(m, out / 'under.joblib', compress=3)
        gc.collect()
    log(f'Models written to {out}  ({time.time() - t0:.0f} s, peak {_rss():.0f} MB resident)')
    (out / 'training_report.txt').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    main()
