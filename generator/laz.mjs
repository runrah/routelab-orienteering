// Reads LAS and LAZ laser files piece by piece, straight from the file on the user's device.
// The decompression is laz-perf (Apache-2.0); the header, the chunk table and the sums are here.

const MAX = 0xFFFFFFFF;

/* The chunk table is itself packed with LASzip's arithmetic coder. This is that decoder, only as much as the table needs. */
class Model {
  constructor(n) {
    this.n = n; this.cnt = new Uint32Array(n).fill(1); this.dist = new Uint32Array(n + 1);
    this.total = 0; this.cycle = n; this.update();
    this.left = this.cycle = (n + 6) >>> 1;
  }
  update() {
    if ((this.total += this.cycle) > 32768) {
      this.total = 0;
      for (let i = 0; i < this.n; i++) this.total += (this.cnt[i] = (this.cnt[i] + 1) >>> 1);
    }
    const scale = Math.floor(2147483648 / this.total);
    let sum = 0;
    for (let i = 0; i < this.n; i++) { this.dist[i] = Math.floor(scale * sum / 65536); sum += this.cnt[i]; }
    this.cycle = Math.min((5 * this.cycle) >>> 2, (this.n + 6) << 3);
    this.left = this.cycle;
  }
}
class BitModel {
  constructor() { this.zero = 1; this.count = 2; this.p = 4096; this.cycle = this.left = 4; }
  update() {
    if ((this.count += this.cycle) > 8192) {
      this.count = (this.count + 1) >>> 1; this.zero = (this.zero + 1) >>> 1;
      if (this.zero === this.count) this.count++;
    }
    this.p = Math.floor(Math.floor(2147483648 / this.count) * this.zero / 262144);
    this.cycle = Math.min((5 * this.cycle) >>> 2, 64);
    this.left = this.cycle;
  }
}
class Decoder {
  constructor(u8) { this.b = u8; this.i = 4; this.len = MAX; this.v = ((u8[0] << 24) | (u8[1] << 16) | (u8[2] << 8) | u8[3]) >>> 0; }
  renorm() { do { this.v = ((this.v << 8) | (this.b[this.i++] || 0)) >>> 0; this.len = (this.len << 8) >>> 0; } while (this.len < 16777216); }
  bit(m) {
    const x = m.p * (this.len >>> 13), s = this.v >= x ? 1 : 0;
    if (s) { this.v -= x; this.len -= x; } else { this.len = x; m.zero++; }
    if (this.len < 16777216) this.renorm();
    if (--m.left === 0) m.update();
    return s;
  }
  symbol(m) {
    const l = this.len >>> 15;
    let s = 0;
    while (s + 1 < m.n && m.dist[s + 1] * l <= this.v) s++;
    const x = m.dist[s] * l, y = s + 1 < m.n ? m.dist[s + 1] * l : this.len;
    this.v -= x; this.len = y - x;
    if (this.len < 16777216) this.renorm();
    m.cnt[s]++;
    if (--m.left === 0) m.update();
    return s;
  }
  bits(n) {
    if (n > 19) { const lo = this.bits(16); return this.bits(n - 16) * 65536 + lo; }
    const l = this.len >>> n, s = Math.floor(this.v / l);
    this.v -= l * s; this.len = l;
    if (this.len < 16777216) this.renorm();
    return s;
  }
}
class Ints {
  constructor(d) { this.d = d; this.m = [new Model(33), new Model(33)]; this.c = [new BitModel()]; for (let k = 1; k < 32; k++) this.c.push(new Model(1 << Math.min(k, 8))); }
  next(pred, ctx) {
    const k = this.d.symbol(this.m[ctx]);
    let c;
    if (k === 0) c = this.d.bit(this.c[0]);
    else if (k === 32) c = -2147483648;
    else {
      c = this.d.symbol(this.c[k]);
      if (k > 8) c = c * 2 ** (k - 8) + this.d.bits(k - 8);
      c = c >= 2 ** (k - 1) ? c + 1 : c - (2 ** k - 1);
    }
    return (pred + c) >>> 0;
  }
}

const bytes = async (file, a, b) => new Uint8Array(await file.slice(a, Math.min(b, file.size)).arrayBuffer());

