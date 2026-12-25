# AutOmap

Generates a draft orienteering map (`.ocd`, ISOM 2017-2 symbols) from LiDAR and
vector data, e.g. a download from mapmagic.dk.

This is the program for the computer. RouteLab runs the same code in the browser: `automap/web.py` is its entry point
there, and `../generator` the page's side of it. The trained models are not in this repository; without them AutOmap
uses its built-in rules.

## Folders

    AutOmap/
      AutOmap_program/        <- run every command from here
        automap/  tools/  requirements.txt
      maps/                   your .ocd maps, each with one 1.203 "cut" area
      data/laz/               LAZ tiles (any subfolders), names like PUNKTSKY_1km_6190_722.laz
      data/test/              one mapmagic download (LAZ, FOT zip, contour zip, TIFs, ortho zip)
      data/mapmagic/          mapmagic downloads for the training maps (FOT, ortho ...)
      data/osm/               OpenStreetMap data for the training maps (python -m automap.osm fetch ...)
      dataset/                made by automap.ml.dataset

## Install (WSL / Linux, existing Conda environment)

    conda activate <your environment>
    cd AutOmap_program
    pip install --upgrade-strategy only-if-needed -r requirements.txt
    python tools/check_env.py

PyTorch is not in `requirements.txt`, so pip leaves your CUDA build alone.
`check_env.py` must still show the GPU afterwards. If PyTorch then complains
about NumPy 2, run `pip install "numpy<2"`.

## Windows app (no WSL needed)

Double-click `Setup_AutOmap.bat` once (needs Python 3.10-3.12 from python.org
with tcl/tk; it makes its own environment in `%LOCALAPPDATA%\AutOmap\venv`,
installs `requirements.txt`, optionally PyTorch, and puts an **AutOmap**
shortcut on the desktop). After that start **AutOmap.bat** or the shortcut:

1. Choose the data folder (LAZ, FOT zip/dxf/gpkg, contours, ortho, OSM files).
   Files that live elsewhere are added with *Add files...* - they are used
   from where they are, nothing is copied.
2. Press *Make map*. The log shows what the program does; *Stop* ends the run.
3. *Open output folder* / *Show preview* when it is done. Settings are
   remembered (`%APPDATA%\AutOmap\settings.json`).

The window runs `python -m automap` in the background, so everything below
(`--set`, trained models in `automap/data/models`) works the same.
`python -m automap.gui` starts the window from a command line.

## FOT + OpenStreetMap: one road, drawn once

FOT is read first. An OpenStreetMap road/path is added only for the stretches
where FOT has no road/path within `osm_road_dist` (8 m); a way that FOT covers
in part is cut, and the cut end is joined to the FOT road. Lines from several
FOT files (or twice from OSM) that lie closer than `road_overlap_m` (3 m) are
one road: the first is kept. Covered stretches shorter than 10-12 m (junctions,
crossings) do not count, so roads stay connected. Settings:
`--set osm_road_dist=8 --set road_overlap_m=3` (0 turns the second one off).
The log says how many lines were removed or trimmed.

## Make a map

    python -m automap ../data/test -o ../Test_runs/MyMap

writes `MyMap.ocd`, `MyMap_preview.png` and a `MyMap_templates` folder with
the background images into the output folder (default without `-o`:
`<input>/automap_output`). Keep the `.ocd` and the templates folder together.

The least an input folder needs is the LAZ tile(s). With an internet
connection the program downloads OpenStreetMap data for the area itself
(saved as `osm_<area>.json` in the input folder and used again next time),
so roads, paths, buildings and lakes come from OSM when there is no FOT. An
ortho photo in the folder (file name with "ortho" or "orto", JPEG/PNG + world
file or GeoTIFF, or the mapmagic `OrthoWinter_*.zip`) is a template and also
goes into the trained models. FOT data, when it is there, comes first; OSM
adds the paths FOT does not have and its tags go to the road model.
OSM data is (c) OpenStreetMap contributors (ODbL): put that on a map that uses it.

