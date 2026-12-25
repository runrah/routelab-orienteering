"""AutOmap inside a web page (RouteLab).

The page runs this program with Pyodide.  Three parts are done by the page
itself, because it is faster there or because Python cannot do it in a
browser: reading the point cloud, running the neural network, and asking
OpenStreetMap.  Everything else is the same code as on a PC, so the map is
the same.

`page` is the object that the page's script (gen/make.mjs) hands over:
  page.log(text)
  page.ground(x0, y1, res, nx, ny)           -> {n, zsum, zcnt, anyc, isum}
  page.profile(dtm, x0, y1, res, nx, ny, vres, vnx, vny) -> {counts, chm, bld, wat, fc, fh, b4, call}
  page.net(tiles, n_channels)                -> {next(i): the answer for tile i}, or null when it cannot run
  page.osm(query)                            -> text of the answer, or null
  page.walk(X, ...)                          the trained trees, see _walk
All but log and walk are asynchronous.
"""
from __future__ import annotations
import json
import math
from pathlib import Path

import numpy as np

from . import lidar
from .cli import _apply_overrides
from .pipeline import Options, discover, steps

HERE = Path(__file__).resolve().parent
DATA = Path('/work/in')
OUT = Path('/work/out')


def _array(a, dtype, shape):
    return np.frombuffer(a.to_py(), dtype).reshape(shape)


async def _layers(page, grid, veg_res, log):
    ny, nx = shape = grid.shape
    g = await page.ground(grid.x0, grid.y1, grid.res, nx, ny)
    npts = int(g.n)
    log(f'  {npts / 1e6:.1f} M points inside the map area')
    zcnt = _array(g.zcnt, np.uint32, shape).astype(np.float64)
    dtm, coverage, inten = lidar.ground_layers(grid, _array(g.zsum, np.float64, shape), zcnt,
                                               _array(g.anyc, np.uint8, shape), _array(g.isum, np.float64, shape))
    del g
    v = grid.with_res(veg_res)
    vs = v.shape
    p = await page.profile(np.ascontiguousarray(dtm).tobytes(), grid.x0, grid.y1, grid.res, nx, ny, v.res, v.nx, v.ny)
    U = np.uint32
    return lidar.assemble(grid, v, dtm, coverage, inten, zcnt, _array(p.counts, U, (5,) + vs), _array(p.chm, np.float32, vs), _array(p.bld, U, vs),
                          _array(p.wat, U, vs), _array(p.fc, U, vs), _array(p.fh, U, vs), _array(p.b4, U, (4,) + vs), _array(p.call, np.float32, vs), npts)


async def _net(page, L, path, ortho, log):
    from .ml import rasters, tiles
    cfg = json.loads(path.with_suffix('.json').read_text())
    log('Neural network ...')
    log('  (ortho photo: ' + ('used' if ortho is not None else 'none - the network works without it, a little less well') + ')')
    n_out = cfg['n_veg'] + len(cfg['marks'])
    T = tiles.Tiles(rasters.inputs(L, cfg['channels'], ortho), n_out)
    run = await page.net(len(T.pos), len(cfg['channels']))
    if run is None:
        log('  the neural network could not be started - the trained trees are used instead')
        return None
    try:
        # a few squares are sent ahead, so that every worker of the page has something to do
        ahead = int(run.ahead)
        sent = 0
        for i, p in enumerate(T.pos):
            while sent < len(T.pos) and sent < i + ahead:
                run.send(sent, T.take(T.pos[sent]).tobytes())
                sent += 1
            T.put(p, _array(await run.get(i), np.float32, (n_out, T.tile, T.tile)))
    finally:
        run.close()
    return T.result(cfg['n_veg'], cfg['marks'])


def _walk(page):
    from pyodide.ffi import create_proxy

    def walk(forest, X):
        out = np.repeat(forest.base[None, :], len(X), axis=0)
        c = getattr(forest, '_cols', None)
        if c is None:
            c = forest._cols = [np.ascontiguousarray(forest.nodes[n]) for n in forest.nodes.dtype.names]
        arrays = [create_proxy(a) for a in (X, *c, forest.starts, out)]
        try:
            page.walk(*arrays, X.shape[1], forest.k)
        finally:
            for a in arrays:
                a.destroy()
        return out
    return walk


async def make(page, job):
    """job (JSON text): name, bounds, scale, interval, clouds [{name, bounds, epsg}], net, models, form_lines, index_contours,
    symbols (file name), osm ('auto', 'local', 'off'), set ['name=value', ...].  Other input files lie in /work/in.
    -> path of the file for RouteLab."""
    from . import osm
    from .ml import forest
    osm.file_bounds = lambda p: (-math.inf, -math.inf, math.inf, math.inf)      # a file added in the page is meant for this area
    job = json.loads(job)
    log = page.log
    inp = discover(DATA)
    inp.name = job['name']
    inp.point_clouds = [lidar.Cloud(c['name'], tuple(c['bounds']), c.get('epsg')) for c in job['clouds']]
    opt = Options(scale=int(job['scale']), interval=float(job['interval']), extent=(*(math.floor(v) for v in job['bounds'][:2]), *(math.ceil(v) for v in job['bounds'][2:])), preview=False, copy_templates=False, templates=False,
                  models=None if job.get('models', True) else False, unet=None if job.get('models', True) and job.get('net', True) else False,
                  osm=job.get('osm', 'off'), symbol_file=f'/work/{job["symbols"]}' if job.get('symbols') else None)
    opt.terrain.form_lines = job.get('form_lines', True)
    opt.terrain.index_contours = job.get('index_contours', 'auto')
    _apply_overrides(opt, job.get('set'))
    if getattr(page, 'walk', None):
        forest.walk = _walk(page)
    run, answer = steps(inp, OUT, opt, log), None
    while True:
        try:
            what, *a = run.send(answer)
        except StopIteration:
            return str(OUT / f'{inp.name}_RouteLab.zip')
        answer = None
        if what == 'layers':
            answer = await _layers(page, a[1], a[2], log)
        elif what == 'net':
            answer = await _net(page, a[0], a[1], a[3], log)
        elif what == 'osm':
            log('  asking OpenStreetMap ...')
            text = await page.osm(osm.query(a[1]))
            if text:
                answer = DATA / 'osm_area.json'
                answer.write_text(text, encoding='utf-8')
