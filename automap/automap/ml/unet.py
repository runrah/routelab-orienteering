"""Neural network (U-Net) for AutOmap: training and prediction.  Needs PyTorch.

    python -m automap.ml.unet --smoke                      # short self test on made-up data
    python -m automap.ml.unet --data ../dataset            # train on the samples from automap.ml.dataset

One network looks at 256 m x 256 m pieces of terrain (0.5 m cells, 12 input
layers made from the point cloud) and predicts, for every cell,
  * the land-cover class (forest / open / rough open / slow / walk / fight)
  * a 0..1 heat map for each of: path, track, ride, watercourse, earth wall,
    knoll, depression, pit, boulder.
The model is written to <out>/unet.pt and is then used by `python -m automap`.

The ground is split into 250 m blocks: 70 % train, 15 % validation (picks
the best epoch), 15 % test (reported once at the end, never used otherwise).
"""
from __future__ import annotations
import argparse
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as TF

from . import dataset, rasters, tiles
from . import models as M

MODEL_FILE = 'unet.pt'
UNLABELLED = 3


# ---------------------------------------------------------------------------
# device
# ---------------------------------------------------------------------------
def pick_device(want='auto', log=print):
    """Returns torch.device and says clearly what was chosen."""
    has_cuda = torch.cuda.is_available()
    if want == 'cuda' and not has_cuda:
        raise SystemExit('--device cuda was requested, but this PyTorch cannot see a CUDA GPU '
                         f'(torch {torch.__version__}, built with CUDA: {torch.version.cuda}).')
    dev = torch.device('cuda' if (want in ('auto', 'cuda') and has_cuda) else 'cpu')
    if dev.type == 'cuda':
        p = torch.cuda.get_device_properties(0)
        log(f'Device: cuda:0 - {p.name}, {p.total_memory / 2 ** 30:.1f} GB  (torch {torch.__version__}, CUDA {torch.version.cuda})')
    else:
        log(f'Device: CPU  (torch {torch.__version__})' + ('' if want == 'cpu' else '   *** WARNING: no CUDA GPU found - training will be very slow ***'))
    return dev


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------
class Block(nn.Module):
    def __init__(self, cin, cout):
        super().__init__()
        g = 8 if cout % 8 == 0 else 1
        self.body = nn.Sequential(
            nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.GroupNorm(g, cout), nn.SiLU(inplace=True),
            nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.GroupNorm(g, cout), nn.SiLU(inplace=True))

    def forward(self, x):
        return self.body(x)


class UNet(nn.Module):
    """Five-level U-Net with two heads (land cover, heat maps)."""

    def __init__(self, n_in, n_veg, n_marks, base=32):
        super().__init__()
        ch = [base, base * 2, base * 4, base * 8, base * 8]
        self.enc = nn.ModuleList()
        prev = n_in
        for c in ch:
            self.enc.append(Block(prev, c))
            prev = c
        self.pool = nn.MaxPool2d(2)
        self.dec = nn.ModuleList([Block(ch[i + 1] + ch[i], ch[i]) for i in reversed(range(len(ch) - 1))])
        self.head_veg = nn.Conv2d(ch[0], n_veg, 1)
        self.head_marks = nn.Conv2d(ch[0], n_marks, 1)
        nn.init.constant_(self.head_marks.bias, -3.0)       # symbols are rare: start from "nothing here"

    def forward(self, x):
        skips = []
        last = len(self.enc) - 1
        for i, e in enumerate(self.enc):
            x = e(x)
            if i < last:
                skips.append(x)
                x = self.pool(x)
        for d in self.dec:
            s = skips.pop()
            x = TF.interpolate(x, size=s.shape[-2:], mode='bilinear', align_corners=False)
            x = d(torch.cat([x, s], dim=1))
        return self.head_veg(x), self.head_marks(x)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
ORTHO_DROP = 0.25          # share of training patches shown without the ortho photo


