"""Minimal OCAD (.ocd) reader/writer for file format versions 9-12.

Only what AutOmap needs: header, symbols (kept as raw blobs + a few parsed
fields), parameter strings (colours, templates, georeferencing) and objects.
Structure layouts follow the documentation of the OCAD file format and the
OpenOrienteering Mapper implementation.
"""
from __future__ import annotations
import struct
from dataclasses import dataclass, field

import numpy as np

# object / symbol types
T_POINT, T_LINE, T_AREA, T_TEXT, T_LINETEXT, T_RECT = 1, 2, 3, 4, 6, 7

# coordinate flags
X_CTL1, X_CTL2, X_LEFT = 1, 2, 4
Y_CORNER, Y_HOLE, Y_RIGHT, Y_DASH = 1, 2, 4, 8


@dataclass
class Symbol:
    number: int            # e.g. 101000 for 101.000
    type: int
    status: int
    description: str
    colors: list
    raw: bytes             # complete symbol record, written back verbatim
    info: dict = field(default_factory=dict)

    @property
    def code(self) -> str:
        return f"{self.number // 1000}.{self.number % 1000:03d}"


@dataclass
class Obj:
    symbol: int
    type: int
    coords: np.ndarray     # (n,2) int32 in 0.01 mm paper units (flags stripped)
    xflags: np.ndarray     # (n,) uint8
    yflags: np.ndarray     # (n,) uint8
    angle: int = 0         # 0.1 degrees
    text: str = ""
    status: int = 1
    feat: object = None    # the map feature it was made from (not written)


@dataclass
class OcdFile:
    version: int = 12
    subversion: int = 0
    subsub: int = 0
    symbols: list = field(default_factory=list)
    strings: list = field(default_factory=list)   # (type, obj_index, str)
    objects: list = field(default_factory=list)

    # ---- convenience -------------------------------------------------
    def symbol_by_number(self):
        return {s.number: s for s in self.symbols}

    def strings_of(self, typ):
        return [s for (t, _, s) in self.strings if t == typ]

    def scale_par(self):
        """Parsed georeferencing/scale parameter string (type 1039)."""
        for s in self.strings_of(1039):
            return parse_par(s)[1]
        return {}

    def colors(self):
        """List of dicts: number, name, cmyk (0-100), in drawing order
        (first = top)."""
        out = []
        for s in self.strings_of(9):
            name, p = parse_par(s)
            out.append(dict(name=name, number=int(p.get('n', 0)),
                            c=float(p.get('c', 0)), m=float(p.get('m', 0)),
                            y=float(p.get('y', 0)), k=float(p.get('k', 0)),
                            o=p.get('o', '0'), t=float(p.get('t', 100))))
        return out


def parse_par(s: str):
    """'first\\tkValue\\tkValue' -> (first, {k: value}) (last wins)."""
    parts = s.split('\t')
    d = {}
    for p in parts[1:]:
        if p:
            d[p[0]] = p[1:]
    return parts[0], d


def parse_par_list(s: str):
    parts = s.split('\t')
    return parts[0], [(p[0], p[1:]) for p in parts[1:] if p]


# ----------------------------------------------------------------------
# reading
# ----------------------------------------------------------------------
def _base_layout(version):
    """offsets inside a symbol record"""
    if version >= 11:
        return dict(desc=(56, 128, 'utf16'), icon=184, end=184 + 484 + 128)
    return dict(desc=(56, 32, 'pascal'), icon=88, end=88 + 484)


def _parse_elements(raw, p, dsize):
    """Point-symbol elements; dsize is given in units of 8 bytes."""
    els = []
    endp = min(p + dsize * 8, len(raw))
    while p + 16 <= endp:
        et, ef, ec, lw, diam, nc = struct.unpack_from('<HHHhhH', raw, p)
        if p + 16 + nc * 8 > len(raw):
            break
        r = np.frombuffer(raw, '<i4', nc * 2, p + 16).reshape(-1, 2)
        els.append(dict(type=et, flags=ef, color=ec, line_width=lw, diameter=diam,
                        pts=r >> 8, xf=r[:, 0] & 0xff, yf=r[:, 1] & 0xff))
        p += 16 + nc * 8
    return els


