"""Puts together the folder gen/ that RouteLab needs to make maps from laser data.

    python3 tools/pack_generator.py <unpacked Pyodide release> <out folder> [<folder with the trained models>]

Without trained models the maps are made with AutOmap's built-in rules alone.

The page can only load plain files, so nothing is packed: the Python sources of AutOmap, the standard library and the
libraries go into one text file (sources.json, {path: source}), and every compiled library is a .wasm file of its own
(files.json says where each belongs). Only the compiled parts AutOmap uses are taken: see native.txt.
"""
import base64
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WHEELS = ('numpy', 'scipy', 'opencv_python', 'scikit_image', 'pillow', 'lazy_loader', 'packaging', 'networkx')
SITE = '/lib/python3.14/site-packages/'
SKIP = re.compile(r'(^|/)(tests?|testing/tests|_pyinstaller|distutils|idlelib|ensurepip|pydoc_data|lib2to3|turtledemo|typing_tests)/|(^|/)conftest\.py$')
UNUSED = re.compile(r'^(scipy/(stats|signal|integrate|io|cluster|datasets|differentiate|fftpack|odr|misc)|skimage/(feature|restoration|segmentation|transform|graph|future|data|io|color|metrics|registration))/')
NEEDED_TEXT = re.compile(r'\.(py|pyi)$')


def data(path, raw, what):
    """Numbers that are not a compiled library: written as text inside a .json, with a word on what they are."""
    path.write_text(json.dumps(dict(what=what, bytes=len(raw), base64=base64.b64encode(raw).decode())))


def settings(automap):
    """AutOmap's settings for the page: name, standard value and the comment behind it in the source."""
    out = []
    skip = ('scale', 'interval', 'extent', 'symbol_file', 'preview', 'copy_templates', 'templates', 'routelab', 'preview_px_per_mm', 'unet', 'device', 'models',
            'osm', 'terrain', 'veg', 'fot', 'terrain.interval', 'terrain.form_lines', 'terrain.index_contours', 'fot.scale')
    for f, cls, pre in (('pipeline', 'Options', ''), ('terrain', 'TerrainParams', 'terrain.'), ('vegetation', 'VegParams', 'veg.'), ('fot', 'FotParams', 'fot.')):
        body = re.search(rf'^class {cls}.*?\n(?=\n\S|\n\n\S|\Z)', (automap / f'{f}.py').read_text(encoding='utf-8'), re.S | re.M).group(0)
        for k, d, c in re.findall(r'^    (\w+): [\w.]+ = (.*?)(?:\s+#\s*(.*))?$', body, re.M):
            if pre + k in skip or 'field(' in d:
                continue
            d = d.strip("'") if not d.startswith('(') else ','.join(re.findall(r"[\w.]+", d))
            out.append(dict(k=pre + k, d={'True': 'true', 'False': 'false'}.get(d, d), t=(c or '').strip(' .')))
    return out


