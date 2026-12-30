**O-Studio has moved: the code is at [runrah/o-studio](https://github.com/runrah/o-studio), the program at [o-studio.app](https://o-studio.app).** This repository only keeps the old address working.

# O-Studio

Orienteering course setting and route choice analysis in the browser, on a phone or a computer.

Use it at **https://o-studio.app**.

O-Studio opens Condes `.wcd`, OCAD `.ocd` and OpenOrienteering Mapper `.omap` files, also a map and its courses in two files. Courses from Purple Pen (`.ppen`) open together with their map. It has three tabs:

- **Map:** start an empty map (forest, sprint, mountain bike, ski or indoor), draw and correct the map, lay pictures, PDF, DXF, SHP and other files under it and trace them (with help finding walls in floor plans), print field sheets, trace scans, and make a draft map from laser data (`.laz`). [Laz2omap](https://github.com/laz2omap/laz2omap) can download laser data for Denmark and more countries, and [MapMagic](https://mapmagic.dk/) has aerial photos, contours and map data for Denmark.
- **Courses:** set courses, control descriptions, relays, printing, and a check for counterflow, crowded controls and shared legs.
- **Routes:** draw or find route choices leg by leg, with length, climb, estimated time and height profile.

Everything runs in the browser. Files are opened and kept on the user's own device.

**Routes and times are made for forest maps, and as a beta for sprint maps.** The sprint speeds come from the leg times of one race, so check the routes before you trust them. Mountain bike (MTBO) and ski routes are in beta too, for elite classes only, with estimated speeds. On mountain bike and ski maps the routes cannot be trusted yet, and O-Studio says so there.

**Indoor orienteering is a beta.** On maps drawn with the IOF's indoor symbols (ISInOM 2027) O-Studio finds routes that take stairs between floors and lose time at corners, in narrow places and on stairs. How much time is a guess, so these routes cannot be trusted either.

Times are estimates. Heights are worked out from the contours unless a height model is loaded.

## Build

Needs Node.js.

```
npm install
npm run build
```

This writes `dist/index.html`, the whole app in one file, which opens in a browser. It also writes `dist/site/`, the website. See [docs/WEBSITE.md](docs/WEBSITE.md).

```
npm run generator
```

adds `dist/site/gen/`, the part that makes maps from laser data. It needs Git and Python 3, and downloads AutOmap from [its own repository](https://github.com/runrah/automap) and Pyodide (about 300 MB unpacked) the first time. Without it O-Studio works, but cannot make maps.

## What is where

| Path | What |
|---|---|
| `app.src.html` | The whole app: HTML, CSS and JavaScript |
| `entry.js`, `emptyfs.js` | What is bundled into the app: the OCAD reader and Buffer |
| `build.mjs` | Puts the bundle into the app |
| `icon.svg` | The logo |
| `site/` | Files only the website needs: icons and the web app manifest |
| `.github/workflows/website.yml` | Puts the website online |
| `tools/build_generator.sh` | Fetches a fixed version of [AutOmap](https://github.com/runrah/automap), which makes draft maps from laser data, and builds it for the website |
| `site/about/`, `tools/film/` | The film on the About page, and the scripts that make it. The place in it is invented |
| `docs/WEBSITE.md` | How the website goes online, also for your own copy |
| `docs/DEVELOPMENT.md` | How the app works inside, and the file formats |
| `tests/map-tab/` | Browser tests of the Map tab |
| `tools/make_symbol_sets.py` | Makes the IOF map symbol sets inside the app |
| `tools/laz2dtm.py` | Makes a height model from Danish LiDAR tiles |
| `tools/gps-fit/` | The scripts that the running speeds were fitted with |

## What must stay out

No maps, courses, routes, height data, GPS tracks or pictures of maps, and no course details in text, tests or code. `.gitignore` stops the usual file types, but it does not read what is inside a file.

## Licence

GNU Affero General Public License, version 3 or later: see [LICENSE](LICENSE). You may use, change and share O-Studio for free. If you share a changed version, or let people use it on a website, you must offer its source code under the same licence.

This licence follows from `ocad2geojson`, which reads the OCAD maps and is under the AGPL itself.

The website lists all packages in O-Studio and their licences in `licences.html`, and those of the map generator in `gen/licences.html`, with the complete texts in `licences.txt` beside each. Control descriptions follow the [International Specification for Control Descriptions 2024](https://orienteering.sport/iof/rules/control-descriptions/), © International Orienteering Federation, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The names are partly shortened. The drawings of the symbols come from [Purple Pen](https://purplepen.golde.org/), © Peter Golde, under the BSD licence in [third-party/purple-pen.md](third-party/purple-pen.md), through the npm package `svg-control-descriptions`.

The IOF map symbol sets (ISOM 2017-2, ISSprOM 2019-2, ISMTBOM 2022, ISSkiOM 2019) are made from the symbol sets of [OpenOrienteering Mapper](https://www.openorienteering.org/apps/mapper/), under the GNU General Public License, version 3 or later, with changes: see [third-party/mapper-symbols.md](third-party/mapper-symbols.md).