class MapData:
    """All rasters of one map in memory."""

    def __init__(self, sample, patch, test_maps=(), channels=None):
        self.name = sample.name
        x = rasters.inputs(sample.L, channels, getattr(sample, 'ortho', None))
        self.has_ortho = getattr(sample, 'ortho', None) is not None
        veg, marks = rasters.targets(sample)
        split = rasters.split_raster(sample, test_maps)
        split[~rasters._up2(sample.cover, veg.shape)] = UNLABELLED      # outside the cut area / no LiDAR
        h, w = veg.shape
        ph, pw = max(0, patch - h), max(0, patch - w)
        if ph or pw:                           # map smaller than one patch: pad with "unlabelled"
            x = np.pad(x, ((0, 0), (0, ph), (0, pw)))
            marks = np.pad(marks, ((0, 0), (0, ph), (0, pw)))
            veg = np.pad(veg, ((0, ph), (0, pw)), constant_values=255)
            split = np.pad(split, ((0, ph), (0, pw)), constant_values=UNLABELLED)
        self.x, self.veg, self.marks, self.split = x, veg, marks, split
        self.shape = veg.shape

    def crop(self, r, c, patch, which):
        """Arrays for one patch; only cells of split `which` carry labels."""
        sl = (slice(r, r + patch), slice(c, c + patch))
        mask = self.split[sl] == which
        veg = np.where(mask, self.veg[sl], 255).astype(np.uint8)
        return self.x[(slice(None),) + sl], veg, self.marks[(slice(None),) + sl], mask


