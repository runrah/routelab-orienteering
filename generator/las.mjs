// Worker: reads pieces of laser files and adds their points up in rasters. Several of these run side by side.
// The sums are the ones of automap/lidar.py, build_layers(): same cells, same limits, same rounding.
import { eachPoint } from './laz.mjs'
import createLazPerf from './laz-perf.mjs'

let lp, files, S = null
const ready = createLazPerf({ locateFile: () => new URL('./laz-perf.wasm', import.meta.url).href }).then(m => { lp = m })
const fr = Math.fround

/* begin(kind, spec) makes the empty rasters and the function that adds one point; piece(f, i) adds a piece; end() hands the rasters over. */
const kinds = {
  // rough picture of the terrain, to choose an area in: lowest and highest point per cell
  look({ x0, y1, res, nx, ny }) {
    const lo = new Float32Array(nx * ny).fill(Infinity), hi = new Float32Array(nx * ny).fill(-Infinity)
    return { out: { lo, hi }, add(x, y, z, cl) {
      const c = Math.floor((x - x0) / res), r = Math.floor((y1 - y) / res)
      if (c < 0 || c >= nx || r < 0 || r >= ny || cl === 7 || cl === 18) return
      const k = r * nx + c
      if (z > hi[k]) hi[k] = z
      if ((cl === 2 || cl === 9) && z < lo[k]) lo[k] = z
    } }
  },
  ground({ x0, y1, res, nx, ny }) {
    const n = nx * ny, zsum = new Float64Array(n), isum = new Float64Array(n), zcnt = new Uint32Array(n), anyc = new Uint8Array(n)
    const o = { zsum, zcnt, anyc, isum, n: 0 }
    return { out: o, add(x, y, z, cl, rn, it) {
      const c = Math.floor((x - x0) / res), r = Math.floor((y1 - y) / res)
      if (c < 0 || c >= nx || r < 0 || r >= ny) return false
      const k = r * nx + c
      o.n++; anyc[k] = 1
      if (cl === 2) { zsum[k] += fr(z); zcnt[k]++; isum[k] += it }
      return true
    } }
  },
  profile({ dtm, x0, y1, res, nx, ny, vres, vnx, vny }) {
    const g = new Float32Array(dtm), n = vnx * vny, U = m => new Uint32Array(m * n)
    const counts = U(5), b4 = U(4), bld = U(1), wat = U(1), fc = U(1), fh = U(1), chm = new Float32Array(n), call = new Float32Array(n)
    return { out: { counts, chm, bld, wat, fc, fh, b4, call }, add(x, y, z, cl, rn) {
      const c = Math.floor((x - x0) / res), r = Math.floor((y1 - y) / res)
      if (c < 0 || c >= nx || r < 0 || r >= ny) return
      const h = fr(fr(z) - g[r * nx + c])
      const vc = Math.min(vnx - 1, Math.max(0, Math.floor((x - x0) / vres))), vr = Math.min(vny - 1, Math.max(0, Math.floor((y1 - y) / vres)))
      const k = vr * vnx + vc
      if (cl === 6) bld[k]++
      if (cl === 9) wat[k]++
      if (h > -1 && h < 60 && (cl === 2 || cl === 3 || cl === 4 || cl === 5 || (cl === 1 && h < 5))) {
        const b = cl === 2 || h < 0.3 ? 0 : h < 1 ? 1 : h < 2.5 ? 2 : h < 5 ? 3 : 4
        counts[b * n + k]++
        if (cl > 2 && h > chm[k]) chm[k] = h
        if (rn === 1) { fc[k]++; if (h > 3) fh[k]++ }
      }
      if (cl !== 7 && cl !== 18 && h > -2 && h < 80) {
        b4[(h < 0.5 ? 0 : h < 2 ? 1 : h < 5 ? 2 : 3) * n + k]++
        if (h > call[k]) call[k] = h
      }
    } }
  },
}

const ops = {
  files(m) { files = m.files },
  begin(m) { S = kinds[m.kind](m.spec); S.kind = m.kind },
  async piece(m) {
    const { file, head } = files[m.f], [sx, sy, sz] = head.scale, [ox, oy, oz] = head.offset, neu = head.fmt >= 6, p = head.pieces[m.i]
    let hit = 0, a = Infinity, b = Infinity, c = -Infinity, d = -Infinity
    await eachPoint(lp, file, head, p, (v, at) => {
      const X = v.getInt32(at, true), Y = v.getInt32(at + 4, true), x = X * sx + ox, y = Y * sy + oy
      if (x < a) a = x; if (x > c) c = x; if (y < b) b = y; if (y > d) d = y
      const cl = neu ? v.getUint8(at + 16) : v.getUint8(at + 15) & 31, rn = v.getUint8(at + 14) & (neu ? 15 : 7)
      if (S.add(x, y, v.getInt32(at + 8, true) * sz + oz, cl, rn, v.getUint16(at + 12, true))) hit++
    })
    return { box: [a, b, c, d], hit, points: p.n }
  },
  end() { const o = S.out; S = null; return o },
}

let turn = ready                                              // one thing at a time, in the order asked for
self.onmessage = e => {
  const m = e.data
  turn = turn.then(async () => {
    try {
      const r = await ops[m.op](m)
      const move = r && m.op === 'end' ? Object.values(r).filter(v => ArrayBuffer.isView(v)).map(v => v.buffer) : []
      self.postMessage({ id: m.id, r }, move)
    } catch (err) { self.postMessage({ id: m.id, err: String(err && err.message || err) }) }
  }, err => self.postMessage({ id: m.id, err: 'The reader for laser files could not start: ' + (err && err.message || err) }))
}
