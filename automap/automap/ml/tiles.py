"""Cutting a map area into overlapping squares for the neural network and joining the answers (no PyTorch needed here)."""
from __future__ import annotations

import numpy as np


def starts(size, patch, step):
    s = list(range(0, max(size - patch, 0) + 1, step))
    if s[-1] != max(size - patch, 0):
        s.append(max(size - patch, 0))
    return s


class Tiles:
    """x: (channels, H, W) inputs.  For each p in .pos: put(p, network(take(p))); then result()."""

    def __init__(self, x, n_out, tile=512, overlap=96):
        self.H, self.W = x.shape[1:]
        ph, pw = max(0, tile - self.H), max(0, tile - self.W)
        if ph or pw:
            x = np.pad(x, ((0, 0), (0, ph), (0, pw)), mode='edge')
        self.x, self.tile = x, tile
        h, w = x.shape[1:]
        ramp = np.minimum(np.arange(1, tile + 1), np.arange(tile, 0, -1)).astype(np.float32)
        w1 = np.clip(ramp / overlap, 0.02, 1.0)
        self.win = np.outer(w1, w1)
        self.acc = np.zeros((n_out, h, w), np.float32)
        self.wsum = np.zeros((h, w), np.float32)
        self.pos = [(r, c) for r in starts(h, tile, tile - overlap) for c in starts(w, tile, tile - overlap)]

    def take(self, p):
        r, c = p
        return self.x[:, r:r + self.tile, c:c + self.tile].astype(np.float32)

    def put(self, p, out):
        r, c = p
        self.acc[:, r:r + self.tile, c:c + self.tile] += out * self.win
        self.wsum[r:r + self.tile, c:c + self.tile] += self.win

    def result(self, n_veg, marks):
        """-> dict(veg=(n_veg,H,W) float16 probabilities, marks={name: (H,W) float16})."""
        self.acc /= np.maximum(self.wsum, 1e-6)
        a = self.acc[:, :self.H, :self.W]
        return dict(veg=a[:n_veg].astype(np.float16), marks={n: a[n_veg + k].astype(np.float16) for k, n in enumerate(marks)})