/** Header of a .las or .laz file and the list of pieces: [{at, size, n}]. */
export async function readHead(file) {
  const h = await bytes(file, 0, 375), v = new DataView(h.buffer);
  if (h.length < 227 || String.fromCharCode(...h.slice(0, 4)) !== 'LASF') throw new Error(`${file.name} is not a laser file (.las or .laz).`);
  const u8 = i => v.getUint8(i), u16 = i => v.getUint16(i, true), u32 = i => v.getUint32(i, true), f64 = i => v.getFloat64(i, true);
  const minor = u8(25), hsize = u16(94), start = u32(96), nvlr = u32(100), raw = u8(104);
  const head = {
    name: file.name, minor, start, laz: !!(raw & 128), fmt: raw & 63, len: u16(105),
    n: minor >= 4 && h.length >= 255 ? Number(v.getBigUint64(247, true)) || u32(107) : u32(107),
    scale: [f64(131), f64(139), f64(147)], offset: [f64(155), f64(163), f64(171)],
    bounds: [f64(187), f64(203), f64(179), f64(195)], z: [f64(211), f64(219)], epsg: null, pieces: [],
  };
  if (head.fmt > 10) throw new Error(`${file.name}: point format ${head.fmt} is not known.`);
  const vl = await bytes(file, hsize, start);
  const vv = new DataView(vl.buffer);
  let at = 0, chunk = 0, kind = 0;
  for (let i = 0; i < nvlr && at + 54 <= vl.length; i++) {
    const id = vv.getUint16(at + 18, true), size = vv.getUint16(at + 20, true), d = at + 54;
    const user = String.fromCharCode(...vl.slice(at + 2, at + 18)).replace(/\0.*$/s, '');
    if (id === 22204 && user.startsWith('laszip')) { kind = vv.getUint16(d, true); chunk = vv.getUint32(d + 12, true); }
    if (id === 34735) for (let k = d + 8; k + 8 <= d + size; k += 8) if (vv.getUint16(k, true) === 3072) head.epsg = vv.getUint16(k + 6, true);
    if (id === 2112) {
      const wkt = new TextDecoder().decode(vl.slice(d, d + size)).replace(/\0.*$/s, '');
      const proj = wkt.replace(/VERT_?CS\s*\[.*$/is, '');                 // the horizontal part comes first
      const ids = [...proj.matchAll(/(?:AUTHORITY\s*\[\s*"EPSG"\s*,\s*"?|ID\s*\[\s*"EPSG"\s*,\s*)(\d+)/gi)];
      if (ids.length) head.epsg = +ids[ids.length - 1][1];
    }
    at = d + size;
  }
  if (!head.laz) {
    for (let i = 0; i < head.n; i += 50000) { const n = Math.min(50000, head.n - i); head.pieces.push({ at: start + i * head.len, size: n * head.len, n }); }
    return head;
  }
  if (kind !== 2 && kind !== 3) throw new Error(`${file.name} is packed in an old way that RouteLab cannot read. Save it again as .laz with a newer program.`);
  const tp = new DataView((await bytes(file, start, start + 8)).buffer);
  let table = Number(tp.getBigInt64(0, true));
  if (table < 0) table = Number(new DataView((await bytes(file, file.size - 8, file.size)).buffer).getBigInt64(0, true));
  const t = await bytes(file, table, table + 4_000_000), tv = new DataView(t.buffer);
  const count = tv.getUint32(4, true), ints = new Ints(new Decoder(t.subarray(8)));
  let pos = start + 8, pn = 0, ps = 0, left = head.n;
  for (let i = 0; i < count; i++) {
    if (chunk === MAX) pn = ints.next(pn, 0);
    ps = ints.next(ps, 1);
    const n = chunk === MAX ? pn : Math.min(chunk, left);
    head.pieces.push({ at: pos, size: ps, n });
    pos += ps; left -= n;
  }
  if (left !== 0 || pos > file.size) throw new Error(`${file.name}: the file is damaged or not complete.`);
  return head;
}

/** Calls fn(memory, address, k) for each point of a piece; `lp` is the loaded laz-perf module. */
export async function eachPoint(lp, file, head, piece, fn) {
  const src = await bytes(file, piece.at, piece.at + piece.size);
  if (!head.laz) {
    const v = new DataView(src.buffer);
    for (let i = 0; i < piece.n; i++) fn(v, i * head.len);
    return;
  }
  const a = lp._malloc(src.length), p = lp._malloc(head.len);
  lp.HEAPU8.set(src, a);
  const d = new lp.ChunkDecoder();
  try {
    d.open(head.fmt, head.len, a);
    let v = new DataView(lp.HEAPU8.buffer);
    for (let i = 0; i < piece.n; i++) {
      d.getPoint(p);
      if (v.buffer !== lp.HEAPU8.buffer) v = new DataView(lp.HEAPU8.buffer);
      fn(v, p);
    }
  } finally { d.delete(); lp._free(a); lp._free(p); }
}

/** The numbers in one of the .json files that hold {what, bytes, base64} (see tools/pack_generator.py). */
export function numbers({ base64 }) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(base64)
  const s = atob(base64), u = new Uint8Array(s.length)
  for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i)
  return u
}