class Sampler:
    """Random training patches centred on training blocks, with flips/rotations."""

    def __init__(self, maps, patch, seed=0, channels=None):
        self.maps, self.patch = maps, patch
        ch = list(channels or rasters.CHANNELS)
        self.ortho_idx = [ch.index(c) for c in rasters.ORTHO_CHANNELS if c in ch]
        self.rng = np.random.default_rng(seed)
        self.centres = []
        for m in maps:
            rr, cc = np.nonzero(m.split[::32, ::32] == 0)
            self.centres.append(np.column_stack([rr, cc]) * 32)
        n = np.array([len(c) for c in self.centres], np.float64)
        if n.sum() == 0:
            raise SystemExit('No training cells: every map is in --test-maps or has no labelled ground.')
        self.p = n / n.sum()

    def batch(self, n):
        p = self.patch
        xs, vs, ms, ks = [], [], [], []
        for _ in range(n):
            mi = int(self.rng.choice(len(self.maps), p=self.p))
            m = self.maps[mi]
            r0, c0 = self.centres[mi][self.rng.integers(len(self.centres[mi]))]
            j = self.rng.integers(-p // 4, p // 4 + 1, 2)
            r = int(np.clip(r0 - p // 2 + j[0], 0, m.shape[0] - p))
            c = int(np.clip(c0 - p // 2 + j[1], 0, m.shape[1] - p))
            x, veg, marks, mask = m.crop(r, c, p, 0)
            if self.ortho_idx and self.rng.random() < ORTHO_DROP:
                x = x.copy()
                x[self.ortho_idx] = 0                 # as if there were no photo: the network must also work without one
            k = int(self.rng.integers(4))
            flip = bool(self.rng.integers(2))

            def aug(a):
                a = np.rot90(a, k, axes=(-2, -1))
                return a[..., ::-1] if flip else a
            xs.append(aug(x)); vs.append(aug(veg)); ms.append(aug(marks)); ks.append(aug(mask))
        x = torch.from_numpy(np.ascontiguousarray(np.stack(xs)).astype(np.float32))
        veg = torch.from_numpy(np.ascontiguousarray(np.stack(vs)).astype(np.int64))
        marks = torch.from_numpy(np.ascontiguousarray(np.stack(ms)).astype(np.float32) / 255.0)
        mask = torch.from_numpy(np.ascontiguousarray(np.stack(ks)).astype(np.float32)).unsqueeze(1)
        return x, veg, marks, mask


def class_weights(maps):
    """Land-cover class weights and heat-map positive weights from the training cells."""
    vc = np.zeros(rasters.N_VEG, np.float64)
    pos = np.zeros(len(rasters.MARKS), np.float64)
    tot = 0.0
    for m in maps:
        tr = m.split[::4, ::4] == 0
        v = m.veg[::4, ::4][tr]
        vc += np.bincount(v[v < rasters.N_VEG], minlength=rasters.N_VEG)
        pos += (m.marks[:, ::4, ::4][:, tr].astype(np.float64) / 255.0).sum(axis=1)
        tot += tr.sum()
    f = vc / max(vc.sum(), 1.0)
    vw = 1.0 / np.sqrt(np.maximum(f, 1e-3))
    vw = vw / vw.mean()
    pw = np.clip(np.sqrt((tot - pos) / np.maximum(pos, 1.0)), 1.0, 30.0)
    return vw.astype(np.float32), pw.astype(np.float32)


# ---------------------------------------------------------------------------
# loss / evaluation
# ---------------------------------------------------------------------------
def loss_fn(lv, lm, veg, marks, mask, vw, pw):
    lv, lm = lv.float(), lm.float()
    n_lab = (veg != 255).sum().clamp(min=1)
    loss_v = TF.cross_entropy(lv, veg, weight=vw, ignore_index=255, reduction='sum') / n_lab
    bce = TF.binary_cross_entropy_with_logits(lm, marks, pos_weight=pw.view(1, -1, 1, 1), reduction='none')
    msum = mask.sum().clamp(min=1.0)
    loss_b = (bce * mask).sum() / (msum * lm.shape[1])
    p = torch.sigmoid(lm) * mask
    t = marks * mask
    dice = 1.0 - (2.0 * (p * t).sum(dim=(0, 2, 3)) + 1.0) / (p.sum(dim=(0, 2, 3)) + t.sum(dim=(0, 2, 3)) + 1.0)
    return loss_v + loss_b + 0.5 * dice.mean(), (float(loss_v.detach()), float(loss_b.detach()), float(dice.mean().detach()))


_starts = tiles.starts


@torch.no_grad()
def evaluate(model, maps, which, patch, device, amp):
    """Cell-wise scores on the blocks of split `which` (1 validation, 2 test)."""
    model.eval()
    conf = np.zeros((rasters.N_VEG, rasters.N_VEG), np.int64)
    K = len(rasters.MARKS)
    tp, fp, fn = np.zeros(K), np.zeros(K), np.zeros(K)
    for m in maps:
        for r in _starts(m.shape[0], patch, patch):
            for c in _starts(m.shape[1], patch, patch):
                x, veg, marks, mask = m.crop(r, c, patch, which)
                if mask.mean() < 0.01:
                    continue
                xt = torch.from_numpy(np.ascontiguousarray(x).astype(np.float32)).unsqueeze(0).to(device)
                with torch.autocast(device_type=device.type, enabled=amp):
                    lv, lm = model(xt)
                pv = lv.float().argmax(dim=1)[0].cpu().numpy()
                pm = (torch.sigmoid(lm.float())[0] > 0.5).cpu().numpy()
                ok = veg != 255
                conf += np.bincount(veg[ok].astype(np.int64) * rasters.N_VEG + pv[ok], minlength=rasters.N_VEG ** 2).reshape(rasters.N_VEG, -1)
                t = marks > 127
                for k in range(K):
                    a, b = pm[k][mask], t[k][mask]
                    tp[k] += (a & b).sum(); fp[k] += (a & ~b).sum(); fn[k] += (~a & b).sum()
    acc = float(np.trace(conf) / max(conf.sum(), 1))
    f1 = np.where(tp + fn > 0, 2 * tp / np.maximum(2 * tp + fp + fn, 1), np.nan)
    mf1 = float(np.nanmean(f1)) if np.isfinite(f1).any() else 0.0
    return dict(veg_acc=acc, f1=f1, mean_f1=mf1, score=acc + mf1, conf=conf)


def _report(res, log, title):
    log(f'{title}: land cover agrees with the map in {res["veg_acc"]:.0%} of the cells; mean heat-map F1 {res["mean_f1"]:.2f}')
    log('   F1 per layer: ' + ', '.join(f'{n} {v:.2f}' if np.isfinite(v) else f'{n} -' for n, v in zip(rasters.MARKS, res['f1'])))
    c = res['conf']
    if c.sum():
        rec = np.diag(c) / np.maximum(c.sum(axis=1), 1)
        log('   land cover found: ' + ', '.join(f'{n} {v:.0%}' for n, v, s in zip(M_VEG, rec, c.sum(axis=1)) if s > 0))


M_VEG = ['forest', 'open', 'rough open', 'slow', 'walk', 'fight']


# ---------------------------------------------------------------------------
# checkpoints
# ---------------------------------------------------------------------------
def save_model(path, model, base, extra=None, channels=None):
    cfg = dict(channels=list(channels or rasters.CHANNELS), marks=list(rasters.MARKS), n_veg=rasters.N_VEG, base=int(base), res=0.5)
    cfg.update(extra or {})
    torch.save(dict(state=model.state_dict(), config=cfg), str(path))


def load_model(path, device):
    try:
        ck = torch.load(str(path), map_location='cpu', weights_only=False)
    except TypeError:                          # PyTorch older than 1.13 has no weights_only
        ck = torch.load(str(path), map_location='cpu')
    cfg = ck['config']
    nb = len(rasters.BASE_CHANNELS)
    ch = list(cfg['channels'])
    if ch[:nb] != list(rasters.BASE_CHANNELS) or any(c not in rasters.EXTRA_CHANNELS for c in ch[nb:]) or list(cfg['marks']) != list(rasters.MARKS):
        raise ValueError('unet.pt was trained with different input/output layers than this program version - train again')
    model = UNet(len(cfg['channels']), cfg['n_veg'], len(cfg['marks']), cfg['base'])
    model.load_state_dict(ck['state'])
    return model.to(device).eval(), cfg


# ---------------------------------------------------------------------------
# prediction on a whole map area
# ---------------------------------------------------------------------------
@torch.no_grad()
def predict(L, path, device='auto', log=print, tile=512, overlap=96, batch=4, ortho=None):
    """-> dict(veg=(6,H,W) float16 probabilities, marks={name: (H,W) float16}) on L.grid."""
    dev = pick_device(device, log) if not isinstance(device, torch.device) else device
    model, cfg = load_model(path, dev)
    amp = dev.type == 'cuda'
    missing = [c for c in rasters.CHANNELS if c not in cfg['channels']]
    if missing:
        log(f'  (this network was trained without {len(missing)} of the current input layers: it still works; train again to let it use them)')
    if 'ortho_have' in cfg['channels']:
        log('  (ortho photo: ' + ('used' if ortho is not None else 'none - the network works without it, a little less well') + ')')
    x = rasters.inputs(L, cfg['channels'], ortho)
    T = tiles.Tiles(x, cfg['n_veg'] + len(cfg['marks']), tile, overlap)
    for i in range(0, len(T.pos), batch):
        chunk = T.pos[i:i + batch]
        xt = torch.from_numpy(np.stack([T.take(p) for p in chunk])).to(dev)
        with torch.autocast(device_type=dev.type, enabled=amp):
            lv, lm = model(xt)
        out = torch.cat([torch.softmax(lv.float(), dim=1), torch.sigmoid(lm.float())], dim=1).cpu().numpy()
        for p, o in zip(chunk, out):
            T.put(p, o)
    return T.result(cfg['n_veg'], cfg['marks'])


# ---------------------------------------------------------------------------
# training
# ---------------------------------------------------------------------------
def train(samples, out_dir, epochs=60, steps=300, batch=8, patch=512, base=32, lr=3e-4, device='auto',
          test_maps=(), seed=0, amp=None, log=print, use_ortho=True):
    torch.manual_seed(seed)
    dev = pick_device(device, log)
    amp = (dev.type == 'cuda') if amp is None else (amp and dev.type == 'cuda')
    if dev.type == 'cuda':
        torch.backends.cudnn.benchmark = True
    t0 = time.time()
    samples = list(samples)
    n_ortho = sum(1 for s in samples if getattr(s, 'ortho', None) is not None)
    channels = list(rasters.CHANNELS)
    if not use_ortho or n_ortho == 0:
        channels = [c for c in channels if c not in rasters.ORTHO_CHANNELS]
        log('  ortho photo: not used' + ('' if not use_ortho else ' (no sample has one - add it with automap.ml.dataset --relabel --mapmagic ...)'))
    else:
        log(f'  ortho photo: {n_ortho} of {len(samples)} maps have one; {ORTHO_DROP:.0%} of the patches are shown without it')
    maps = []
    for s in samples:
        m = MapData(s, patch, test_maps, channels)
        maps.append(m)
        km2 = [(m.split == k).sum() * 0.25 / 1e6 for k in range(3)]
        log(f'  {m.name}: {m.shape[1] * 0.5 / 1000:.1f} x {m.shape[0] * 0.5 / 1000:.1f} km; labelled train {km2[0]:.2f}, validation {km2[1]:.2f}, test {km2[2]:.2f} km2')
    log(f'Rasters ready ({time.time() - t0:.0f} s)')
    vw_np, pw_np = class_weights(maps)
    vw, pw = torch.from_numpy(vw_np).to(dev), torch.from_numpy(pw_np).to(dev)
    model = UNet(len(channels), rasters.N_VEG, len(rasters.MARKS), base).to(dev)
    if dev.type == 'cuda':
        model = model.to(memory_format=torch.channels_last)
    n_par = sum(p.numel() for p in model.parameters())
    log(f'U-Net with {n_par / 1e6:.1f} M parameters; {epochs} epochs x {steps} steps, batch {batch}, patch {patch} px ({patch * 0.5:.0f} m), mixed precision {"on" if amp else "off"}')
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    total = epochs * steps
    warm = max(1, int(0.05 * total))

    def lr_at(i):                      # linear warm-up, then cosine decay to zero
        return (i + 1) / warm if i < warm else 0.5 * (1.0 + math.cos(math.pi * (i - warm) / max(1, total - warm)))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_at)
    try:
        scaler = torch.amp.GradScaler(dev.type, enabled=amp)
    except (AttributeError, TypeError):
        scaler = torch.cuda.amp.GradScaler(enabled=amp)
    sampler = Sampler(maps, patch, seed, channels)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    best, best_ep = -1.0, -1
    has_val = any((m.split == 1).any() for m in maps)
    for ep in range(1, epochs + 1):
        model.train()
        te = time.time()
        run = np.zeros(4)
        for _ in range(steps):
            x, veg, marks, mask = sampler.batch(batch)
            x = x.to(dev, non_blocking=True)
            if dev.type == 'cuda':
                x = x.contiguous(memory_format=torch.channels_last)
            veg, marks, mask = veg.to(dev), marks.to(dev), mask.to(dev)
            with torch.autocast(device_type=dev.type, enabled=amp):
                lv, lm = model(x)
            loss, parts = loss_fn(lv, lm, veg, marks, mask, vw, pw)
            if not torch.isfinite(loss):
                raise SystemExit('Loss became NaN/inf - try a lower --lr')
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            run += np.array([float(loss.detach()), *parts])
        run /= steps
        msg = f'epoch {ep:3d}/{epochs}  loss {run[0]:.3f} (land cover {run[1]:.3f}, heat maps {run[2]:.3f}, dice {run[3]:.3f})'
        if has_val:
            res = evaluate(model, maps, 1, patch, dev, amp)
            msg += f'  | validation: land cover {res["veg_acc"]:.0%}, F1 {res["mean_f1"]:.2f}'
            score = res['score']
        else:
            score = -run[0]
        if score > best or best_ep < 0:
            best, best_ep = score, ep
            save_model(out_dir / MODEL_FILE, model, base, dict(epoch=ep, patch=patch), channels)
            msg += '  *saved*'
        mem = f', GPU memory {torch.cuda.max_memory_allocated() / 2 ** 30:.1f} GB' if dev.type == 'cuda' else ''
        log(msg + f'  ({time.time() - te:.0f} s{mem})')
    log(f'Best epoch: {best_ep}.  Model: {out_dir / MODEL_FILE}')
    model, _ = load_model(out_dir / MODEL_FILE, dev)
    if dev.type == 'cuda':
        model = model.to(memory_format=torch.channels_last)
    if has_val:
        _report(evaluate(model, maps, 1, patch, dev, amp), log, 'Validation blocks')
    if any((m.split == 2).any() for m in maps):
        _report(evaluate(model, maps, 2, patch, dev, amp), log, 'TEST blocks (never used in training)')
    log(f'Total time {(time.time() - t0) / 60:.1f} min')
    return out_dir / MODEL_FILE


def smoke(device='auto', log=print):
    """Tiny end-to-end run on made-up data: rasters, training, saving, loading, prediction."""
    import tempfile
    log('Smoke test on made-up data (no dataset needed) ...')
    s = dataset.synthetic_sample()
    from .. import ortho as O
    rng = np.random.default_rng(3)
    s.ortho = O.Ortho(rng.integers(40, 200, (3,) + s.L.grid.shape, dtype=np.uint8), np.ones(s.L.grid.shape, bool))
    with tempfile.TemporaryDirectory() as d:
        path = train([s], d, epochs=2, steps=4, batch=2, patch=128, base=8, device=device, log=log)
        dev = pick_device(device, lambda *_: None)
        out = predict(s.L, path, dev, log, tile=128, overlap=32, batch=2, ortho=s.ortho)
        out2 = predict(s.L, path, dev, log, tile=128, overlap=32, batch=2)          # a map without a photo
        assert out2['veg'].shape == out['veg'].shape
    veg = out['veg'].astype(np.float32)
    assert veg.shape == (rasters.N_VEG,) + s.L.grid.shape, veg.shape
    assert np.isfinite(veg).all() and abs(float(veg.sum(axis=0).mean()) - 1.0) < 0.02
    assert set(out['marks']) == set(rasters.MARKS)
    assert all(np.isfinite(v.astype(np.float32)).all() and v.shape == s.L.grid.shape for v in out['marks'].values())
    pts = rasters.peaks(out['marks']['knoll'].astype(np.float32), s.L.grid, 0.5)
    lns = rasters.lines(out['marks']['path'].astype(np.float32), s.L.grid, 0.5, 5.0)
    log(f'  prediction ok: land cover {veg.shape}, {len(out["marks"])} heat maps, vectorising ok ({len(pts)} peaks, {len(lns)} lines)')
    log(f'SMOKE TEST PASSED on {dev.type.upper()}')


def main(argv=None):
    ap = argparse.ArgumentParser(prog='automap.ml.unet', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data', default='dataset', help='folder with the .npz samples from automap.ml.dataset')
    ap.add_argument('--out', default=str(M.DEFAULT_DIR), help='where to write unet.pt (default: inside the program, so it is used automatically)')
    ap.add_argument('--epochs', type=int, default=60)
    ap.add_argument('--steps', type=int, default=300, help='training steps per epoch')
    ap.add_argument('--batch', type=int, default=8)
    ap.add_argument('--patch', type=int, default=512, help='patch size in cells of 0.5 m (multiple of 16)')
    ap.add_argument('--base', type=int, default=32, help='network width (multiple of 8)')
    ap.add_argument('--lr', type=float, default=3e-4)
    ap.add_argument('--device', choices=('auto', 'cuda', 'cpu'), default='auto')
    ap.add_argument('--no-amp', action='store_true', help='turn mixed precision off')
    ap.add_argument('--test-maps', nargs='*', default=[], help='part of the name of maps to keep completely out of training')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--no-ortho', action='store_true', help='do not give the ortho photo to the network (less memory)')
    ap.add_argument('--smoke', action='store_true', help='run a short self test on made-up data and stop')
    a = ap.parse_args(argv)
    if a.smoke:
        smoke(a.device)
        return
    if a.patch % 16 or a.base % 8:
        raise SystemExit('--patch must be a multiple of 16 and --base a multiple of 8')
    files = dataset.sample_files(a.data)
    if not files:
        raise SystemExit(f'no samples (*.npz) in {Path(a.data).resolve()} - run automap.ml.dataset first')
    lines = []

    def log(msg):
        print(msg, flush=True); lines.append(str(msg))
    log(f'{len(files)} sample(s) in {Path(a.data).resolve()}')
    samples = [dataset.load_sample(f) for f in files]
    train(samples, a.out, a.epochs, a.steps, a.batch, a.patch, a.base, a.lr, a.device, a.test_maps, a.seed, not a.no_amp, log, not a.no_ortho)
    (Path(a.out) / 'unet_report.txt').write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    main()