def _parse_symbol(raw: bytes, version: int) -> Symbol:
    size, number, typ, flags, selected, status = struct.unpack_from('<IiBBBB', raw, 0)
    ncol = struct.unpack_from('<h', raw, 26)[0]
    cols = list(struct.unpack_from('<14H', raw, 28))[:max(ncol, 0)]
    lay = _base_layout(version)
    o, n, kind = lay['desc']
    if kind == 'utf16':
        desc = raw[o:o + n].decode('utf-16-le', 'replace').split('\0')[0]
    else:
        ln = raw[o]
        desc = raw[o + 1:o + 1 + min(ln, 31)].decode('cp1252', 'replace')
    info = {}
    e = lay['end']
    try:
        if typ == T_LINE:
            v = struct.unpack_from('<3H10h5H5h3H2H1H1H1h1H5H', raw, e)
            info = dict(color=v[0], width=v[1], style=v[2], main_length=v[5], end_length=v[6],
                        main_gap=v[7], sec_gap=v[8], end_gap=v[9], min_sym=v[10],
                        num_prim=v[11], prim_dist=v[12],
                        double_mode=v[13], double_flags=v[14], double_color=v[15],
                        double_left_color=v[16], double_right_color=v[17],
                        double_width=v[18], double_left_width=v[19], double_right_width=v[20],
                        double_length=v[21], double_gap=v[22],
                        framing_color=v[29], framing_width=v[30],
                        data_sizes=v[32:37])
            info['primary'] = _parse_elements(raw, e + 76, v[32])
        elif typ == T_AREA:
            v = struct.unpack_from('<IHHHHHhhBBBBHHh', raw, e)
            info = dict(border=v[0], fill_color=v[1], hatch_mode=v[2], hatch_color=v[3],
                        hatch_width=v[4], hatch_dist=v[5], hatch_angle1=v[6], hatch_angle2=v[7],
                        fill_on=v[8], border_on=v[9], structure_mode=v[10],
                        structure_width=v[12], structure_height=v[13], structure_angle=v[14])
            p = e + 26 + (4 if version >= 12 else 0)
            dsize = struct.unpack_from('<H', raw, p + 2)[0]
            info['elements'] = _parse_elements(raw, p + 4, dsize)
        elif typ == T_POINT:
            dsize = struct.unpack_from('<H', raw, e)[0]
            info = dict(elements=_parse_elements(raw, e + 4, dsize))
    except (struct.error, ValueError):
        pass
    return Symbol(number, typ, status, desc, cols, bytes(raw), info)


