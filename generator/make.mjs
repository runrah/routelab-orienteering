// Worker: runs AutOmap (Python) with Pyodide. What the program needs from the page it asks for with {ask, id}; see automap/web.py.
import { loadPyodide } from './py/pyodide.mjs'
import { numbers } from './laz.mjs'

const here = f => new URL(f, import.meta.url).href
let py, ids = 0
const open = new Map()
const ask = (what, a, move) => new Promise((ok, no) => { const id = ++ids; open.set(id, { ok, no }); self.postMessage({ ask: what, id, a }, move || []) })
const say = text => self.postMessage({ log: text })

async function get(f, kind = 'arrayBuffer') {
  const r = await fetch(here(f))
  if (!r.ok) throw new Error(`${f} could not be loaded (${r.status}).`)
  return r[kind]()
}

/* The Python files come as one text file, {path: source}; the compiled parts as separate .wasm files. */
async function load() {
  const [list, src] = await Promise.all([get('./py/files.json', 'json'), get('./py/sources.json', 'json')])
  let done = 0
  const bin = await Promise.all(list.map(async f => { const b = f.file.endsWith('.json') ? numbers(await get('./py/' + f.file, 'json')) : new Uint8Array(await get('./py/' + f.file)); self.postMessage({ part: ++done / list.length }); return b }))
  const put = (FS, path, data) => { FS.mkdirTree(path.slice(0, path.lastIndexOf('/'))); FS.writeFile(path, data) }
  // Pyodide wants the standard library as a zip. It gets an empty one: the files are put in place just before Python starts.
  const empty = URL.createObjectURL(new Blob([new Uint8Array([0x50, 0x4b, 5, 6, ...new Array(18).fill(0)])]))
  py = await loadPyodide({
    indexURL: here('./py/'), stdLibURL: empty, stdout: say, stderr: say, env: { HOME: '/work', PYTHONPATH: '/lib/python3.14', PYTHONDONTWRITEBYTECODE: '1' },
    fsInit: async FS => { for (const [p, text] of Object.entries(src)) put(FS, p, text); list.forEach((f, i) => put(FS, f.path, bin[i])) },
  })
  URL.revokeObjectURL(empty)
}

const page = {
  log: say,
  ground: (x0, y1, res, nx, ny) => ask('ground', { x0, y1, res, nx, ny }),
  profile(dtm, x0, y1, res, nx, ny, vres, vnx, vny) { const b = bytes(dtm); return ask('profile', { dtm: b, x0, y1, res, nx, ny, vres, vnx, vny }, [b]) },
  osm: q => ask('osm', { q }),
  async net(n, channels) {
    const ahead = await ask('net', { n, channels })
    if (!ahead) return undefined
    const out = new Map()
    return {
      ahead,
      send(i, x) { const b = bytes(x), p = ask('tile', { x: b }, [b]); p.catch(() => {}); out.set(i, p) },
      async get(i) { const r = await out.get(i); out.delete(i); self.postMessage({ net: (i + 1) / n }); return r },
      close() { ask('netend', {}).catch(() => {}) },
    }
  },
  // the trained trees: adds the values of the leaves that each row of X ends in to `out`; the arrays are Python's own memory
  walk(X, num, left, right, feature, nanLeft, starts, out, nf, k) {
    const bufs = [X, num, left, right, feature, nanLeft, starts, out].map(p => p.getBuffer())
    const [x, v, l, r, f, nl, st, o] = bufs.map(b => b.data)
    const rows = x.length / nf
    for (let from = 0; from < rows; from += 400) {              // some rows at a time, so that they stay in the processor's cache
      const till = Math.min(rows, from + 400)
      for (let t = 0; t < st.length; t++) {
        const s = st[t], c = t % k
        for (let i = from, at = from * nf, to = from * k + c; i < till; i++, at += nf, to += k) {
          let n = s
          while (f[n] >= 0) { const q = x[at + f[n]]; n = s + (q <= v[n] || (q !== q && nl[n]) ? l[n] : r[n]) }
          o[to] += v[n]
        }
      }
    }
    for (const b of bufs) b.release()
  },
}
const bytes = p => { if (p.toJs) { const u = p.toJs(); return u.buffer.byteLength === u.byteLength ? u.buffer : u.slice().buffer } return p }

const ops = {
  start: load,
  async make({ job, files, symbols }) {
    const FS = py.FS
    for (const d of ['/work/in', '/work/out']) { py.runPython(`import shutil; shutil.rmtree(${JSON.stringify(d)}, ignore_errors=True)`); FS.mkdirTree(d) }
    for (const f of files) FS.writeFile('/work/in/' + f.name.replace(/[/\\]/g, '_'), new Uint8Array(await f.arrayBuffer()))
    if (symbols) { FS.writeFile('/work/symbols.ocd', new Uint8Array(await symbols.arrayBuffer())); job.symbols = 'symbols.ocd' }
    const make = py.runPython('import automap.web; automap.web.make')
    try { return FS.readFile(await make(page, JSON.stringify(job))).buffer }
    catch (e) { say(String(e.message || e)); throw new Error(String(e.message || e).trim().split('\n').pop().replace(/^[\w.]*(Error|Exit): /, '')) }
    finally { make.destroy() }
  },
}
self.onmessage = async e => {
  const m = e.data
  if (m.ans) { const p = open.get(m.ans); open.delete(m.ans); if (m.err) p.no(new Error(m.err)); else p.ok(m.r); return }
  try { const r = await ops[m.op](m); self.postMessage({ id: m.id, r }, r instanceof ArrayBuffer ? [r] : []) }
  catch (err) { self.postMessage({ id: m.id, err: String(err && err.message || err) }) }
}
