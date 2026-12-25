// Makes an orienteering map from laser files, inside the browser. Used by the Map tab.
//   const g = new Generator(); const heads = await g.addClouds(files); await g.look(...); const zip = await g.make(job, {...})
import { readHead, numbers } from './laz.mjs'

const url = f => new URL(f, import.meta.url)
const CORES = Math.max(1, Math.min(6, (navigator.hardwareConcurrency || 4) - 1))

class Worker1 {                                               // a worker that answers {op, id} with {id, r} or {id, err}
  constructor(file, other) {
    this.w = new Worker(url(file), { type: 'module' }); this.n = 0; this.open = new Map(); this.other = other
    this.w.onmessage = e => {
      const p = this.open.get(e.data.id)
      if (!p || e.data.ask) return this.other && this.other(e.data)
      this.open.delete(e.data.id); e.data.err ? p.no(new Error(e.data.err)) : p.ok(e.data.r)
    }
    this.w.onerror = e => { this.fail(e.message || `${file} could not be loaded.`) }
  }
  fail(text) { this.dead = text; for (const p of this.open.values()) p.no(new Error(text)); this.open.clear() }
  call(op, a = {}, move = []) {
    if (this.dead) return Promise.reject(new Error(this.dead))
    return new Promise((ok, no) => { const id = ++this.n; this.open.set(id, { ok, no }); this.w.postMessage({ op, id, ...a }, move) })
  }
  stop() { this.w.terminate(); this.fail('Stopped.') }
}

const meet = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]

export class Generator {
  constructor() { this.clouds = []; this.readers = []; this.nets = []; this.maker = null }

  /** Adds laser files; returns what is wrong with the ones that cannot be used. */
  async addClouds(files) {
    const bad = []
    for (const file of files) {
      if (this.clouds.some(c => c.file.name === file.name && c.file.size === file.size)) continue
      try {
        const head = await readHead(file)
        const [x0, y0, x1, y1] = head.bounds
        if (!(x0 > 10000 && x1 < 2e6 && y0 > 1000 && x1 > x0 && y1 > y0)) throw new Error(`${file.name}: the places in the file are not in metres (UTM).`)
        this.clouds.push({ file, head })
      } catch (e) { bad.push(e.message) }
    }
    return bad
  }
  removeCloud(i) { this.clouds.splice(i, 1) }

  /** Sends the pieces of the laser files that touch `box` through the readers and adds the rasters up. */
  async scan(kind, spec, box, { pick, progress, workers = CORES } = {}) {
    while (this.readers.length < workers) this.readers.push(new Worker1('./las.mjs'))
    const rs = this.readers.slice(0, workers), files = this.clouds.map(c => ({ file: c.file, head: c.head }))
    await Promise.all(rs.map(r => r.call('files', { files })))
    await Promise.all(rs.map(r => r.call('begin', { kind, spec })))
    const jobs = []
    this.clouds.forEach((c, f) => { if (meet(c.head.bounds, box)) c.head.pieces.forEach((p, i) => { if ((!p.box || meet(p.box, box)) && (!pick || pick(p, i, f))) jobs.push({ f, i }) }) })
    let next = 0, done = 0
    const total = jobs.reduce((s, j) => s + this.clouds[j.f].head.pieces[j.i].n, 0)
    await Promise.all(rs.map(async r => {
      while (next < jobs.length) {
        const j = jobs[next++], p = this.clouds[j.f].head.pieces[j.i], a = await r.call('piece', j)
        p.box = [a.box[0] - .01, a.box[1] - .01, a.box[2] + .01, a.box[3] + .01]
        done += p.n
        if (progress) progress(done / total, done, total)
      }
    }))
    const sum = await rs[0].call('end')
    for (const r of rs.slice(1)) {
      const o = await r.call('end')
      for (const k in sum) {
        const A = sum[k], B = o[k]
        if (typeof A === 'number') sum[k] += B
        else if (k === 'lo') for (let i = 0; i < A.length; i++) { if (B[i] < A[i]) A[i] = B[i] }
        else if (k === 'hi' || k === 'chm' || k === 'call' || k === 'anyc') for (let i = 0; i < A.length; i++) { if (B[i] > A[i]) A[i] = B[i] }
        else for (let i = 0; i < A.length; i++) A[i] += B[i]
      }
    }
    return sum
  }

