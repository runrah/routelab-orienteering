"""Builds the IOF symbol sets of RouteLab: ISOM 2017-2, ISSprOM 2019-2, ISMTBOM 2022 and ISSkiOM 2019.

Usage: make_symbol_sets.py "<folder with OpenOrienteering Mapper's symbol sets>" out.txt
The start is the symbol sets of OpenOrienteering Mapper (GPL-3.0-or-later). Symbols the IOF has added or changed since then are
made here from the sizes in the specifications. Course symbols (7xx, 799, 809, 814, 841) are left out: they belong to the Courses tab.
The result is one line of text: JSON -> gzip -> base64. JSON: {set: {name, idx: [[id, code, name, type, turns]], x: symbols and colours}}.
"""
import base64, gzip, json, math, re, sys
from xml.etree import ElementTree as E
NS = '{http://openorienteering.org/apps/mapper/xml/v2}'
src, out = sys.argv[1], sys.argv[2]
FILES = {'isom': '15000/ISOM 2017-2_15000.omap', 'issprom': '4000/ISSprOM 2019_4000.omap', 'isskiom': '15000/ISSkiOM 2019_15000.omap'}
NAMES = {'isom': 'ISOM 2017-2', 'issprom': 'ISSprOM 2019-2', 'ismtbom': 'ISMTBOM 2022', 'isskiom': 'ISSkiOM 2019'}
DROP = re.compile(r'from ISOM ?2000|from ISSOM|first edition|Logo|Simple')
R = lambda v: str(int(round(v)))


class Set:
    def __init__(s, path):
        t = open(f'{src}/{path}', encoding='utf8').read()
        root = E.fromstring(re.sub(r' xmlns="[^"]*"', '', t))
        cs, s.cols = list(root.find('colors')), []
        for i, c in enumerate(cs):  # sp: which printing inks the colour is made of; ko: it covers what lies below it
            sp = c.find('spotcolors')
            mix = [(sp.find('namedcolor').text, 1.0)] if sp.find('namedcolor') is not None else [(cs[int(q.get('spotcolor'))].find('.//namedcolor').text, float(q.get('factor'))) for q in sp.findall('component')]
            s.cols.append(dict(name=c.get('name'), k=[float(c.get(q)) for q in 'cmyk'], id=i, sp=','.join(f'{n}:{f:g}' for n, f in mix), ko=sp.get('knockout') == 'true'))
        s.sym = {int(q.get('id')): q for q in root.find('.//symbols')}
        for i, q in s.sym.items():
            q.set('name', ' '.join(q.get('name').split()))

    def col(s, name):
        return next(c['id'] for c in s.cols if c['name'] == name)

    def addcol(s, name, k, before, sp):
        i = max(c['id'] for c in s.cols) + 1
        s.cols.insert(next(n for n, c in enumerate(s.cols) if c['name'] == before), dict(name=name, k=k, id=i, sp=sp, ko=True))
        return i

    def code(s, c, t=None):
        return next(q for q in s.sym.values() if q.get('code') == c and (t is None or q.get('type') == str(t)))

    def add(s, xml, code, name):
        q = E.fromstring(xml) if isinstance(xml, str) else E.fromstring(E.tostring(xml))
        i = max(s.sym) + 1
        q.set('id', str(i)); q.set('code', code); q.set('name', name); q.attrib.pop('is_hidden', None)
        s.sym[i] = q
        return q

    def drop(s, *codes):
        for i, q in list(s.sym.items()):
            if q.get('code') in codes:
                del s.sym[i]


# ---- pieces ----
def line(col, w, dash=0, gap=0, extra='', inner='', cap=0):
    return (f'<symbol type="2" code=""><line_symbol color="{col}" line_width="{R(w)}" join_style="1" cap_style="{cap}" '
            + (f'dashed="true" dash_length="{R(dash)}" break_length="{R(gap)}" dashes_in_group="1" ' if dash else '')
            + f'{extra}>{inner}</line_symbol></symbol>')


def area(col, pat=''):
    return f'<symbol type="4" code=""><area_symbol inner_color="{col}" patterns="{pat.count("<pattern ")}">{pat}</area_symbol></symbol>'


def dots(col, dia, dist, deg=45):
    return (f'<pattern type="2" angle="{math.radians(deg):.6f}" line_spacing="{R(dist)}" line_offset="0" offset_along_line="0" point_distance="{R(dist)}">'
            f'<symbol type="1" code=""><point_symbol inner_radius="{R(dia / 2)}" inner_color="{col}" outer_width="0" outer_color="-1" elements="0"/></symbol></pattern>')


