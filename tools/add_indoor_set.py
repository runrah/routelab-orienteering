"""Adds the indoor set, ISInOM 2027 (beta), to the IOF symbol sets in app.src.html.

Usage: add_indoor_set.py app.src.html        (run it after make_symbol_sets.py, or again: the old indoor set is replaced)
Numbers, names and meanings follow the IOF's O-Map Wiki, https://omapwiki.orienteering.sport/specifications/isinom/ (read December 2026).
Sizes the wiki states: walls 0.8 and 0.4 mm, partition 0.25 mm, white gap 0.4 mm. EVERY OTHER SIZE, PATTERN AND COLOUR VALUE IS AN ESTIMATE,
because the wiki's text gives only the name of the colour ("middle red"). Compare with the IOF's own symbol files before using a map in a race.
Course symbols (17xx) are left out, except the one-way arrows and the funnel tape, which the route finder needs. Texts are left out as in the other sets.
1299 is RouteLab's own: a line from a staircase to the same staircase on another floor.
"""
import base64, gzip, json, math, re, sys

R = lambda v: str(int(round(v)))
# name, c m y k, ink. The first lies on top
COL = [('Stairs link', (0, .5, 1, 0), 'ORANGE:1'), ('Grey over the map', (0, 0, 0, .5), 'BLACK:0.5'), ('Dark purple', (.5, 1, 0, .25), 'PURPLE:1'),
       ('Orange for one way', (0, .6, 1, 0), 'ORANGE:1'), ('White over stairs', (0, 0, 0, 0), 'BLACK:0'), ('Black 100%', (0, 0, 0, 1), 'BLACK:1'), ('Blue 70%', (.7, 0, 0, 0), 'BLUE:0.7'),
       ('Black 50%', (0, 0, 0, .5), 'BLACK:0.5'), ('Brown 100%', (0, .56, 1, .18), 'BROWN:1'), ('Green 100%', (.76, 0, .91, 0), 'GREEN:1'), ('Dark red', (0, .85, .75, .2), 'RED:1'),
       ('Dark blue', (.95, .55, 0, .15), 'BLUE:1'), ('Middle red', (0, .55, .45, 0), 'RED:0.6'), ('Middle blue', (.55, .25, 0, 0), 'BLUE:0.6'), ('Light red for ramps', (0, .3, .25, 0), 'RED:0.3'),
       ('Light blue for ramps', (.3, .12, 0, 0), 'BLUE:0.3'), ('Yellow for lifts', (0, .1, .8, 0), 'YELLOW:1'), ('Brown 30%', (0, .168, .3, .054), 'BROWN:0.3'), ('Light green for furniture', (.3, 0, .4, 0), 'GREEN:0.4'),
       ('Bottle green', (.7, .15, .7, .35), 'GREEN:1,BLACK:0.3'), ('Black 20%', (0, 0, 0, .2), 'BLACK:0.2'), ('Olive', (.38, .27, .886, 0), 'GREEN:0.5,YELLOW:1'), ('Blue 100% for area features', (1, 0, 0, 0), 'BLUE:1'),
       ('Blue 30%', (.3, 0, 0, 0), 'BLUE:0.3'), ('Grey for buildings', (0, 0, 0, .55), 'BLACK:0.55'), ('Purple 25%', (.0875, .2125, 0, 0), 'PURPLE:0.25'), ('White for runnable area', (0, 0, 0, 0), 'BLACK:0')]
C = {n: i for i, (n, _, _) in enumerate(COL)}
BK, G50, BR, RED, BLU, WH = (C[n] for n in ('Black 100%', 'Black 50%', 'Brown 100%', 'Middle red', 'Middle blue', 'White over stairs'))


def line(col, w, dash=0, gap=0, inner='', extra='', cap=0):
    return (f'<symbol type="2" code=""><line_symbol color="{col}" line_width="{R(w)}" join_style="1" cap_style="{cap}" '
            + (f'dashed="true" dash_length="{R(dash)}" break_length="{R(gap)}" dashes_in_group="1" ' if dash else '') + f'{extra}>{inner}</line_symbol></symbol>')


def area(col, pat=''):
    return f'<symbol type="4" code=""><area_symbol inner_color="{col}" patterns="{pat.count("<pattern ")}">{pat}</area_symbol></symbol>'


def stripes(col, w, dist, deg=90):  # can be turned with the object
    return f'<pattern type="1" angle="{math.radians(deg):.6f}" rotatable="true" line_spacing="{R(dist)}" line_offset="0" offset_along_line="0" color="{col}" line_width="{R(w)}"/>'


def dots(col, dia, dist):
    return (f'<pattern type="2" angle="{math.radians(45):.6f}" line_spacing="{R(dist)}" line_offset="0" offset_along_line="0" point_distance="{R(dist)}">'
            f'<symbol type="1" code=""><point_symbol inner_radius="{R(dia / 2)}" inner_color="{col}" outer_width="0" outer_color="-1" elements="0"/></symbol></pattern>')


