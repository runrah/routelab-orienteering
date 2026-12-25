"""The trained trees without scikit-learn.

A model made by scikit-learn (HistGradientBoostingClassifier in a .joblib
file) can be written as plain numbers and used with NumPy only.  RouteLab
does that: its version of AutOmap runs in a web browser, where the
scikit-learn version the models were made with is not to be had.

    python -m automap.ml.forest <folder with .joblib> <out folder>

writes `trees.json` (everything but the trees) and `trees.bin` (the trees,
one record of 24 bytes per node, see NODE).  The answers are the same as
from scikit-learn.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np

# a leaf has feature -1 and its value in `num`; `left` and `right` count from the first node of the tree
NODE = np.dtype([('num', '<f8'), ('left', '<i4'), ('right', '<i4'), ('feature', '<i4'), ('nan_left', '<i4')])
walk = None                 # a faster way to do Forest._raw, put here by automap.web


class Forest:
    """predict / predict_proba / classes_ of a gradient boosting classifier."""

    def __init__(self, classes, base, per_round, starts, nodes):
        self.classes_ = np.array(classes)
        self.base = np.asarray(base, np.float64).ravel()
        self.k = per_round                                   # trees per round: 1 with two classes, else one per class
        self.starts = np.asarray(starts, np.int32)
        self.nodes = nodes

    def _raw(self, X):
        out = np.repeat(self.base[None, :], len(X), axis=0)
        rows = np.arange(len(X))
        num, left, right, feat, nanl = (self.nodes[n] for n in NODE.names)
        for t, s in enumerate(self.starts):
            at = np.full(len(X), s, np.int64)
            todo = rows[feat[at] >= 0]
            while len(todo):
                a = at[todo]
                v = X[todo, feat[a]]
                go = np.where(np.isnan(v), nanl[a] != 0, v <= num[a])
                a = s + np.where(go, left[a], right[a])
                at[todo] = a
                todo = todo[feat[a] >= 0]
            out[:, t % self.k] += num[at]
        return out

    def predict_proba(self, X):
        X = np.ascontiguousarray(X, np.float64)
        raw = (walk or Forest._raw)(self, X)
        if self.k == 1:
            p = 1.0 / (1.0 + np.exp(-raw[:, 0]))
            return np.column_stack([1.0 - p, p])
        e = np.exp(raw - raw.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)

    def predict(self, X):
        return self.classes_[self.predict_proba(X).argmax(axis=1)]


def _pack(model, blocks):
    if getattr(model, 'is_categorical_', None) is not None:
        raise ValueError('trees with categories cannot be written')
    starts = []
    for round_ in model._predictors:
        for p in round_:
            n = p.nodes
            q = np.zeros(len(n), NODE)
            leaf = n['is_leaf'] != 0
            q['num'] = np.where(leaf, n['value'], n['num_threshold'])
            q['left'], q['right'] = n['left'], n['right']
            q['feature'] = np.where(leaf, -1, n['feature_idx'])
            q['nan_left'] = n['missing_go_to_left']
            starts.append(sum(len(b) for b in blocks))
            blocks.append(q)
    return dict(_forest=True, classes=model.classes_.tolist(), base=np.ravel(model._baseline_prediction).tolist(),
                per_round=len(model._predictors[0]), starts=starts)


def save(folder, out):
    """All .joblib models of `folder` -> trees.json + trees.bin in `out`."""
    import joblib
    blocks, info = [], {}

    def plain(v):
        if hasattr(v, 'predict_proba'):
            return _pack(v, blocks)
        if isinstance(v, dict):
            return {k: plain(w) for k, w in v.items()}
        if isinstance(v, (list, tuple)):
            return [plain(w) for w in v]
        return v.tolist() if hasattr(v, 'tolist') else v
    for p in sorted(Path(folder).glob('*.joblib')):
        info[p.stem] = plain(joblib.load(p))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'trees.json').write_text(json.dumps(info), encoding='utf-8')
    (out / 'trees.bin').write_bytes(np.concatenate(blocks).tobytes())


def load(folder):
    """-> dict with the same content as the .joblib files, or {}."""
    folder = Path(folder)
    if not (folder / 'trees.json').exists():
        return {}
    nodes = np.frombuffer((folder / 'trees.bin').read_bytes(), NODE)

    def live(v):
        if isinstance(v, dict):
            if v.get('_forest'):
                return Forest(v['classes'], v['base'], v['per_round'], v['starts'], nodes)
            return {k: live(w) for k, w in v.items()}
        return v
    return live(json.loads((folder / 'trees.json').read_text(encoding='utf-8')))


if __name__ == '__main__':
    save(sys.argv[1], sys.argv[2])