def stripes(col, w, dist, deg=45):
    return f'<pattern type="1" angle="{math.radians(deg):.6f}" line_spacing="{R(dist)}" line_offset="0" offset_along_line="0" color="{col}" line_width="{R(w)}"/>'


def blob(col, r, h):  # a half round bulge on one side of a line (y down is the right hand side)
    k = .55 * r
    P = [(-r, 0, 0), (r, 0, 0), (r, h - r, 1), (r, h - r + k, 0), (k, h, 0), (0, h, 1), (-k, h, 0), (-r, h - r + k, 0), (-r, h - r, 0), (-r, 0, 18)]
    c = ''.join(f'{R(x)} {R(y)}{" " + str(f) if f else ""};' for x, y, f in P)
    return ('<mid_symbol><symbol type="1" code=""><point_symbol rotatable="true" inner_radius="1000" inner_color="-1" outer_width="0" outer_color="-1" elements="1"><element>'
            f'<symbol type="4" code=""><area_symbol inner_color="{col}" patterns="0"/></symbol><object type="1"><coords count="{len(P)}">{c}</coords></object></element></point_symbol></symbol></mid_symbol>')


def every(seg, end):
    return f'segment_length="{R(seg)}" end_length="{R(end)}" show_at_least_one_symbol="true" mid_symbols_per_spot="1" mid_symbol_distance="0"'


def bar(col, l, w):
    return (f'<symbol type="1" code=""><point_symbol rotatable="true" inner_radius="1000" inner_color="-1" outer_width="0" outer_color="-1" elements="1"><element>{line(col, w)}'
            f'<object type="1"><coords count="2">{R(-l / 2)} 0;{R(l / 2)} 0;</coords></object></element></point_symbol></symbol>')


def recol(q, m):  # another colour in a whole symbol
    for e in q.iter():
        for a in ('color', 'inner_color', 'outer_color'):
            if e.get(a) is not None and int(e.get(a)) in m:
                e.set(a, str(m[int(e.get(a))]))
    return q


S = {k: Set(f) for k, f in FILES.items()}
# ---- forest: ISOM 2017-2 ----
s = S['isom']; bk, br = s.col('Black 100%'), s.col('Brown 100%')
s.code('513').set('name', 'Wall'); s.code('513').set('code', '513.1')
s.add(line(br, 180, extra=every(1000, 800), inner=blob(br, 220, 300)), '105.2', 'Retaining earth wall')
s.add(line(bk, 140, extra=every(1000, 800), inner=blob(bk, 200, 250)), '513.2', 'Retaining wall')
s.code('203.2').set('name', 'Dangerous pit'); s.code('203.1').set('name', 'Rocky pit or cave')
# ---- sprint: ISSprOM 2019-2 ----
s = S['issprom']; bk, br = s.col('Black 100%'), s.col('Brown 100%')
s.code('105').set('code', '105.1')
s.add(line(br, 270, extra=every(1900, 850), inner=blob(br, 350, 550)), '105.2', 'Retaining earth wall seen only from one side')
dark = s.addcol('Dark green', [.76, 0, .91, .5], 'Green 100% for area features', 'GREEN:1,BLACK:0.5')
s.code('410').set('name', 'Vegetation: fight'); s.code('410.1').set('name', 'Vegetation: fight, minimum width')
s.add(recol(E.fromstring(E.tostring(s.code('408.1'))), {s.col('Green 60%'): s.col('Green 100% for area features')}), '410.2', 'Vegetation: fight, normal running in one direction')
s.add(recol(E.fromstring(E.tostring(s.code('408.2'))), {s.col('Green 60%'): s.col('Green 100% for area features')}), '410.3', 'Vegetation: fight, slow running in one direction')
s.add(area(dark), '411', 'Uncrossable vegetation'); s.add(line(dark, 400), '411.1', 'Uncrossable vegetation, minimum width')
low = s.code('501.1', 2); s.add(low, '501.4', 'Step or edge of paved area at lower level')
for a, b in (('501.2', 'Area runnable at lower level, light traffic'), ('501.12', 'Area runnable at lower level, heavy traffic')):
    q = s.code(a, 4); q.set('name', b); q.set('code', {'501.2': '512.3', '501.12': '512.4'}[a])
low = s.code('501.4'); low.set('code', '501.2')
s.add(area(-1, dots(s.col('Black 50%'), 550, 750)), '533', 'Area with obstacles')
s.code('512', 2).set('name', 'Bridge or tunnel entrance, one side'); s.code('512.1').set('name', 'Bridge or tunnel entrance, minimum width')
for a, b in (('201', 'Uncrossable cliff'), ('302', 'Crossable body of water'), ('515', 'Uncrossable wall'), ('518', 'Uncrossable fence or railing'), ('529', 'Prominent uncrossable line feature')):
    s.code(a).set('name', b)