def el(sym, *pts, closed=False):
    P = list(pts) + ([pts[0]] if closed else [])
    c = ''.join(f'{R(x)} {R(y)}{" 18" if closed and i == len(P) - 1 else ""};' for i, (x, y) in enumerate(P))
    return f'<element>{sym}<object type="1"><coords count="{len(P)}">{c}</coords></object></element>'


def point(*els, r=0, col=-1, ow=0, ocol=-1):
    return (f'<symbol type="1" code=""><point_symbol rotatable="true" inner_radius="{R(r) if r else 1000}" inner_color="{col}" outer_width="{R(ow)}" outer_color="{ocol}" elements="{len(els)}">'
            + ''.join(els) + '</point_symbol></symbol>')


def mid(p, seg, end):
    return dict(inner=f'<mid_symbol>{p}</mid_symbol>', extra=f'segment_length="{R(seg)}" end_length="{R(end)}" show_at_least_one_symbol="true" mid_symbols_per_spot="1" mid_symbol_distance="0"')


def sector(r, a, b, n=20):  # piece of a disc, degrees against the clock from east (y down in the file)
    return [(0, 0)] + [(r * math.cos(math.radians(a + (b - a) * i / n)), -r * math.sin(math.radians(a + (b - a) * i / n))) for i in range(n + 1)]


def poly(col, P):
    return el(area(col), *P, closed=True)


def box(col, w, h):
    return poly(col, [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])


def spiral(a, b=None):  # the opening (60 degrees) points up
    if b is None:
        return point(poly(a, sector(1000, 120, 420)), box(BK, 180, 180))
    return point(poly(a, sector(1000, 120, 270)), poly(b, sector(1000, 270, 420)), box(BK, 180, 180))


tag = point(el(line(BR, 200), (0, 0), (0, 500)))
arrow = lambda col, s: point(poly(col, [(-.5 * s, -.45 * s), (.6 * s, 0), (-.5 * s, .45 * s)]))
bars = lambda col: point(el(line(col, 180), (-300, 350), (-100, -350)), el(line(col, 180), (100, 350), (300, -350)))
wc = C['Blue 100% for area features']
SYM = [
    ('1101', 'Temporary building body', area(C['Grey over the map'])),
    ('1102', 'Outer wall', line(BK, 800)),
    ('1103', 'Inner wall', line(BK, 400)),
    ('1103.1', 'Temporary hidden inner wall', line(BK, 400)),
    ('1103.2', 'Inner wall for very small rooms', line(BK, 250)),
    ('1103.3', 'Temporary hidden inner wall for very small rooms', line(BK, 250)),
    ('1104', 'Automatically closing doors', line(C['Blue 70%'], 300)),
    ('1105', 'Partition wall', line(G50, 250)),
    ('1106', 'Curtain or flexible wall', line(G50, 250, 600, 300)),
    ('1107', 'Small pillar', point(r=250, col=BK)),
    ('1108', 'Larger pillar', point(r=450, col=BK)),
    ('1109', 'Square pillar', point(box(BK, 700, 700))),
    ('1110', 'Building outline of floor below', line(G50, 140, 1200, 300)),
    ('1111', 'Building outline of floor above', line(G50, 140, 400, 300)),
    ('1201', 'Step', line(BR, 200)),
    ('1201.1', 'Slope line', tag),
    ('1202', 'Stage edge or steep stairway', line(BR, 250, **mid(tag, 1500, 750))),
    ('1203', 'Runnable area', area(C['White for runnable area'])),
    ('1204', 'Outdoor passage', area(C['White for runnable area'])),
    ('1205', 'Stairs not leading to another floor', area(-1, stripes(BR, 150, 500))),
    ('1206', 'Stairway leading to next floor up', area(RED)),
    ('1207', 'Stairway leading to next floor down', area(BLU)),
    ('1207.1', 'White gap between up and down', line(WH, 400)),
    ('1208', 'Spiral stairway leading to next floor up', spiral(RED)),
    ('1209', 'Spiral stairway leading to next floor down', spiral(BLU)),
    ('1210', 'Spiral stairway to next floor up and down', spiral(RED, BLU)),
    ('1211', 'Spiral stairway to next floor down and up', spiral(BLU, RED)),
    ('1214', 'Escalator to next floor up', area(C['Dark red'])),
    ('1215', 'Escalator to next floor down', area(C['Dark blue'])),
    ('1216', 'Escalator moving direction arrows', line(-1, 0, **mid(arrow(WH, 700), 1500, 750))),
    ('1217', 'Lift', area(C['Yellow for lifts'])),
    ('1218', 'Ramp', area(C['Brown 30%'])),
    ('1219', 'Ramp to next floor up', area(C['Light red for ramps'])),
    ('1220', 'Ramp to next floor down', area(C['Light blue for ramps'])),
    ('1222', 'Non-runnable area', area(C['Purple 25%'])),
    ('1223', 'Distinct floor marking', line(BK, 100)),
    ('1299', 'Stairs link between floors (RouteLab, not an IOF symbol)', line(C['Stairs link'], 250, 1200, 700)),
    ('1302', 'Toilet or urinal', point(r=250, col=-1, ow=150, ocol=wc)),
    ('1303', 'Shower', point(el(line(wc, 200), (0, -400), (0, 100)), el(line(wc, 200), (-300, 100), (300, 100)))),
    ('1304', 'Sink', point(box(wc, 600, 350))),
    ('1305', 'Prominent water feature', point(r=350, col=wc)),
    ('1401', 'Table or bench', area(C['Light green for furniture'])),
    ('1402', 'Cupboard or tall shelf', area(C['Black 20%'])),
    ('1403', 'Couch or sofa', area(C['Bottle green'])),
    ('1404', 'Furniture outline', line(BK, 100)),
    ('1407', 'Area with obstacles', area(-1, dots(G50, 300, 1000))),
    ('1408', 'Area with dense obstacles', area(-1, dots(G50, 350, 600))),
    ('301', 'Uncrossable body of water', area(wc)),
    ('301.2', 'Uncrossable body of water, outline', line(BK, 180)),
    ('302', 'Shallow body of water', area(C['Blue 30%'])),
    ('302.4', 'Shallow body of water, outline', line(wc, 100)),
    ('417', 'Large tree or plant', point(r=300, col=-1, ow=250, ocol=C['Green 100%'])),
    ('418', 'Tree or plant', point(r=300, col=C['Green 100%'])),
    ('512.1', 'Bridge or underpass entrance', line(BK, 400)),
    ('512.2', 'Underpass or tunnel walls, back of stairs', line(BK, 250, 600, 400)),
    ('512.3', 'Area accessible in two levels in same floor', area(-1, stripes(C['Brown 30%'], 300, 600, 45))),
    ('516', 'Passable fence or railing', line(BK, 180, **mid(point(el(line(BK, 140), (0, 0), (250, 500))), 2500, 1250))),
    ('518', 'Uncrossable fence or railing', line(BK, 300, **mid(bars(BK), 2500, 1250))),
    ('520', 'Area that shall not be entered', area(C['Olive'])),
    ('520.2', 'Area that shall not be entered, outline', line(BK, 180)),
    ('521', 'Building body', area(C['Grey for buildings'])),
    ('526', 'Sculpture or small monument', point(r=130, col=BK, ow=0) .replace('elements="0">', 'elements="1">' + f'<element>{point(r=300, ow=180, ocol=BK)}<object type="0"><coords count="1">0 0;</coords></object></element>')),
    ('530', 'Prominent feature, ring', point(r=300, ow=180, ocol=BK)),
    ('531', 'Prominent feature, cross', point(el(line(BK, 200), (-400, -400), (400, 400)), el(line(BK, 200), (-400, 400), (400, -400)))),
    ('1771.1', 'One way passage, one large arrow', arrow(C['Orange for one way'], 2400)),
    ('1771.2', 'One way passage, line of arrows', line(-1, 0, **mid(arrow(C['Orange for one way'], 1100), 1800, 900))),
    ('1775', 'Uncrossable border (funnel tape)', line(C['Dark purple'], 300)),
]


