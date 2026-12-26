"""Invented files to draw from, for t26.js: a floor plan as PNG, PDF (two pages) and DXF, and map data near 55 N, 12 E as SHP, GeoJSON, GPX, KML and TIFF.
Usage: make_bg.py folder      Needs Pillow, reportlab, ezdxf, pyshp and pyproj."""
import json, math, os, sys, zipfile
import ezdxf, shapefile
from PIL import Image, ImageDraw, TiffImagePlugin
from pyproj import CRS, Transformer
from reportlab.pdfgen import canvas as pdf

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
P = lambda n: os.path.join(out, n)

# ---- a building of 40 x 24 m. Walls as rectangles, in metres, y up ----
rects = []
def wall(x0, y0, x1, y1, t, gaps=()):
    h, hor = t / 2, y0 == y1
    a, b = (x0, x1) if hor else (y0, y1)
    cuts, p = [], a - h
    for g0, g1 in sorted(gaps):
        cuts.append((p, g0)); p = g1
    cuts.append((p, b + h))
    for u, v in cuts:
        rects.append((u, y0 - h, v, y0 + h) if hor else (x0 - h, u, x0 + h, v))
door = lambda *c: [(x - .45, x + .45) for x in c]
WIN = [(2, 4), (14, 16), (33, 35)]
wall(0, 0, 40, 0, .35); wall(40, 0, 40, 24, .35); wall(0, 24, 40, 24, .35, WIN); wall(0, 0, 0, 24, .35, [(11.3, 12.7)])
wall(0, 10, 40, 10, .12, door(4, 12, 23, 35)); wall(0, 14, 40, 14, .12, door(3, 9, 15, 21, 34))
for x in (12, 24): wall(x, 14, x, 24, .12)
for x in (16, 30): wall(x, 0, x, 10, .12)
STEPS = [31 + .28 * i for i in range(12)]
PILLARS = [(20, 5), (24, 5)]
thin = [((a, 24 + o), (b, 24 + o)) for a, b in WIN for o in (-.17, 0, .17)] + [((x, 3), (x, 4.4)) for x in STEPS]
def page(img, ppm, W=48, H=32, o=4):
    d = ImageDraw.Draw(img); q = lambda x, y: ((x + o) * ppm, (H - y - o) * ppm)
    for x0, y0, x1, y1 in rects: d.rectangle([q(x0, y1), q(x1, y0)], fill=0)
    for a, b in thin: d.line([q(*a), q(*b)], fill=0, width=1)
    for x, y in PILLARS: d.rectangle([q(x - .2, y + .2), q(x + .2, y - .2)], fill=0)
im = Image.new('L', (48 * 40, 32 * 40), 255); page(im, 40); im.save(P('plan.png'))
im.rotate(5, expand=True, fillcolor=255, resample=Image.BICUBIC).convert('RGB').save(P('plan turned.jpg'), quality=85)

# PDF, 1:200 on A3 landscape: page 1 the walls filled, page 2 as outlines
mm = 72 / 25.4
c = pdf.Canvas(P('plan.pdf'), pagesize=(420 * mm, 297 * mm))
for n in (1, 2):
    k = 5 * mm  # 1 m = 5 mm
    q = lambda x, y: (60 * mm + x * k, 60 * mm + y * k)
    c.setLineWidth(.35 * mm)
    for x0, y0, x1, y1 in rects: c.rect(*q(x0, y0), (x1 - x0) * k, (y1 - y0) * k, fill=n == 1, stroke=n == 2)
    c.setLineWidth(.1 * mm)
    for a, b in thin: c.line(*q(*a), *q(*b))
    for x, y in PILLARS: c.rect(*q(x - .2, y - .2), .4 * k, .4 * k, fill=1, stroke=0)
    c.setFont('Helvetica', 14); c.drawString(300 * mm, 20 * mm, f'Floor {n}   Scale 1:200'); c.showPage()
c.save()

# DXF in millimetres
d = ezdxf.new('R2010', setup=True); d.units = 4; m = d.modelspace()
for n, col in (('WALLS', 7), ('STAIRS', 3), ('ROOMS', 5), ('FURNITURE', 1), ('HIDDEN', 2)): d.layers.add(n, color=col)
d.layers.get('HIDDEN').off()
for x0, y0, x1, y1 in rects:
    r = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4): m.add_line([v * 1000 for v in r[i]], [v * 1000 for v in r[(i + 1) % 4]], dxfattribs={'layer': 'WALLS'})