# ---- ski: ISSkiOM 2019 (revision 3 and 4) ----
s = S['isskiom']; bk = s.col('Black 100%'); g = s.col('Green for SkiO')
s.drop('809', '809.1', '814')
s.code('803').set('name', 'Track 0.8 - 1.2 m')
s.code('515').set('name', 'Impassable wall (barrier)')
og = s.addcol('Orange for SkiO', [0, .6, 1, 0], 'Green for SkiO', 'ORANGE:1'); ob = s.addcol('Black under orange for SkiO', [0, 0, 0, 1], 'Green for SkiO', 'BLACK:1')
def must(w, dash, gap):  # orange with a black edge of 0.12 mm along both sides, inside the width
    return ('<symbol type="16" code=""><combined_symbol parts="2">' + ''.join(f'<part private="true">{q}</part>' for q in (
        line(og, w - 240, dash, gap), line(ob, w, dash, gap))) + '</combined_symbol></symbol>')
s.add(must(850, 0, 0), '801.2', 'Very wide track > 3.0 m, compulsory to stay on')
s.add(must(600, 0, 0), '802.2', 'Wide track 1.5 - 3.0 m, compulsory to stay on')
s.add(must(500, 3000, 500), '803.2', 'Track 0.8 - 1.2 m, compulsory to stay on')
s.add(recol(E.fromstring(E.tostring(s.code('804'))), {g: og}), '804.2', 'Track, slow 0.8 - 1.0 m, compulsory to stay on')
s.add(recol(E.fromstring(E.tostring(s.code('813'))), {g: og}), '813.2', 'Public snow mobile route, compulsory to stay on')
# ---- mountain bike: ISMTBOM 2022. Most symbols are those of ISOM 2017-2 and ISSprOM 2019-2; many man-made ones are black 60 % ----
s = S['ismtbom'] = Set(FILES['isom']); p = S['issprom']; bk = s.col('Black 100%')
KEEP = {'101', '101.1', '102', '102.1', '104', '104.1', '104.2', '104.3', '105', '107', '108', '109', '201', '201.1', '201.3', '201.4', '204', '206', '210', '210.1', '213', '214',
        '301', '301.1', '301.2', '301.3', '301.4', '304', '305', '306', '307', '307.1', '307.2', '308', '308.1', '313', '401', '402', '402.1', '403', '404', '404.1', '405', '406', '407', '410', '413', '413.1', '414', '414.1',
        '417', '418', '419', '501', '501.1', '501.2', '509', '510', '511', '511.1', '511.2', '512', '512.1', '513', '515', '516', '518', '519', '520', '520.1', '520.2', '520.3', '521', '521.1', '521.2', '521.3', '521.4',
        '522', '522.1', '522.2', '524', '525', '527', '528', '529', '530', '531', '532', '532.1', '601.1', '601.2', '601.3', '601.4', '602', '603.0', '603.1'}
for i, q in list(s.sym.items()):
    if q.get('code') not in KEEP or DROP.search(q.get('name')):
        del s.sym[i]
b60 = s.addcol('Black 60%', [0, 0, 0, .6], 'Blue 100%', 'BLACK:0.6')
for c in ('201', '201.1', '201.3', '201.4', '204', '206', '210', '210.1', '509', '511', '511.1', '511.2', '512', '512.1', '513', '515', '516', '518', '519', '522', '522.2', '524', '525', '527', '528', '529', '530', '531', '603.0', '603.1'):
    recol(s.code(c), {bk: b60})
for c, n in (('201', 'Impassable cliff'), ('213', 'Open sandy ground'), ('406', 'Forest: reduced rideability and visibility'), ('407', 'Vegetation: reduced off-track rideability, good visibility'), ('410', 'Impassable vegetation'),
             ('418', 'Prominent bush or small tree'), ('419', 'Special vegetation feature'), ('513', 'Passable wall'), ('516', 'Passable fence or railing'), ('518', 'Impassable fence or railing'), ('528', 'Passable line feature'),
             ('529', 'Uncrossable line feature'), ('532', 'Stairs'), ('305', 'Crossable small watercourse')):
    s.code(c).set('name', n)
b50 = s.col('Lower brown 50%'); under = s.col('Black below lower brown 50%')
for q in s.code('501').iter('line_symbol'):
    q.set('line_width', '180')
