"""Command line interface:  python -m automap INPUT_FOLDER [options]"""
from __future__ import annotations
import argparse
import dataclasses
from pathlib import Path

from . import __version__
from .pipeline import Options, discover, generate


def _apply_overrides(opt: Options, pairs):
    """--set terrain.sigma_flat=5  --set veg.walk=0.4 ..."""
    for kv in pairs or []:
        key, _, val = kv.partition('=')
        obj = opt
        *path, leaf = key.strip().split('.')
        for part in path:
            obj = getattr(obj, part)
        if not hasattr(obj, leaf):
            raise SystemExit(f'Unknown setting: {key}')
        cur = getattr(obj, leaf)
        if isinstance(cur, tuple):
            new = tuple((float(v) if cur and isinstance(cur[0], float) else v.strip()) for v in val.split(',') if v.strip())
        elif isinstance(cur, bool):
            new = val.strip().lower() in ('1', 'true', 'yes', 'on')
        elif isinstance(cur, (int, float)) and not isinstance(cur, bool):
            new = type(cur)(float(val))
        else:
            new = val
        setattr(obj, leaf, new)


def list_settings():
    opt = Options()
    skip = ('scale', 'interval', 'extent', 'symbol_file', 'preview', 'copy_templates', 'unet', 'device', 'models', 'terrain', 'veg', 'fot')
    lines = [f'  {f.name} = {",".join(getattr(opt, f.name)) if isinstance(getattr(opt, f.name), tuple) else getattr(opt, f.name)}'
             for f in dataclasses.fields(opt) if f.name not in skip]
    for grp in ('terrain', 'veg', 'fot'):
        for f in dataclasses.fields(getattr(opt, grp)):
            lines.append(f'  {grp}.{f.name} = {getattr(getattr(opt, grp), f.name)}')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='automap', description='Generate an orienteering map (.ocd) from LiDAR and vector data.',
                                 epilog='Tunable settings (use --set name=value):\n' + list_settings(),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='folder with the downloaded data (LAZ, FOT zip, contour zip, TIF/ortho images)')
    ap.add_argument('-o', '--output', help='output folder (default: <input>/automap_output)')
    ap.add_argument('--name', help='map name (default: taken from the file names)')
    ap.add_argument('--interval', type=float, default=2.5, choices=(2.5, 5.0), help='contour interval in metres (default 2.5)')
    ap.add_argument('--scale', type=int, default=10000, help='map scale denominator (default 10000)')
    ap.add_argument('--extent', default='auto', help="'auto' (area of the raster images), 'laz' (area of the point cloud) or xmin,ymin,xmax,ymax")
    ap.add_argument('--symbols', help='OCD file (version 11/12) to take the symbol set from (default: built-in ISOM 2017-2)')
    ap.add_argument('--add', action='append', metavar='FILE', help='extra data file (LAZ, FOT zip/dxf/gpkg, OSM json, image ...) that is not in the input folder; may be repeated')
    ap.add_argument('--osm', choices=('auto', 'local', 'off'), help='OpenStreetMap: auto (file in the input folder, else download), local (only a file that is there), off')
    ap.add_argument('--no-form-lines', action='store_true')
    ap.add_argument('--index-contours', choices=('auto', 'on', 'off'), default='auto')
    ap.add_argument('--models', help='folder with trained models (default: automap/data/models if it exists)')
    ap.add_argument('--no-models', action='store_true', help='use the built-in rules only')
    ap.add_argument('--no-unet', action='store_true', help='do not use the neural network even if unet.pt exists')
    ap.add_argument('--device', choices=('auto', 'cuda', 'cpu'), default='auto', help='where to run the neural network (default: GPU if available)')
    ap.add_argument('--no-preview', action='store_true', help='do not render the PNG preview')
    ap.add_argument('--set', action='append', metavar='NAME=VALUE', help='override a tuning parameter, e.g. --set terrain.sigma_flat=5')
    ap.add_argument('--version', action='version', version=__version__)
    a = ap.parse_args(argv)

    inp = discover(a.input, extra=a.add or ())
    if a.name:
        inp.name = a.name
    opt = Options(scale=a.scale, interval=a.interval, symbol_file=a.symbols, preview=not a.no_preview)
    if a.extent not in ('auto', 'laz'):
        opt.extent = tuple(float(v) for v in a.extent.split(','))
    else:
        opt.extent = a.extent
    opt.terrain.form_lines = not a.no_form_lines
    opt.terrain.index_contours = a.index_contours
    opt.models = False if a.no_models else a.models
    opt.unet = False if (a.no_unet or a.no_models) else None
    opt.device = a.device
    if a.osm:
        opt.osm = a.osm
    _apply_overrides(opt, a.set)
    out = Path(a.output) if a.output else Path(a.input) / 'automap_output'
    generate(inp, out, opt)


if __name__ == '__main__':
    main()