  /** A rough height picture of all laser files: {x0, y1, res, nx, ny, lo, hi}. Reads only some of the pieces. */
  async look(progress, res = 4, share = 4) {
    const b = this.clouds.map(c => c.head.bounds), box = [0, 1, 2, 3].map(k => Math[k < 2 ? 'min' : 'max'](...b.map(q => q[k])))
    const x0 = Math.floor(box[0] / res) * res, y1 = Math.ceil(box[3] / res) * res
    const spec = { x0, y1, res, nx: Math.ceil((box[2] - x0) / res), ny: Math.ceil((y1 - box[1]) / res) }
    return { ...spec, ...await this.scan('look', spec, box, { pick: (p, i) => i % share === 0, progress }) }
  }

  async startNet(channels) {
    const model = await fetch(url('./models/network.json')).then(r => { if (!r.ok) throw new Error('The neural network could not be loaded.'); return r.json() }).then(numbers)
    const start = async gpu => { const w = new Worker1('./net.mjs'); try { await w.call('start', { model, gpu }); return w } catch (e) { w.stop(); throw e } }
    const cpu = await start(false)
    // The graphics card is used only if it gives the same answer as the processor on a test square.
    try {
      const x = new Float32Array(channels * 512 * 512)
      for (let i = 0; i < x.length; i++) x[i] = Math.sin(i * .37) * Math.sin(i / 512 * .11)
      const g = await start(true)
      const [a, b] = await Promise.all([cpu.call('run', { x: x.slice().buffer }), g.call('run', { x: x.slice().buffer })])
      let worst = 0
      for (let i = 0; i < a.length; i++) { const d = Math.abs(a[i] - b[i]); if (!(d <= worst)) worst = d }
      if (worst < .02) { cpu.stop(); this.nets = [g]; this.netOn = 'graphics card'; return 2 }
      g.stop()
    } catch (e) { /* no graphics card for the page: the processor does it */ }
    this.nets = [cpu]
    while (this.nets.length < Math.min(4, CORES)) this.nets.push(await start(false))
    this.netOn = 'processor'
    return this.nets.length + 1
  }
  endNet() { for (const n of this.nets) n.stop(); this.nets = [] }

  async startMaker(on) {
    if (this.maker) return
    const m = new Worker1('./make.mjs', d => this.heard(d))
    this.maker = m; this.on = on
    try { await m.call('start') } catch (e) { m.stop(); this.maker = null; throw e }
  }
  heard(d) {
    const on = this.on || {}
    if (d.log !== undefined) return on.log && on.log(d.log)
    if (d.part !== undefined) return on.step && on.step('load', d.part)
    if (d.net !== undefined) return on.step && on.step('net', d.net)
    if (d.ask) {
      const m = this.maker
      this.answer(d.ask, d.a).then(r => m.w.postMessage({ ans: d.id, r }, r && r.buffer ? [r.buffer] : r && r.zsum ? Object.values(r).filter(ArrayBuffer.isView).map(v => v.buffer) : []),
        e => m.w.postMessage({ ans: d.id, err: e.message }))
    }
  }
  async answer(what, a) {
    const on = this.on || {}
    if (what === 'ground' || what === 'profile') {
      const box = [a.x0, a.y1 - a.ny * a.res, a.x0 + a.nx * a.res, a.y1]
      const few = Math.max(1, Math.min(CORES, Math.floor(1.2e9 / (a.nx * a.ny * 24))))        // large areas: fewer readers, less memory
      const sums = await this.scan(what, a, box, { workers: few, progress: f => on.step && on.step(what, f) })
      if (what === 'profile') { for (const w of this.readers) w.stop(); this.readers = [] }                  // the points are done: give the memory back
      return sums
    }
    if (what === 'net') return this.startNet(a.channels).catch(e => { on.log && on.log('  ' + e.message); return 0 })
    if (what === 'tile') { const w = this.nets[this.turn = ((this.turn || 0) + 1) % this.nets.length]; return w.call('run', { x: a.x }, [a.x]) }
    if (what === 'netend') return this.endNet()
    if (what === 'osm') return on.osm ? on.osm(a.q) : null
  }

  /** job: see automap/web.py. files: the other input files. Returns the .zip for RouteLab as an ArrayBuffer. */
  async make(job, files, symbols, on) {
    this.on = on
    await this.startMaker(on)
    job = { ...job, clouds: this.clouds.filter(c => meet(c.head.bounds, job.bounds)).map(c => ({ name: c.head.name, bounds: c.head.bounds, epsg: c.head.epsg })) }
    return this.maker.call('make', { job, files, symbols })
  }
  /** Stops everything; the laser files stay chosen. */
  stop() { for (const w of [...this.readers, ...this.nets, this.maker]) if (w) w.stop(); this.readers = []; this.nets = []; this.maker = null }
}