s.add(line(bk, 180), '501.3', 'Step or edge of paved area')
s.add(line(s.col('Upper brown 50%'), 300, inner=f'<borders><border color="{s.col("Black below upper brown 50%")}" width="180" shift="90"/></borders>'), '502', 'Paved road, minimum width')
pil = p.code('522.1', 1); s.add(recol(E.fromstring(E.tostring(pil)), {p.col('Black 100%'): b60}), '522.3', 'Pillar')
ora = s.addcol('Orange for riding', [0, .6, 1, 0], 'Yellow', 'ORANGE:1'); wh = s.addcol('White over orange for riding', [0, 0, 0, 0], 'Orange for riding', 'ORANGE:0')
ride = [('fast', 0, 0, 0, 0), ('medium', 3000, 500, 3000, 500), ('slow', 1500, 400, 1500, 400), ('very slow', 800, 300, 600, 300)]
for n, (w, a, b, c, d) in enumerate(ride):
    s.add(line(bk, 600, a, b), str(815 + 2 * n), f'Track: {w} riding')
    s.add(line(bk, 400, c, d), str(816 + 2 * n), f'Path: {w} riding')
s.add(bar(bk, 1100, 300), '823', 'Track end point')
s.add(area(ora), '824', 'Open land, permitted to ride')
s.add(area(-1, dots(bk, 350, 900)), '825.1', 'Forested area, permitted to ride')
s.add(area(-1, dots(bk, 350, 600)), '825.2', 'Minor forested area, permitted to ride')
s.add(area(ora, dots(wh, 250, 400)), '826', 'Rough open land, permitted to ride')
for n, (w, a, b, c, d) in enumerate(ride):
    s.add(line(ora, 900, a, b), str(827 + n), f'Narrow ride, permitted to ride: {w} riding')

# ---- write ----
res = {}
for k in ('isom', 'issprom', 'ismtbom', 'isskiom'):
    s = S[k]
    for i, q in list(s.sym.items()):
        c = q.get('code')
        if c[:1] == '7' or c[:1] == '9' or DROP.search(q.get('name')):
            del s.sym[i]
    order = {c['id']: n for n, c in enumerate(s.cols)}
    ids = {o: n for n, o in enumerate(sorted(s.sym, key=lambda i: ([int(x) for x in s.sym[i].get('code').split('.')], i)))}
    idx, x = [], []
    def kind(q):
        if q.get('type') != '16':
            return {'1': 1, '2': 2, '4': 3, '8': 4}[q.get('type')]
        return max(kind(s.sym[int(e.get('symbol'))]) if e.get('symbol') else kind(e.find('symbol')) for e in q.find('combined_symbol'))
    for i in ids:
        q = s.sym[i]; t = kind(q); b = q.find('point_symbol')
        if t != 4:
            idx.append([ids[i], q.get('code'), q.get('name'), t, 1 if t != 1 or b.get('rotatable') == 'true' else 0])
    for i in ids:
        q = E.fromstring(E.tostring(s.sym[i])); q.attrib.pop('is_hidden', None)
        for e in list(q.iter()):
            for d in list(e.findall('description')) + list(e.findall('icon')):
                e.remove(d)
            if e.tag == 'object':
                for d in e.findall('pattern'):
                    e.remove(d)
        for e in q.iter():
            e.tail = None
            if e.tag != 'coords' and e.text and not e.text.strip():
                e.text = None
            for a in ('color', 'inner_color', 'outer_color'):
                if e.get(a) == '-900':  # Mapper's registration colour
                    e.set(a, str(s.col('Black 100%')))
                if e.get(a) is not None and int(e.get(a)) >= 0:
                    e.set(a, str(order[int(e.get(a))]))
            if e.tag == 'part' and e.get('symbol'):
                e.set('symbol', str(ids[int(e.get('symbol'))]))
        q.set('id', str(ids[i])); x.append(E.tostring(q, encoding='unicode'))
    rgb = lambda c: ' '.join(f'{a}="{round((1 - v) * (1 - c["k"][3]), 3)}"' for a, v in zip('rgb', c['k']))
    cols = ''.join(f'<color priority="{n}" name="{c["name"]}" ' + ' '.join(f'{a}="{v:g}"' for a, v in zip('cmyk', c['k'])) + f' opacity="1" sp="{c["sp"]}" ko="{int(c["ko"])}"><cmyk method="custom"/><rgb method="cmyk" {rgb(c)}/></color>' for n, c in enumerate(s.cols))
    res[k] = {'name': NAMES[k], 'idx': idx, 'x': f'<map><colors count="{len(s.cols)}">{cols}</colors><symbols count="{len(x)}" id="{NAMES[k]}">' + '\n'.join(x) + '</symbols></map>'}
    print(k, len(idx), 'symbols,', len(s.cols), 'colours')
j = json.dumps(res, ensure_ascii=False, separators=(',', ':')).encode()
z = base64.b64encode(gzip.compress(j, 9, mtime=0)).decode()
open(out, 'w').write(z); print(len(j), '->', len(z))