def main(path):
    html = open(path, encoding='utf8').read()
    m = re.search(r'(id="iofdata">)([^<]+)(<)', html)
    sets = json.loads(gzip.decompress(base64.b64decode(m.group(2))))
    kind = {'1': 1, '2': 2, '4': 3}
    order = sorted(SYM, key=lambda s: [int(v) for v in s[0].split('.')])
    idx, x = [], []
    for i, (code, name, xml) in enumerate(order):
        t = kind[re.match(r'<symbol type="(\d+)"', xml).group(1)]
        idx.append([i, code, name, t, 1])
        x.append(xml.replace('code=""', f'id="{i}" code="{code}" name="{name}"', 1))
    cols = ''.join(f'<color priority="{n}" name="{name}" ' + ' '.join(f'{a}="{v:g}"' for a, v in zip('cmyk', k)) + f' opacity="1" sp="{sp}" ko="1"><cmyk method="custom"/><rgb method="cmyk" '
                   + ' '.join(f'{a}="{round((1 - v) * (1 - k[3]), 3)}"' for a, v in zip('rgb', k)) + '/></color>' for n, (name, k, sp) in enumerate(COL))
    sets['isinom'] = {'name': 'ISInOM 2027', 'idx': idx, 'x': f'<map><colors count="{len(COL)}">{cols}</colors><symbols count="{len(x)}" id="ISInOM 2027">' + '\n'.join(x) + '</symbols></map>'}
    z = base64.b64encode(gzip.compress(json.dumps(sets, ensure_ascii=False, separators=(',', ':')).encode(), 9, mtime=0)).decode()
    open(path, 'w', encoding='utf8').write(html[:m.start(2)] + z + html[m.end(2):])
    print(len(idx), 'indoor symbols,', len(m.group(2)), '->', len(z), 'characters')


if __name__ == '__main__':
    main(sys.argv[1])