def read(path) -> OcdFile:
    d = open(path, 'rb').read()
    mark, ftype, fstatus, version, sub, subsub = struct.unpack_from('<HBBHBB', d, 0)
    if mark != 0x0cad:
        raise ValueError('not an OCD file')
    if version < 9:
        raise ValueError(f'OCD version {version} not supported (need 9-12/2018)')
    first_sym, first_obj = struct.unpack_from('<II', d, 8)
    first_str = struct.unpack_from('<I', d, 32)[0]
    f = OcdFile(version, sub, subsub)
    # symbols
    blk = first_sym
    while blk:
        nxt = struct.unpack_from('<I', d, blk)[0]
        for pos in struct.unpack_from('<256I', d, blk + 4):
            if pos:
                size = struct.unpack_from('<I', d, pos)[0]
                f.symbols.append(_parse_symbol(d[pos:pos + size], version))
        blk = nxt
    # strings
    blk = first_str
    enc = 'utf-8' if version >= 11 else 'cp1252'
    while blk:
        nxt = struct.unpack_from('<I', d, blk)[0]
        for i in range(256):
            pos, size, typ, oi = struct.unpack_from('<IIiI', d, blk + 4 + 16 * i)
            if pos and typ > 0:
                s = d[pos:pos + size].split(b'\0')[0].decode(enc, 'replace')
                f.strings.append((typ, oi, s))
        blk = nxt
    # objects
    blk = first_obj
    while blk:
        nxt = struct.unpack_from('<I', d, blk)[0]
        for i in range(256):
            e = blk + 4 + 40 * i
            pos, size, sym, typ, _enc, status = struct.unpack_from('<IIiBBB', d, e + 16)
            if not pos or status not in (1, 2):
                continue
            if version >= 12:
                (osym, otyp, _c, angle) = struct.unpack_from('<iBBh', d, pos)
                nitems, ntext = struct.unpack_from('<IH', d, pos + 44)
                cpos = pos + 56
            else:
                (osym, otyp, _c, angle, nitems, ntext) = struct.unpack_from('<iBBhIH', d, pos)
                cpos = pos + 40
            raw = np.frombuffer(d, '<i4', nitems * 2, cpos).reshape(-1, 2)
            text = ''
            if ntext:
                tb = d[cpos + nitems * 8: cpos + nitems * 8 + ntext * 8]
                text = tb.decode('utf-16-le', 'replace').split('\0')[0]
            f.objects.append(Obj(osym, otyp, raw >> 8, (raw[:, 0] & 0xff).astype(np.uint8),
                                 (raw[:, 1] & 0xff).astype(np.uint8), angle, text, status))
        blk = nxt
    return f


# ----------------------------------------------------------------------
# writing (version 12 layout, identical to what Mapper/OCAD produce)
# ----------------------------------------------------------------------
def _pad8(buf: bytearray):
    buf.extend(b'\0' * ((-len(buf)) % 8))


class _Index:
    """Chained index blocks of 256 entries."""

    def __init__(self, buf, first_pos, entry_size):
        self.buf, self.block, self.n, self.es = buf, first_pos, 0, entry_size

    def insert(self, data: bytes, make_entry):
        buf = self.buf
        if self.n == 256:
            _pad8(buf)
            new = len(buf)
            struct.pack_into('<I', buf, self.block, new)
            buf.extend(b'\0' * (4 + 256 * self.es))
            self.block, self.n = new, 0
        _pad8(buf)
        pos = len(buf)
        buf.extend(data)
        _pad8(buf)
        e = make_entry(pos)
        assert len(e) == self.es
        o = self.block + 4 + self.n * self.es
        buf[o:o + self.es] = e
        self.n += 1


def encode_coords(coords, xflags=None, yflags=None) -> bytes:
    c = np.asarray(coords, np.int64).reshape(-1, 2)
    out = np.empty(c.shape, '<i4')
    xf = 0 if xflags is None else np.asarray(xflags, np.int64)
    yf = 0 if yflags is None else np.asarray(yflags, np.int64)
    out[:, 0] = ((c[:, 0] << 8) | xf).astype(np.int64).astype('<i4')
    out[:, 1] = ((c[:, 1] << 8) | yf).astype(np.int64).astype('<i4')
    return out.tobytes()