def main(pyodide, out, models=None):
    pyodide, out, automap, js, node = Path(pyodide), Path(out), ROOT / 'automap' / 'automap', ROOT / 'generator', ROOT / 'node_modules'
    native = set((HERE / 'native.txt').read_text().split())
    if out.exists():
        shutil.rmtree(out)
    (out / 'py').mkdir(parents=True)
    (out / 'models').mkdir()
    for n in ('pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm'):
        shutil.copy(pyodide / n, out / 'py' / n)
    lock = json.loads((pyodide / 'pyodide-lock.json').read_text())
    (out / 'py' / 'pyodide-lock.json').write_text(json.dumps(dict(info=lock['info'], packages={})))
    src, files, notices = {}, [], []

    def text(path, data):
        src[path] = data.decode('utf-8')
    with zipfile.ZipFile(pyodide / 'python_stdlib.zip') as z:
        for n in z.namelist():
            if NEEDED_TEXT.search(n) and not SKIP.search(n):
                text('/lib/python3.14/' + n, z.read(n))
    for w in WHEELS:
        whl = next(p for p in sorted(pyodide.glob(f'{w}-*.whl')))
        with zipfile.ZipFile(whl) as z:
            for n in z.namelist():
                if n.endswith('.so') and n in native:
                    f = re.sub(r'\.cpython-314-wasm32-emscripten|\.so$', '', n).replace('/', '.') + '.wasm'
                    (out / 'py' / f).write_bytes(z.read(n))
                    files.append(dict(file=f, path=SITE + n))
                    native.discard(n)
                elif n.endswith('.npy') and n.startswith('skimage/morphology/'):
                    f = Path(n).name.replace('.npy', '.json')
                    data(out / 'py' / f, z.read(n), 'table of scikit-image (skimage/morphology), NumPy .npy format')
                    files.append(dict(file=f, path=SITE + n))
                elif NEEDED_TEXT.search(n) and not SKIP.search(n) and not UNUSED.search(n) and (n.endswith('.py') or n.startswith('skimage/')) and (w != 'networkx'):
                    text(SITE + n, z.read(n))
                elif re.search(r'dist-info/.*(LICEN[CS]E|COPYING|NOTICE)[^/]*$', n, re.I):
                    notices.append(f'{whl.name.split("-")[0]} {whl.name.split("-")[1]} ({n.split("/", 1)[1]})\n\n' + z.read(n).decode('utf-8', 'replace').strip())
    if native:
        raise SystemExit(f'not found in the packages: {sorted(native)}')
    for p in sorted(automap.rglob('*')):
        r = p.relative_to(automap.parent).as_posix()
        if p.suffix == '.py' and p.name not in ('train.py', 'unet.py', 'gui.py', 'dataset.py', '__main__.py'):
            src[SITE + r] = p.read_text(encoding='utf-8')
    data(out / 'models' / 'symbols.json', (automap / 'data' / 'isom2017-2.ocd').read_bytes(), 'AutOmap: empty OCAD 12 map with the ISOM 2017-2 symbols')
    files.append(dict(file='../models/symbols.json', path=SITE + 'automap/data/isom2017-2.ocd'))
    if models:
        for n in ('trees.json', 'unet.json'):
            src[SITE + 'automap/data/models/' + n] = (Path(models) / n).read_text()
        data(out / 'models' / 'trees.json', (Path(models) / 'trees.bin').read_bytes(), 'AutOmap: the trained trees, records as in automap/ml/forest.py (NODE)')
        files.append(dict(file='../models/trees.json', path=SITE + 'automap/data/models/trees.bin'))
        src[SITE + 'automap/data/models/unet.onnx'] = ''          # the page runs the network itself; this only says that there is one
        data(out / 'models' / 'network.json', (Path(models) / 'unet.onnx').read_bytes(), 'AutOmap: the trained neural network, ONNX format')
    (out / 'py' / 'sources.json').write_text(json.dumps(src, ensure_ascii=False), encoding='utf-8')
    (out / 'py' / 'files.json').write_text(json.dumps(files, indent=0))
    for p in Path(js).glob('*.mjs'):
        shutil.copy(p, out / p.name)
    lp, ort = Path(node) / 'laz-perf' / 'lib' / 'worker', Path(node) / 'onnxruntime-web' / 'dist'
    (out / 'laz-perf.mjs').write_text((lp / 'laz-perf.js').read_text() + '\nexport default createLazPerf;\n')
    shutil.copy(lp / 'laz-perf.wasm', out / 'laz-perf.wasm')
    for n in ('ort.webgpu.min.mjs', 'ort-wasm-simd-threaded.asyncify.mjs', 'ort-wasm-simd-threaded.asyncify.wasm'):
        shutil.copy(ort / n, out / n)
    (out / 'settings.json').write_text(json.dumps(dict(models=bool(models), list=settings(automap)), ensure_ascii=False, indent=0), encoding='utf-8')
    own = (ROOT / 'third-party' / 'generator.md').read_text(encoding='utf-8').strip()
    for n in ('laz-perf', 'onnxruntime-web'):
        p = json.loads((node / n / 'package.json').read_text())
        f = next((q for q in sorted((node / n).iterdir()) if re.match(r'licen[cs]e', q.name, re.I)), None)
        notices.insert(0, f"{n} {p['version']}\nLicence: {p.get('license')}\n\n" + (f.read_text(encoding='utf-8').strip() if f else 'Full text in third-party/generator.md.'))
    notices.insert(0, own)
    (out / 'licences.txt').write_text(('\n\n' + '=' * 80 + '\n\n').join(notices), encoding='utf-8')
    every = [p for p in out.rglob('*') if p.is_file()]
    print(f'{len(every)} files, {sum(p.stat().st_size for p in every) / 1e6:.0f} MB; sources {(out / "py" / "sources.json").stat().st_size / 1e6:.1f} MB, {len(src)} files')


if __name__ == '__main__':
    main(*sys.argv[1:])