for a, b in thin: m.add_line([v * 1000 for v in a], [v * 1000 for v in b], dxfattribs={'layer': 'STAIRS'})
m.add_lwpolyline([(500, 14500), (11500, 14500), (11500, 23500), (500, 23500)], close=True, dxfattribs={'layer': 'ROOMS'})
b = d.blocks.new('CHAIR', base_point=(100, 100)); b.add_circle((100, 100), 200); b.add_lwpolyline([(0, 0, 0, 0, 1), (200, 0, 0, 0, 0)], format='xyseb')
m.add_blockref('CHAIR', (5000, 5000), dxfattribs={'layer': 'FURNITURE', 'xscale': 2, 'yscale': 2, 'rotation': 90})
m.add_arc((8000, 5000), 1000, 0, 90, dxfattribs={'layer': 'FURNITURE'}); m.add_ellipse((10000, 5000), (1000, 0), .5, dxfattribs={'layer': 'FURNITURE'})
m.add_spline([(12000, 5000), (13000, 6000), (14000, 5000), (15000, 6000)], dxfattribs={'layer': 'FURNITURE'})
h = m.add_hatch(dxfattribs={'layer': 'FURNITURE'}); h.paths.add_polyline_path([(25000, 2000), (28000, 2000), (28000, 4000), (25000, 4000)], is_closed=True); h.paths.add_polyline_path([(26000, 2500), (27000, 2500), (27000, 3500), (26000, 3500)], is_closed=True)
m.add_text('Kantine æøå', height=400, dxfattribs={'layer': 'ROOMS'}).set_placement((3000, 19000)); m.add_line((0, 0), (1000, 1000), dxfattribs={'layer': 'HIDDEN'})
d.saveas(P('plan.dxf'))

# ---- map data around 55.0 N, 12.0 E ----
t32 = Transformer.from_crs(4326, 25832, always_xy=True); E, N = (round(v) for v in t32.transform(12, 55))
sq = lambda x, y, s: [(E + x, N + y), (E + x, N + y + s), (E + x + s, N + y + s), (E + x + s, N + y), (E + x, N + y)]
def shp(name, epsg, zipit=False):
    tr = Transformer.from_crs(25832, epsg, always_xy=True); f = lambda L: [tr.transform(*p) for p in L]
    w = shapefile.Writer(P(name), shapeType=5, encoding='utf-8'); w.field('TYPE', 'C', 20); w.field('ID', 'N')
    w.poly([f(sq(0, 0, 100)), f(sq(30, 30, 40)[::-1])]); w.record('Bygning', 1); w.poly([f(sq(200, 0, 100))]); w.record('Sø', 2); w.poly([f(sq(-300, 100, 50))]); w.record('Bygning', 3); w.close()
    open(P(name + '.prj'), 'w').write(CRS.from_epsg(epsg).to_wkt('WKT1_ESRI'))
    if zipit:
        with zipfile.ZipFile(P(name + '.zip'), 'w') as z:
            for x in ('shp', 'shx', 'dbf', 'prj'): z.write(P(name + '.' + x), name + '.' + x); os.remove(P(name + '.' + x))
            z.close()
        if os.path.exists(P(name + '.cpg')): os.remove(P(name + '.cpg'))
shp('utm32', 25832); shp('utm33', 25833, True); shp('dktm', 4095); shp('web', 3857)
ll = Transformer.from_crs(25832, 4326, always_xy=True); L = lambda x, y: list(ll.transform(E + x, N + y))
json.dump({'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'properties': {'highway': 'path'}, 'geometry': {'type': 'LineString', 'coordinates': [L(0, 0), L(100, 0), L(100, 100)]}},
    {'type': 'Feature', 'properties': {'highway': 'track'}, 'geometry': {'type': 'Point', 'coordinates': L(50, 50)}}]}, open(P('paths.geojson'), 'w'))
open(P('run.gpx'), 'w').write('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1"><trk><name>Run</name><trkseg>' + ''.join('<trkpt lat="%.8f" lon="%.8f"/>' % (L(i * 10, 0)[1], L(i * 10, 0)[0]) for i in range(11)) + '</trkseg></trk></gpx>')
open(P('area.kml'), 'w').write('<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>A</name><Polygon><outerBoundaryIs><LinearRing><coordinates>' + ' '.join('%.8f,%.8f,0' % tuple(L(x, y)) for x, y in ((0, 0), (100, 0), (100, 100), (0, 100), (0, 0))) + '</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>')
# a photo with a lake, 0.5 m per dot, north-west corner at E-100, N+200: as GeoTIFF and as JPG with a world file
a = Image.new('RGB', (800, 600), (120, 150, 90)); g = ImageDraw.Draw(a); g.ellipse([300, 200, 500, 360], fill=(40, 70, 140)); g.line([(20, 550), (250, 500), (500, 540), (780, 420)], fill=(235, 225, 200), width=6)
for y in range(0, 600, 7): g.point([(x * 13 % 800, y) for x in range(60)], fill=(110, 145, 85))
for n, comp in (('photo.tif', None), ('photo lzw.tif', 'tiff_lzw'), ('photo jpeg.tif', 'jpeg')):
    I = TiffImagePlugin.ImageFileDirectory_v2()
    for t, k, v in ((33550, 12, (.5, .5, 0.)), (33922, 12, (0., 0., 0., E - 100., N + 200., 0.)), (34735, 3, (1, 1, 0, 2, 1024, 0, 1, 1, 3072, 0, 1, 25832))): I.tagtype[t] = k; I[t] = v
    a.save(P(n), compression=comp, tiffinfo=I)
a.save(P('photo.jpg'), quality=92); open(P('photo.jgw'), 'w').write('\n'.join(str(v) for v in (.5, 0, 0, -.5, E - 100 + .25, N + 200 - .25)))
open(P('drawing.svg'), 'w').write('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100"><rect x="20" y="20" width="100" height="50" fill="none" stroke="black" stroke-width="2"/></svg>')
for x in ('bad.dwg',): open(P(x), 'wb').write(b'AC1032' + bytes(200))
json.dump({'E': E, 'N': N, 'rects': rects}, open(P('truth.json.txt'), 'w'))