def write(f: OcdFile, path):
    """Write an OCD version 12 file."""
    if not (11 <= f.version <= 12 or f.version == 2018):
        # symbol records are version specific and copied verbatim
        raise ValueError('symbol set must come from an OCD 11/12 file')
    buf = bytearray(60)
    struct.pack_into('<HBBHBB', buf, 0, 0x0cad, 0, 0, 12, 0, 0)
    str_blk = len(buf); buf.extend(b'\0' * (4 + 256 * 16)); buf.extend(b'\0' * 4)
    sym_blk = len(buf); buf.extend(b'\0' * (4 + 256 * 4)); buf.extend(b'\0' * 4)
    obj_blk = len(buf); buf.extend(b'\0' * (4 + 256 * 40)); _pad8(buf)
    struct.pack_into('<II', buf, 8, sym_blk, obj_blk)
    struct.pack_into('<I', buf, 32, str_blk)

    si = _Index(buf, str_blk, 16)
    for typ, oi, s in f.strings:
        data = s.encode('utf-8') + b'\0'
        si.insert(data, lambda pos, n=len(data), t=typ, o=oi: struct.pack('<IIiI', pos, n, t, o))

    yi = _Index(buf, sym_blk, 4)
    for s in f.symbols:
        yi.insert(s.raw, lambda pos: struct.pack('<I', pos))

    main_color = {s.number: (s.colors[0] if s.colors else 0) for s in f.symbols}
    extent = {s.number: max(0, struct.unpack_from('<i', s.raw, 16)[0]) for s in f.symbols}
    oi = _Index(buf, obj_blk, 40)
    for o in f.objects:
        c = np.asarray(o.coords, np.int64).reshape(-1, 2)
        n = len(c)
        if n == 0:
            continue
        hdr = struct.pack('<iBBhiHHIIQIQIHHHBB', o.symbol, o.type, 0, int(o.angle), 0, 0, 0, 0, 0, 0, 0, 0,
                          n, 0, 0, 0, 0, 0)
        assert len(hdr) == 56
        data = hdr + encode_coords(c, o.xflags, o.yflags)
        ex = extent.get(o.symbol, 0)
        mn, mx = c.min(0) - ex, c.max(0) + ex
        bb = struct.pack('<4i', int(mn[0]) << 8, int(mn[1]) << 8, int(mx[0]) << 8, int(mx[1]) << 8)
        oi.insert(data, lambda pos, bb=bb, sz=len(data), o=o: bb + struct.pack(
            '<IIiBBBBHHHBB', pos, sz, o.symbol, o.type, 0, o.status, 0,
            main_color.get(o.symbol, 0), 0, 0, 0, 0))
    with open(path, 'wb') as fh:
        fh.write(buf)


# ----------------------------------------------------------------------
# helpers to build files
# ----------------------------------------------------------------------
def clean_symbol_set(src: OcdFile, keep=lambda s: 101000 <= s.number <= 799999,
                     drop_desc=()) -> OcdFile:
    """Return a new OcdFile holding only symbols selected by `keep` and the
    colours they use (no objects, no templates)."""
    out = OcdFile(12)
    out.symbols = []
    for s in src.symbols:
        if keep(s):
            raw = bytearray(s.raw)
            raw[10] = 0          # not selected
            raw[11] = 0          # status: normal (not hidden / protected)
            out.symbols.append(_parse_symbol(bytes(raw), src.version))
    used = set()
    for s in out.symbols:
        used |= set(s.colors)
    for typ, oi, s in src.strings:
        if typ == 9:
            _, p = parse_par(s)
            if int(p.get('n', -1)) in used:
                out.strings.append((typ, oi, s))
        elif typ == 10:
            out.strings.append((typ, oi, s))
    return out


def template_string(filename, center_mm, mm_per_px, angle_deg=0.0, visible=True, dim=0):
    """Parameter string (type 8) for a background image.
    center_mm: paper position of the image centre; mm_per_px: (u, v)."""
    return (f"{filename}\ts{1 if visible else 0}\tr1\tu{mm_per_px[0]:.10f}\tv{mm_per_px[1]:.10f}"
            f"\tx{center_mm[0]:.6f}\ty{center_mm[1]:.6f}\ta{angle_deg:.8f}\tb{angle_deg:.8f}\td{dim}")


def scale_string(scale, x0, y0, grid_id=2032, angle=0.0, grid_m=250.0):
    return (f"\tm{scale:g}\tg{grid_m * 1000.0 / scale:.4f}\tr1\tx{x0:.0f}\ty{y0:.0f}"
            f"\ta{angle:.8f}\td{grid_m:.6f}\ti{grid_id}\tb0.00\tc0.00")


def view_string(x_mm=0.0, y_mm=0.0, zoom=1.0):
    return f"\tx{x_mm:.6g}\ty{y_mm:.6g}\tz{zoom:.6g}\tv0\tm50\tt50\tb50\tc50\th0\td0\tk0"