It also writes `MyMap_RouteLab.zip` for RouteLab: the same map, the terrain model
(2 m cells) and, for each object, where it came from and how certain it is
(`--set routelab=false` leaves it out). The format is described at the top of
`automap/handoff.py`.

Useful options (`python -m automap -h` lists all of them):

| option | meaning |
| --- | --- |
| `--interval 2.5` or `5` | contour interval in metres |
| `--set north=magnetic` | what is up on the map: `magnetic` (default: magnetic north, worked out for the place and today's date), `grid` (the UTM grid, as before 0.11) or a number of degrees from grid north |
| `--scale 10000` | map scale |
| `-o folder` | output folder |
| `--extent auto` / `laz` / `xmin,ymin,xmax,ymax` | map area: the raster images (default), the point cloud, or a box |
| `--symbols file.ocd` | take the symbol set from another OCD 11/12 file |
| `--index-contours auto/on/off`, `--no-form-lines` | contour drawing |
| `--models folder` / `--no-models` | use trained models from another folder / use the built-in rules only |
| `--no-unet`, `--device auto/cuda/cpu` | skip the neural network / where to run it |
| `--set name=value` | change a tuning parameter, see below |

Settings people change most (`python -m automap -h` prints all of them with their defaults):

| setting | effect |
| --- | --- |
| `veg.shape_sigma=1.4`, `veg.min_area=60` | detail of the vegetation: larger values give rounder, bigger patches |
| `veg_source=auto` | land cover from the network if there is one, else the trained trees, else the height bands; or `unet`, `trees`, `bands`, `rules` |
| `veg_dark_bias=0.8` | below 1 less of the two darker greens (408, 410); 1 = as trained |
| `veg_green_bias=1.0` | above 1 the network draws more green, below 1 less |
| `undergrowth=true`, `undergrowth_threshold=0.4`, `under_scale=0.9` | undergrowth hatch (407/409) from the network and from the trained trees (`under.joblib`); lower values = more undergrowth |
| `under_rule=true`, `under_low=0.03`, `under_dense=0.15`, `under_eye=0.15` | undergrowth from the point cloud itself: share of returns 0.3-1 m needed for 407 / 409, and the largest share allowed at eye level (1-2.5 m) |
| `point_sources=auto` | where point symbols come from: `auto` (the trained trees if there are any, else measured), or any of `trees`, `geometric`, `unet` |
| `max_knolls_km2=14`, `max_depressions_km2=6`, `max_pits_km2=10` | at most this many per km2, the clearest ones are kept (0 = no limit) |
| `terrain.knoll_min_height_geo=1.0`, `terrain.depression_min_depth_geo=0.8`, `terrain.pit_min_depth_geo=0.45` | limits for the measured point symbols |
| `point_symbols=knoll,depression,pit` | add `,boulder` to draw boulders as well |
| `contour_first=true` | no knoll / depression symbol inside a small closed contour that already shows it |
| `terrain.enhance=0.5`, `terrain.enhance_max=0.25` | exaggeration of ravines, spurs and small hills (0 = off); largest change as a share of the contour interval |
| `terrain.enhance_flat=1.0`, `terrain.enhance_max_flat=0.45` | how much more the contours may be moved on flat ground |
| `terrain.neck_width=6`, `terrain.blob_max_area=450` | a contour never comes closer to itself than this; a ravine or spur is not stretched through a narrow neck into a blob smaller than this (0 = off) |
| `terrain.form_neck_width=9`, `terrain.separate_max_area=2500` | two shapes joined by a stretch narrower than this are drawn as two, if one of them is smaller than this area |
| `terrain.form_close_dist=8`, `terrain.form_close_slope=0.10` | a form line ring this close to a contour is only drawn where the ground is at least this steep |
| `terrain.small_top_area=260`, `terrain.flat_top_height=0.3`, `terrain.flat_top_drop=0.4` | a hill ring smaller than this must be prominent (top this share of the interval above it); a flat one is drawn larger, at most this share of the interval further down (0 = off) |
| `ditches=both`, `ditch_threshold=0.18`, `ditch_grow=0.12`, `ditch_min_len=80` | water channels: `both` (network if there is one, plus the terrain model), `auto` (network, else terrain model), `laz`, `off`; lower threshold = more channels; a channel is followed on through stretches as weak as `ditch_grow` |
| `fot_streams=false` | also draw the FOT watercourse lines |
| `osm=auto` | OpenStreetMap: `auto` (file in the input folder, else download it there), `local` (only a file that is there), `off` |
| `ortho=true` | give the ortho photo to the trained models (it is a template either way) |
| `road_drop_unmapped=false` | leave out FOT roads and paths that the road model says mappers do not draw (it also drops some that are mapped, so it is off) |
| `marsh=true`, `marsh_scale=1.0`, `marsh_min_area=100`, `marsh_use_fot=false` | marsh from the network or the trained trees; scale below 1 = more marsh; FOT wet areas only on request |
| `lidar_water=auto`, `lidar_buildings=auto` | lakes / buildings from the point cloud where the vector data has none (`on`, `off`) |
| `point_min_dist_mm=1.0` | smallest distance between two landform point symbols |
| `cut_contours=true` | interrupt contours and form lines at point symbols |
| `unet_point_threshold=0.5`, `unet_line_threshold=0.5` | lower = more point symbols / lines from the network |
| `fot.harmonise_roads=true` | one class along a road between junctions; wide road only in built-up areas |
| `terrain.sigma_flat=4.0`, `terrain.line_sigma=1.0` | contour smoothing |

## Input

Everything in the input folder is picked up by file type and name:

| data | used for |
| --- | --- |
| `*.laz` / `*.las` point cloud (classified) | terrain model, contours, knolls, pits, vegetation, undergrowth, marsh, water channels, road classes; lakes and buildings where there is no vector data |
| `FOT_*.zip`, GeoDanmark `*.dxf` or `*.gpkg` | lakes, buildings, built-up areas, roads and paths, railways, earth walls, hedges, trees; one clue for marsh. A GeoPackage keeps the road attributes (`vejmidtetype`, `vejkategori`, `trafikart`, `overflade`) that DXF drops; they then limit the road classes (a `Sti` never becomes a road, a `Motorvej` is always a wide road) |
| `Contours_*.zip` / `.dxf` | elevation where there is no point cloud |
| `osm_*.json` (Overpass, made by the program) or `*.osm` | roads and paths (with their tags), buildings, lakes, watercourses, wetland, forest, railways, power lines, built-up areas - where FOT has none |
| `*.tif`, `Ortho*.zip`, `*.jpg` + world file | background templates; the ortho photo also goes into land cover, marsh, undergrowth and the network; the CHM image fills in vegetation where there is no point cloud |

## What it draws

| symbols | source |
| --- | --- |
| 101 contour, 102 index contour, 103 form line | smoothed terrain model, written as Bezier curves |
| slope lines | only on depressions (closed contours and form lines with lower ground inside), pointing into the ring |
| 109 knoll, 111 small depression, 112 pit | trained trees (measured rules without them); they use the sky measures of `automap/svf.py` - how enclosed a spot is all the way round, as on an SVF image. Only on ground with enough laser hits, never on a water channel, limited per km2; boulders only on request |
| 305 / 306 water channels | long narrow trenches in the terrain model (or the network's water lines), drawn as straight stretches with sharp corners; FOT watercourses only make a weak trench count |
| 308 marsh, 310 indistinct marsh | network or trained trees (`marsh.joblib`); the trees also look at the FOT wet areas, lakes, watercourses and forest outline, and learned from your maps how far to trust them (`marsh_use_fot=true` would draw the FOT wet areas as they are) |
| 407 / 409 undergrowth | network, trained trees (`under.joblib`), plus low returns in the point cloud with little at eye level |
| 401 open, 403 rough open, 406/408/410 green | network or trained trees; `veg_source=bands` gives the height-band method |
| 301 lakes and sea | FOT `soe`, `hav`, `havn`, `bassin` (filled areas or closed outlines); with a FOT `kyst` line the open water the point cloud shows next to it; without vector data the point cloud alone |
| 521 buildings | FOT `bygning`; without FOT the building class of the point cloud, squared up |
| 520 area that shall not be entered | FOT built-up outline (`lavbebyggelse` ...) as it is; else around groups of at least four buildings, with straight edges |
| 502 wide road, 503 road, 504 vehicle track, 505 footpath, 506 small footpath, 507 less distinct path | FOT `vejmidte`; the class comes from the trained model, which learned on the FOT centre lines of your maps (LiDAR across the line, houses and open land around it, how it is connected, how wide a band it leaves) |
| 105 earth wall, 410 hedge, 417 tree | FOT `dige`, `hegn`, `trae` (FOT `skraent` and `mast` are not used) |

## Learning from existing maps

Two kinds of models learn from your maps (the part inside the 1.203 cut):

| | boosted trees (`automap.ml.train`) | neural network (`automap.ml.unet`) |
| --- | --- | --- |
| needs | scikit-learn, CPU, minutes | PyTorch, GPU |
| land cover | yes | yes (used instead of the trees when present) |
| point symbols | knoll, boulder, depression, pit | the same (used instead of the trees when present) |
| road class of FOT lines | yes (learned on FOT centre lines when the dataset has FOT) | no |
| new lines not in FOT | no (water channels are measured, not learned) | water channels, earth walls, rides, paths, tracks |
| undergrowth (407, 409) | yes (`under.joblib`) | yes (both are used) |
| marsh (308), indistinct marsh (310) | yes (`marsh.joblib`) | yes (used instead of the trees when present) |

Steps, all from `AutOmap_program`:

    python -m automap.ml.unet --smoke
    python -m automap.osm fetch --maps ../maps --out ../data/osm
    python -m automap.ml.dataset --maps ../maps --laz ../data/laz --out ../dataset --mapmagic ../data/mapmagic --osm ../data/osm
    python -m automap.ml.train --data ../dataset
    python -m automap.ml.unet --data ../dataset --epochs 2 --steps 20
    python -m automap.ml.unet --data ../dataset

1. `--smoke` trains a tiny network on made-up data, saves it, loads it and
   predicts. It needs no data, should take well under a minute, prints the
   device it chose and ends with `SMOKE TEST PASSED on CUDA`.
2. `automap.ml.dataset` grids the LAZ tiles under every cut area and writes
   one `.npz` per map. This is the slow step. Maps without tiles are skipped;
   finished maps are not rebuilt unless you add `--redo`. With `--mapmagic`
   (or `--fot`) the FOT / GeoDanmark files in that folder (`FOT_*.zip`,
   `*.dxf`, `*.gpkg`; contour files are skipped) are matched to the maps by
   position and saved as `<map>.fot.npz`. File names do not matter.
3. `automap.ml.train` trains the boosted trees.
4. The short `--epochs 2 --steps 20` run checks the real data end to end.
5. The full run: 60 epochs of 300 steps, batch 8, patches of 512 x 512 cells
   (256 m). Every epoch prints the loss, the validation scores, the time and
   the GPU memory used. Out of memory: add `--batch 4`. Options:
   `--epochs --steps --batch --patch --base --lr --device --no-amp --test-maps --seed`.

After a program update that adds labels or measurements, refresh the labels
without gridding the LAZ again, then retrain what changed:

    python -m automap.ml.dataset --maps ../maps --out ../dataset --relabel --mapmagic ../data/mapmagic --osm ../data/osm
    python -m automap.ml.train --data ../dataset --only roads veg marsh under
    python -m automap.ml.unet --data ../dataset

0.4 added undergrowth labels and 0.5 marsh labels (both need `--relabel` and
a new network). 0.6 added `marsh.joblib`. 0.7 needs the second line (new
measurements for points and marsh, and the new `under.joblib`); the third
line is worth running too: the network gets four more input layers (the sky
measures and the depth in undrained hollows) and needs about a third more
memory for its data. A network trained with 0.5 or 0.6 keeps working until
then. 0.9 adds OpenStreetMap (`--osm`, after `python -m automap.osm fetch
--maps ../maps --out ../data/osm`) and the ortho photo (found by `--mapmagic`)
to the dataset, as `<map>.osm.npz` and `<map>.ortho.npz`; retrain `roads veg
marsh under` and the network (it gets five ortho layers; `--no-ortho` leaves
them out and needs a third less memory). 0.8 added FOT to the dataset and needed
`--only roads marsh`: the road model learns on the FOT centre lines and the
marsh model gets FOT clues; the network is not affected.
`--only` takes any of `points roads veg marsh under`.

A `unet.pt` from an older version is refused with a message and the map is
made with the boosted trees until the network is retrained.

Both write into `automap/data/models` (`points.joblib`, `roads.joblib`,
`veg.joblib`, `marsh.joblib`, `under.joblib`, `unet.pt`, plus `training_report.txt` and `unet_report.txt`),
and `python -m automap` uses whatever is there.

How the data is split: the ground is cut into 250 m blocks. 70 % of the
blocks train the models, 15 % are for validation and 15 % are a test set the
models never see; the "test" lines in the reports are measured there. To
keep a whole map out as well: `--test-maps NAME` (part of the file name
is enough; works for both trainers).

The network's line scores (F1) are counted cell by cell against lines that
were drawn by hand, so a path found 2 m to the side counts as a miss. Low
numbers are normal; compare runs with each other and look at the map.

The `.joblib` files only load with the scikit-learn version that wrote them.
If the program says it could not load one, run `automap.ml.train` again.

## Layout

| file | content |
| --- | --- |
| `automap/pipeline.py` | the whole process; `generate(Inputs, out_dir, Options)` is the entry point for use from another program |
| `automap/lidar.py` | point cloud to terrain model and vegetation layers |
| `automap/terrain.py` | contours, form lines, small landforms |
| `automap/vegetation.py` | land cover classes and their outlines |
| `automap/svf.py` | sky measures of the terrain (enclosure all round, two-sided), as on an SVF image |
| `automap/water.py`, `automap/buildings.py` | water channels and open water / buildings from the point cloud |
| `automap/fot.py`, `automap/dxf.py`, `automap/gpkg.py` | vector data (DXF, GeoPackage with attributes) |
| `automap/osm.py` | OpenStreetMap: download (Overpass), reading, combining with FOT; UTM <-> latitude/longitude |
| `automap/ortho.py` | ortho photos onto the grids; what the models see of them |
| `automap/ocd.py`, `automap/export.py` | OCD reading/writing |
| `automap/handoff.py` | the file for RouteLab: terrain model, and source, certainty and height of each object |
| `automap/north.py` | the angle between grid north and magnetic north (World Magnetic Model 2025, valid to the end of 2029) |
| `automap/postprocess.py` | point symbols apart from each other; contours interrupted at point symbols |
| `automap/render.py` | preview image |
| `automap/ml/dataset.py` | LAZ tiles + a map with a cut area -> one training sample |
| `automap/ml/features.py` | what the models look at; the train/validation/test split |
| `automap/ml/train.py`, `automap/ml/models.py` | boosted trees: training, and applying them |
| `automap/ml/roads.py` | road classes learned on FOT centre lines; what GeoDanmark attributes allow |
| `automap/ml/rasters.py` | input layers and targets for the neural network; heat maps to symbols |
| `automap/ml/unet.py` | the neural network: model, training, prediction, smoke test |
| `tools/check_env.py` | prints package versions and whether PyTorch sees the GPU |
| `automap/data/models/` | the trained models |
| `automap/data/isom2017-2.ocd` | symbol set (see below) |
| `tools/make_symbolset.py` | makes a clean symbol set from any OCD 11/12 map |

## Symbol set

`automap/data/isom2017-2.ocd` holds only symbols and colours. It was made from an existing map file with
all objects, templates and non-ISOM symbols and colours removed (199 symbols
101.000 - 715.000, 35 colours). To use an official clean file instead:

    python tools\make_symbolset.py clean.ocd automap\data\isom2017-2.ocd

or pass it with `--symbols clean.ocd`. The symbol numbers the program uses are
listed at the top of `terrain.py`, `vegetation.py` and `fot.py`.
