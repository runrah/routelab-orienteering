# How RouteLab works inside

`app.src.html` is one file, split into blocks with `// ==== NAME ====` headings. The comments at the top of each block say more than this page does.

## The three tabs

- `mode` is `'m'` map, `'c'` courses (same as `edOn`) or `'r'` routes. `setMode(m)` switches.
- The map tab plugs in through `setMapTab({...})`. Its code is the block "MAPPING TAB" at the end of the script.
- The map gets the space, above all the height, because legs are drawn tall and narrow. Buttons go in the left column (`#rail`), not above or below the map. Check both 390x844 and 1440x800.
- `#rail` holds groups of tools (`.tg`, made by `toolGroup` or written in the page). A computer shows all of them. A phone shows the ones with class `p1`; "Menu" opens the rest (`#rail.all`).
- `placeLegbar` moves the three tabs and the leg controls: into the column on a computer; on a phone the tabs go in `#dock` at the bottom, beside the button that opens the panel.
- The panel (`#sheet`) has the same width in all tabs (`--side`), and each of its pages fills it from top to bottom. `setPanel(false)` puts it away on a computer. `resizeKeep` keeps the map's scale when the width changes.

## Coordinates

- Map units are 0.01 mm with y up, as in OCAD. `flipSum - y` gives the drawing's y. `toS` and `fromS` go to and from the turned view in leg view.
- To projected metres: `E = E0 + k(cos a X + sin a Y)`, `N = N0 + k(-sin a X + cos a Y)`, where a is the grivation.

## Files RouteLab reads

- `.wcd`: an MFC archive (header `fa fa 00 00`, Unicode CStrings) with a whole OCAD map inside (header `AD 0C`, its length in the 4 bytes at start - 8), then controls, courses and classes. Newer and older Condes write the course header differently, see `courseAt()`.
- The number in the 2 bytes at offset 4 of a `.wcd` is the version of Condes: 10704 is 10.7.4, 11100 is 11.1. The Condes data begins at the class name `COCADBackgroundMap`, but a file without background maps does not have it; `condesStart()` then takes the end of the OCAD map. Tried with files from 10.7.4, 10.8.18 and 11.1.
- Control types: 0 control, 1 start, 2 crossing point, 4 finish.
- Control descriptions stand at the end of each control record in a `.wcd`: seven groups of a u8 number of symbols and two texts (`wcdDesc`). Group 1 is column C, 2 is D (a second feature is its second text), 3 E, 4 F, 5 G. Condes numbers F and G its own way: 11.1 is a bend, and the places are 12.1 to 12.14 with 12.14 for between. That numbering was checked against the map for one file; sizes and column H have not been seen, so anything unknown is left out and named in a message.
- The course length text in a `.wcd` can be out of date. `courseKm()` works it out from the controls.
- `.omap` and `.xmap`: XML format only. ISOM 2000 symbol numbers are mapped to ISOM 2017.
- An OCAD course setting project (`.ocd` with file type 1, `isProj`) has courses but no map. `cfOcad` reads it: objects with string type 1 are the controls (`Y` s, c or f, `a` the code, `c` to `h` the columns of the description, as in `11.204` = 11.2 to the east), parameter strings of type 2 are the courses. Only what a real file has shown is read. Forks, map exchanges, sizes in the description and classes are not; a course with an unknown part gets a warning.
- Two files at once (`openMany`): one is the map, the others have the courses (a project, or a `.wcd` or `.omap` with courses). `cfFit` moves them by the georeferences and refuses courses that lie outside the map. `cfPut` adds them as one edit, so they are saved with the map file and can be undone. The same file again adds nothing; a changed one asks. A project opened alone goes onto the open map, or asks for its map (`cfLone`).
- Files are recognised by content, not name, because phones may add `.txt`. A file starting with `{` is a routes file.

## Files RouteLab writes

- The opened file is never changed. The result is read back and compared before it is handed out.
- `.wcd` (`wcdWrite`) is patched, never rebuilt: controls and courses are two counted, untagged lists, so records can be added without disturbing class numbers. No change gives an identical file. `W_TPL` holds patterns for a new control and course, with dummy places.
- A `.wcd` also has a list of course lines in front of the controls (u32 count, then records with the codes and places of both ends). `wcdLegs` keeps those places and codes up to date. A leg without a record is normal. Each point has a number: 1 when the line is drawn to the next point, 0 when that piece is cut away. `wcdLegs` writes gaps in lines this way, and `parseCondes` reads them. A leg with a bend made in Condes is left as it is.
- A control circle in a `.wcd` is 36 pieces of 10 degrees, one bit each, from east and against the clock. A set bit is cut away. `wRing*` read and write them, so a gap in a circle is rounded to whole pieces in Condes.
- Not written to `.wcd`: changed control descriptions (the file keeps the ones made in Condes), first aid, refreshments, forbidden routes, crossing sections, registration marks. The save dialog says so.
- Condes 10.7.4 differs in two ways: a course can carry its own page setup behind its data (`W_PAGE` to `W_PEND`, with the number of the course in it), and a control has 4 bytes less in each of its eight number settings, so the pattern for a new control is shortened. Forbidden areas cannot be added when the file has no `CCondesCourseElement`; saving then stops with a message. Changed files have not been opened in Condes 10, and the save dialog says that too.
- `.omap` (`omapWrite`): a map part of its own with symbols named "RouteLab ...", objects tagged `routelab`.
- `.ocd` (`ocdWrite`): appended objects with the map's own 701 to 713 symbols. A drawing only, not OCAD course setting data.
- Checked by opening in Mapper 0.9.5: `.omap` and `.ocd`. Not yet checked: `.wcd` in Condes, `.ocd` in OCAD.
- Inside a Claude artifact, downloads refuse map files, so they are packed in a `.zip`, which RouteLab can also open.

## Saved on the device

Keys keep the app's old name, `wcdviewer`, so that saved work still opens.

- `localStorage`: `wcdviewer.routes.<file>`, `.courses.<file>`, `.hard.<file>` (forest hardness), `.checkok.<file>` and more. `<file>` is name and size.
- `IndexedDB`: `wcdviewer` (recent maps, height models), `wcdviewer.versions` (versions, never changed or deleted), `wcdviewer.mapping` (fieldwork, scans).
- A new version of a file with the same name takes over the routes: `findPrev()` and `migrate()`.
- Never put classes on the course objects: `edHash()` covers those, and saved course edits would be dropped. Read them with `clsOf(co)`.
- Class names are shown in English (M21, W21) or, with `settings.names` = `da`, in Danish (H21, D21). `clsName(n)` does this for showing only. The keys of `RUN_CLS`, saved data and names read from a file stay as they are, also when saving. A new name typed in the app is kept in the language shown.

## A new, empty map

- "New map" on the front page and in File opens the window `#nw` (`nwOpen`, block "A NEW, EMPTY MAP"). `nwOmap` writes an `.omap` text with a whole IOF set and no objects, and `openAny` opens it like any other file.
- A map without objects has no extent, so its size stands in the notes of the file ("RouteLab map area: 3000 x 2000 m", `NW_NOTE`). `readOmap` reads it into `MD.area`; the Map tab draws it as a dashed frame. Such a map opens in the Map tab as long as it has no controls.
- With coordinates the map gets UTM and magnetic north up: `nwUtm`, `nwDecl` (World Magnetic Model 2025, the same numbers as `automap/automap/north.py`; replace both in 2030). `nwZone` keeps Denmark and south-west Norway in zone 32.
- `nwName` gives every new map a name of its own, because fieldwork, scans and versions are found by name.
- `nwOcd` writes such a map, or any `.omap` with an IOF set, as `.ocd`: an empty OCAD 12 file (`nwBlank`), then the usual `mtOcdOut` with the whole set (`iofAll`). It swaps the globals of the open map while it works and puts them back. Texts and courses are left out.
- A picture can be laid on an empty map by a known distance (`mtLineUp`, sheet -1).

## Maps from laser data

- The window is the block "MAPS FROM LASER DATA". It loads `gen/run.mjs` (from `generator/`) when it opens, so `index.html` alone, without `gen/` beside it, cannot make maps.
- `laz.mjs` and `las.mjs` read the `.laz` pieces in several workers with laz-perf. `make.mjs` runs AutOmap in Python (Pyodide) in a worker. `net.mjs` runs the neural network with ONNX Runtime, on the graphics card if its answer matches the processor's on a test square.
- `automap.pipeline.steps()` is a generator that asks for what differs: the point cloud layers, the network and OpenStreetMap. `generate()` answers on a computer, `automap/web.py` in the browser. The rest is the same code, so change maps there, not in the page.
- Results may differ a little from the computer because the network's weights are stored at half size. Checked on one tile: the same objects.
- Everything in `gen/` is a plain file, because some hosts do not serve packed ones. `tools/native.txt` lists the compiled parts of the libraries that are taken. If AutOmap starts to use another part, add it there.
- At most 1.5 km² at a time (`GN_MAX`), because of memory. The area is rounded out to whole metres.
- Test hook: `__gen`. Test: `node tests/generator/make.mjs <file.laz>`.

## Route analysis

- `analyse()` samples a route every 5 m: terrain from the ISOM symbols, contours crossed, sidehill, streams and barriers.
- Time = length / (pace x terrain factor) + climb + a cost per contour off paths + sidehill. Factors are in `settings`. Pace, climb cost and terrain sensitivity depend on the class: always read them through `rp()`, not `settings`.
- A stream or ditch crossed off paths adds a fixed time: 3 s (304), 1 s (305) or 0.5 s (306) for M21, middle of the field. `streamSec()` scales it by pace x terrain sensitivity, at most double. These seconds are estimates, not fitted on GPS. Test: `t19.js`.
- Climb per leg is shown only as extra climb against the other routes of the leg. All routes of a leg share one net height change (`legNet()`).
- Up and down come from slope lines and closed rings (`contOrient`). The downhill direction of a slope line is `(-sin a, cos a)`. Always check changes here against real heights, not only for self-consistency.
- Gaps in contours up to 30 m are closed for the calculation (`bridgeContours`). Going out and back over one contour within 5 m does not count (`tickHeights`). A form line is half a contour.
- With a height model (GeoTIFF or ESRI ASCII in UTM), real heights are used instead.

## Route finder

- `autoRoutes()`: A* on a grid of seconds per metre plus the exact path network, then straightened and passed to `analyse()`.
- Alternatives are searched with a penalty near earlier routes, then once more without it inside their own corridor (`autoPolish()`), so that they keep to good paths.

## Where the speeds come from

- Fitted on leg times from four public races in 2026 with GPS tracks on o-track.dk: 870 tracks and 14,349 legs. The scripts are in `tools/gps-fit/`. They download to `/tmp/gps`, and no tracks are kept here.
- Error on legs left out of the fit: 11.1 %. Which of two route types was faster: 78 % right.
- The split between path sizes is an estimate. Only narrow paths against wide roads was measured.
- Sprint speeds were fitted apart, see "Sprint maps (beta)".
- Free 30 m height models see tree tops and cannot be used for slopes in forest.

## Counterflow, course check, relays

- Counterflow compares one path per leg across all courses, and leaves out places where either runner is on a path.
- Course check (`sg*`): a control used on other courses is never moved, and no control comes within 30 m of another, or 60 m at a similar feature.
- Relays (`rlBuild`): what lies between the controls that all chosen courses share is a fork.

## Control descriptions

- Kept on the control: `d = {C,D,E,F,G,H}`, and `Z` (way to the finish) on a finish. Symbols are in `DSC`, with Purple Pen's numbers from the 2004 edition. The comment above `DSC` says how they relate to the 2024 edition. Saved work uses these numbers: never change them.
- Lines across the sheet (taped route, mandatory crossing, map exchange, map flip, way to the start) are kept per course in `co.ins`, with the leg as the key.
- `dsDraw` draws the sheet for the screen and for PDF, with thick and thin lines as in the sample of the specification.
- Crossing, junction and between need two features: the picker fills column E with the feature of column D when it is empty.

## Menus at the top left

- `MENUS` holds File, Edit, View, Tools and Help. Each menu is a function that returns its items when it is opened: `[name, shortcut, what it does, can be used now, is on]`, or `0` for a line between groups. `mTile` makes an item from a button in the left column, `mKey` one that presses a shortcut key.
- The row lies in `#top`, so the map keeps its height; the open menu (`#mdrop`) lies over the map. On the phone the row is at the top of the "Menu" box, without Tools and shortcuts.
- A new shortcut goes in three places: the key handler, `KEYS` (the list under Help) and the menu item.

## Showing and hiding course symbols

- The button "Show" (`#symb`) in the Courses tab opens the list `#syms`: forbidden areas, crossing points, comments and so on. The Routes tab has no button or key for it, but follows the choice. Hiding changes only what is drawn, not the route times.

## Undo and shortcut keys

- `undoAny(re)` undoes or redoes the last change in the open tab: `mtUndo` (Map), `edUndo` (Courses) or `rtUndo` (Routes). Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z, Z, the buttons and the Edit menu all call it.
- Routes: `autosave()` and `updateLabel()` call `rtNote()`, which compares the routes, heights, classes and OK marks with the last look and keeps the earlier state when they differ. A new kind of change in Routes only needs to end in `autosave()`. `rtReset()` empties the list when a map is opened.
- In the key handler `press(id)` uses a button only when it can be seen, `go(id)` also when the open tab does not show it.
- Keys are read by the sign they give (`e.key`), so they follow the keyboard's language.

## Gaps in circles and lines

- `gaps = [{x, y, r, on}]`: small round erasers at fixed places on the map. `on` is the one circle (`45`) or line (`45>46`, in every course that has it) that is cut; what crosses there stays whole. A gap without `on`, from older versions, cuts everything it touches. `gpOutline` and `gpLine` work out what is left each time, so a gap stays in place when a control moves and has no effect once nothing passes it.
- Course lines stop 0.35 of the circle's radius before the symbols, as in Condes (`legSp`). They are never cut automatically at numbers, circles or other lines.
- A tap cuts 0.17 of the circle's radius to each side, about 20 degrees of a circle. After Smaller or Larger the next tap uses that size.
- Circles are measured at their print size, `crR()`. One drawn larger, as when the map is zoomed out, gets its gaps in the same directions.
- Used on the screen, in print, in `.omap` (the list is a tag on the first object) and in `.ocd` (cut lines). Gaps in lines and control circles are also written to `.wcd`.
- `gpSel` picks the gaps that apply to one circle or line.
- As in Condes, a start or a finish cannot be cut.
- Dragging along a line or circle with the scissors (`gpDown`, `gpDrag`, `gpDrop`) makes one longer gap, also with `on`. `gpSpan` gives the stretch it takes away now. Its ends can be dragged, and cuts that meet on the same line are joined.

## Round menu and tool icons

- `qmShow` draws the menu; `qmCourse`, `qmRoutes` and `mtTab.menu` choose its tools from what was pressed. It opens on right click, or when a finger is held still for half a second (`qmHold`).
- While something is being drawn in the Map tab a right click finishes the drawing instead (`mtTab.hold`).
- `IC` holds the icons, drawn for RouteLab. The buttons in the Courses tab and the menu share them.

## Centring controls

- Functions `ct*`. `ctLook(q, d)` finds the map feature that a description `d` names near a place `q`, and says how far off it is. `ctOf(code)` does it for a control and adds whether it may be moved.
- `CT_SYM` goes from description number to map symbols, `CT_SAY` the other way. Point features: the symbol's own point. Short lines and small areas: the middle. Long lines: the closest point. Junctions and crossings: where the lines meet. Column G picks the side, part, corner, tip or end.
- Hills and depressions are closed contours, also when they are drawn in pieces. Spurs and re-entrants are the line through the bends of the contours, so they get 5 m instead of 0.2 mm on the map.
- Without a description the nearest feature within about 10 m is a guess, and is never part of "Centre all".
- A control that several courses use is never moved by these buttons. It can be placed by hand with Move.
- Not found on the map: saddle, terrace, broken ground, narrow passage, firm ground, copse, charcoal burning ground. "Upper part", "lower part" and "foot" do not change the centre.

## Map tab

- `MD` holds the objects of the opened file and is never changed. `FW` holds the fieldwork: new objects, corrected copies and a list of hidden objects.
- Drawing: `mtHow()` is point by point, curve, freehand, rectangle or circle (`mtShapePts`). Freehand only has a key (Q) and is what a pen does.
- Curve: `mtCurve` puts handles on the tapped points so that the line runs smoothly through them. A point with `cv` has a curved piece leading to it, so straight and curved pieces can follow each other in one line. The result is ordinary Bezier points, which all file formats keep.
- Course symbols: `drawOv` leaves courses, their symbols, comments and routes out of this tab. Symbols 7xx of the map file (`mtCrs`) are not offered or picked, and colours that only they use (`mtCrsCols`) are not shown. Nothing is removed from the file.
- Other tools (`mtTool`): select, turn, measure.
- Symbol window: `mtPaneSym`. It is only built again when `mtSymKey()` changes. The colours are a page of their own (`mtPaneCol`, `mtColRows`). Hiding a colour sets a class on its group in the drawing (`mtColDraw`), only in this tab; the file, field sheets and prints keep every colour. Symbols with all colours hidden cannot be picked or snapped to (`mtSymHid`).
- IOF symbol sets: `IOF` holds all map symbols of ISOM 2017-2, ISSprOM 2019-2, ISMTBOM 2022 and ISSkiOM 2019 (no course symbols). The data is the text in `<script id="iofdata">`: JSON, gzip, base64, made by `tools/make_symbol_sets.py`. `iofReady` must be awaited before a map is read. Symbols the map lacks have keys such as `ismtbom:819`, so that numbers with different meanings in two sets do not mix. `iofJoin` finds the map's own symbol for each one, `iofCols` its colours (matched in printing order), `iofSize` the size for the map's scale.
- When saving, `iofPlan` adds only the symbols and colours that were drawn with: `iofOmap` for `.omap`, `iofOcd` for `.ocd` and `.wcd`. New `.omap` colours need `<spotcolors>` when the file has spot colours, or Mapper hides them. New `.ocd` symbols need an icon.
- After a map edit, set `AN=null; anGeo={}`, or the analysis uses the old map.
- Routes after a map edit: `mtChanged` works out all numbers again. `mtDiff` gives boxes around what changed, and `staleLegs` queues the legs whose search area (`autoMargin`) meets one, when they have automatic routes or had none that was passable. `edWork` searches them in the background; it waits while the Map tab is open. Drawn routes keep their line. The switch Live (Courses tab) turns this off too.
- Boxes not searched yet are kept in `localStorage` (`wcdviewer.refind.<file>`), so that closing the page leaves no old routes behind. `rtSwap` puts the new routes into every undo step of the Routes tab; an undo step of the Courses tab knows how many changes the map had (`g`) and queues what came later.

## Backgrounds to draw from

The block "BACKGROUNDS TO DRAW FROM" in `app.src.html` (functions `bg…`) lays files under the map in the Map tab. The files stay in the browser (IndexedDB, with the scans, per map) and are never part of the saved map or of a version.

- **Reading:** pictures, TIFF and GeoTIFF (UTIF), PDF (pdf.js), SVG, DXF, SHP with DBF and PRJ, GeoJSON, KML/KMZ, GPX, world files, and `.zip` with any of them. DWG is not read: the app asks for DXF. `lib/` holds pdf.js and UTIF next to the page, 3.2 MB, and is loaded only when such a file is opened. The PDF worker runs in the page itself (`globalThis.pdfjsWorker`), because an artifact may refuse a worker.
- **Two kinds:** a picture, or vector data in layers (`s.v.L`). Lines of a PDF are read as vector data too, so its lines can be snapped to and drawn.
- **Placing:** files with known coordinates go in place when the map has coordinates: UTM, DKTM, Kp2000, SWEREF 99, web Mercator and degrees. Others are placed by hand: move, turn, size, matching places, a known distance, or the scale of the drawing (read from the text of the PDF when it is there).
- **Drawing:** "Draw as…" makes a whole layer into objects. Trace (K) takes the line or area at the pointer: vector data as it is, pictures by colour (`bgFill`, `bgFollow`). Snap also catches the background.
- **Walls:** `bgWalls` works on a raster. Solid walls: what is thick enough. "Walls are two lines": the narrow rooms between two lines are filled. The middle lines (`bgGraph`) become walls, straight and at right angles when chosen; windows are closed, doorways stay open; stairs are found as rows of parallel lines; small filled dots are pillars. What borders the outside (`bgOutside`) is an outer wall. The result is a preview, and one step of undo.
- **Limits:** tried on made-up plans only. The program cannot see which way stairs lead (all become 1206, up), and door arcs, furniture and measurement lines can turn into walls or gaps.

## Impassable things

- A symbol whose number is unknown counts as impassable when its name in the map's own symbol list says so (`namedBar`): the same number can be a barrier on one map and only drawing on another. Not for ISOM 2000 maps.
- Lines are in `A.bar` (category 20), the outlines of areas in `A.edge`. Both are tested exactly, in the analysis (`analyse`) and in the search (`segCost`), so a thin cliff cannot be missed between two samples.
- `lineCat` and `areaClass` say what a symbol number means. An unknown part of an impassable symbol (`307.0`, `301.4`) counts as the symbol itself, so a map with its own numbering is not read as open ground.
- A path opens a barrier only where the path itself goes over it (`passes`, within `PASS_R`). A path beside a fence opens nothing. Forbidden areas and buildings stay closed on paths too. Crossing points from the course open 12 m, never buildings.
- Barriers drawn in pieces with a slit under `BAR_GAP` are closed (`closeBars`).
- A control may stand at a cliff or building: the search first allows only the last 2 m (`CTL_NEAR`), and 8 m (`CTL_FREE`) when that gives no route. A route that crosses something is never offered; a leg may have none.
- `badRoutes` searches automatic routes again that cross something when a file is opened. Drawn routes are only marked "Not passable".
- Boundary lines (708) block only with the setting for it.

## Maps the route finder is not made for

Speeds and rules are those of running in the forest. `runKind()` gives '' for a forest map, else `issprom`, `ismtbom` or `isskiom`, from the name of the symbol set, the symbols, and last the scale. Then `rkCard` puts a warning on top of the lists with routes or times, `rkTag` marks each time, and `rkPill` labels the map in Routes. Sprint, MTBO and indoor routes are betas with a softer warning of their own (`SP_NOTE` for sprint). When routes for one of these maps are proven, take that set out of `RK` and let `runKind()` return '' for it, and change the texts on the front page, in New map and in the README.

**MTBO (beta).** Mountain bike maps have their own block, "MTBO ROUTES" (names `mb*`, asked for with `mbOn()`). The search and `analyse()` are those of the forest; only what they read is different: `MB_LINE` and `MB_AREA` (what the symbols of ISMTBOM 2022 and 2010 mean), the `mb*` classes in `DEF_CLS` (riding speeds) and `MB_RUN` (riders, elite only: M21 and W21). The ground off the tracks is closed unless the map allows riding there or Settings allow pushing. A zigzag line (716, 711) closes the track it runs along (`mbShut`). Speeds per track class are the middle of the ranges in the specification. The riders' speeds and the cost of climb are estimates, not measured, so the warning stays (`MB_NOTE`). Not read: one-way tracks (841) and obstacles on a track (717).

## Sprint maps (beta)

- Block "SPRINT ROUTES" (names `sp*`, asked for with `spOn()`). `spBuild` makes one raster of the whole map, 0.33 m per cell (at most 12 million cells): what blocks (`SP_BLOCK`, `SP_WALL`) and what one runs on (`SP_AREA`, `SP_LINE`, classes in `SP_CLS`). Things that cost time to get over are in `SP_CROSS`. `SP_OLD` translates the numbers of ISSOM 2007.
- `spRoutes` cuts a window around the leg and searches with `inFind`, the search for indoor maps, so that corners cost time. The window grows until no faster way can lie outside it. The extra fields `v`, `tc`, `an`, `rad`, `dry`, `same` and `pull` of the window change `inFind` for sprint only. After a change there, run `t22.js` as well.
- `pull` tightens a line from both ends. `spHit` looks at every cell a line touches. `analyse()` looks at samples only, so a pulled line always passes there too. `spSame` drops a line as "the same way" when less than 2 m² of blocked ground lies between it and another.
- Speeds come from the leg times of one race (about 2,400 legs). GPS is metres off between buildings, so it only told which way a runner took. The line and its length came from the map. Found: grass as fast as paved within 5 %, trees and green clearly slower, paving 1.07 times the pace of a forest road, no slowing in narrow places. A corner of 90° costs 1 to 8 m of flat running, depending on how it is fitted: 4 m is used (`spC` in Settings).
- Estimates, not measured: water, obstacles, stairs, low walls and fences.
- Check on the same race: half of the runners took the way RouteLab calls fastest, three of four took one of the ways it shows. The speeds were fitted on that race, so this is no independent test. The warning stays until other races are checked.
- Not known to the search: levels at bridges, one-way or closed streets not on the map, and on which side of a wall a control hangs (`SP_FREE`: nothing blocks within 2.5 m of a control).

## Indoor maps (beta)

- Symbols: `isinom` in `iofdata`, made by `python3 tools/add_indoor_set.py app.src.html`. Run it again after `make_symbol_sets.py`. Numbers have four digits, so code that reads three digits must check that no fourth follows. Sizes and colours not given as text in the IOF's wiki are estimates.
- All floors lie beside each other on one sheet, turned the same way. `inLinks` pairs stairs up (1206) and down (1207): first lines drawn with 1299 (our own symbol, never printed), then the letter beside them (1221), then their place, because the way from a staircase to itself on the next floor is the same for all stairs of two floors. Stairs that fit nowhere are marked "?" and not used.
- `inBuild` makes a raster of 0.2 m (coarser above 3 million cells): what blocks, what lies on the floor, and how wide the place is. Width is the largest circle without walls that covers the cell; doors are found apart, as gaps between two wall ends. Without a drawn runnable area (1203), everything inside the outer walls counts, and openings up to 3 m are doors.
- `inFind` is A* with 8 headings, so that a corner costs time, led by the time left without corners. `inRoutes` gives up to three routes; the ground and stairs of those found get dearer for the next. `inAnalyse` works out the time of any line, also those drawn by hand.
- A piece of a route between two linked stairs is a jump (`inJump`): drawn dashed, not counted in the length, and it costs seconds per floor.
- Every number is an estimate: `IN_W`, `IN_T`, `IN_CROSS`, and `inC`, `inUp`, `inDown` in Settings (0.9 s for a 90° corner, 7 s up, 5 s down for M21, middle of the field). The corner was measured outdoors on sprint maps, with a large uncertainty. The warnings (`RK.isinom`) stay until times are checked indoors.
- Not done: lifts are never used, compulsory crossings (1772 to 1774) are ignored, passages in two levels (512.3) count as normal floor, letters are read but cannot be drawn, and the course check and counterflow are off.

## Tests

The tests need a map of your own, which must stay outside the repository:

```
npm run build
cd tests/map-tab && mkdir -p shots
CHROME=/path/to/chrome node t2.js /path/to/map.wcd name
```

- `t2.js` draw, edit, undo and save. `t8.js` shortcuts and undo in all three tabs. `t11.js` curves, right angles, and no course symbols in the Map tab. `t5.js` touch. `t9.js` print layouts and their PDF (needs `pdfinfo`). `t10.js` older layouts, copying them, the frame by touch. `t7.js` shapes, turning, measuring and colours. `t6.js` route times after a map change, versions, scans.
- `t12.js map set tag` draws every symbol of an IOF set, saves, opens again and takes a picture before and after. `t13.js map pc|phone tag` chooses sets, searches and draws.
- `t14.js map.ocd courses.ocd pc|phone tag` opens a map and an OCAD course setting project of the same area together, again, and one after the other.
- `t18.js pc|phone [set]` makes new maps, draws every symbol, saves and opens `.omap` and `.ocd`, and lays a picture on an empty map. It needs no map of your own.
- `t26.js pc|phone folder` backgrounds: every file type, placing, tracing, walls. `python3 make_bg.py folder` makes its made-up files first (needs Pillow, numpy, reportlab, ezdxf, pyshp and pyproj). It needs no map of your own.
- `t3.js` takes a `_RouteLab.zip` from AutOmap. `t4.js` makes a field sheet and reads it back from a simulated scan and photo, and needs `pdftoppm` and Python with Pillow and numpy.
- `t15.js map.wcd pc|phone 1..6` routes after a map change. `t16.js map.wcd isom|issprom|ismtbom|isskiom|map|routes` impassable symbols and barriers.
- `t22.js pc|phone` indoor routes on a made-up building with three floors: linking stairs, doors, corners, one-way passages, warnings, PDF (needs `pdftoppm`), saving. It needs no map of your own.
- `t23.js pc|phone` route choices on a made-up mountain bike map. It needs no map of your own.
- `t24.js pc|phone` sprint routes on a made-up town. It needs no map of your own.
- `t21.js pc|phone` the warning on sprint, mountain bike and ski maps. It needs no map of your own.
- `t28.js [page]` the start screen on short phone screens: everything can be reached with a finger (needs no map).
- `t27.js map pc|phone` the RouteLab logo on prints (needs `pdftotext`).
- `mapper.sh` takes a screenshot of a file opened in OpenOrienteering Mapper.
- In the browser, `window.__wcdTest`, `window.__dem` and `window.__mt` give tests access to the app.

## Print layouts

- `layouts = {list, use}`: a layout is a page: paper, scale, frame of the map, texts and pictures, size and place of the descriptions. `use` points from a course, or from one class of a course (`course|class`), to a layout; without an entry the first layout counts. The fields are listed above `let layouts`. Stored with the course edits (`edDoc`), and once more per map name, so that a new version of the file keeps them. Not written to `.wcd`, `.omap` or `.ocd`.
- `lyClean` checks everything that is loaded, and turns the first form of layouts (one title, one text: `show`, `title`, `text`, `pos`) into `items`.
- The frame (`fr`, room to each edge of the paper in mm, `lyFr`) decides which part of the map is printed. The map itself is never changed. Without own values, `lyTop` leaves as much room above the map as the texts there need.
- `items` are title, course and class, scale, scale bar, texts, pictures and north arrow, each with its own typeface, size, colour and place. Texts may hold fields such as `{course}` (`LY_FLD`). What an item does not set comes from the layout.
- Pictures are kept once per device in IndexedDB (`wcdviewer.pics`) under the hash of their content; a layout holds the hash. `lyPicsOut` and `lyPicsTake` send them along with versions and routes files. `lyPicPdf` keeps a simple `.svg` as vector graphics and prints others as pictures.
- `lyJobs(co)` gives the pages of a course, one for each layout its classes use. `lyFrame` finds the print area: the place chosen by dragging (`own[course].a`, else `a`), or the middle of the course, moved aside when the descriptions would cover a control. `lyPage` puts course, items and descriptions on the page.
- The RouteLab logo (`mark`) is an item like the others: `markDraw` draws the logo of the start page with the name and the address. Without a place of its own, `markAt` puts it in a corner of the map, the lower ones first, away from the course, the descriptions and the texts. New layouts have it, and `lyClean` gives it once to layouts from before it existed (`mk`), so one that was taken off stays off. Without layouts the switch in the print window decides (`prLogo`, kept on the device). Description sheets and field sheets do not have it.
- Places are measured from the nearest edges of the page (`lyPin`, `lyAt`), so they still fit on another paper size.
- `openLayouts` is the window. Its preview runs the same `lyPage` as the PDF; `pdfShow` draws the pen's PDF commands on a canvas. A new command in `pdfPen` must be added there too. All changes in one visit are one step for undo.
- The typefaces are the PDF's standard ones (`PDF_FONT`), which are not embedded.
- In the print window "Same for all, chosen here" prints as before layouts existed.

## Vector graphics in the PDF

- `prVector` writes the map's drawing on the screen (SVG) as PDF commands, once for the whole file, as up to four parts that every page shows its own part of: `L` the map, `S` forbidden areas and other symbols, `C` comments, `U` the map's upper colours (only for the IOF way).
- `svgPdf` walks through the drawing. Fill patterns are not PDF patterns but single strips and dots cut to the area (`hatch`), so that no printer or viewer blurs them or shows seams. Strips are filled, not drawn as lines, because many programs widen thin lines on the screen. Letters that the PDF's own fonts lack become small pictures.
- A drawing element that `svgPdf` does not know makes it throw; the map is then printed as a picture (`prRaster`) and the print window says so. `prRaster` also makes the preview of the layouts. Field sheets are still pictures.

## Turning symbols and overprint

- A selected course symbol that can turn has a knob (`objKnob`); so has a point symbol in the Map tab. With a mouse, pressing and dragging while placing a symbol also turns it. Shift turns in steps of 15 degrees.
- Courses and course symbols are drawn in `#ovc`, mixed with the map by `mix-blend-mode: multiply` (overprint), and the PDF does the same. `setOverprint` switches both. It is off while zoomed far out, where numbers need their white edge.
- The print window has three choices for the purple (`o.purple`): overprint, under the black as the IOF recommends, or on top. For the IOF way, `prUpper` finds the place in the map's colours, and the PDF gets three layers: the map without its upper colours, the course, and the upper colours. Control numbers stay on top.

## Course symbols and ISOM 2017

- `crSize(scale)` holds the sizes of the course symbols in mm on paper; the screen, the PDF, `.omap` and the line ends in `.ocd` all use it. ISOM 2017-2 at 1:15 000: circle 5.0, start sides 6.0, finish 4.0 and 6.0, lines 0.35, numbers 4.0 high. Forest maps grow with the scale. Up to 1:5 000 the ISSprOM sizes hold: 6.0, 7.0, 5.0 and 7.0.
- `drawMarks` and `omapMarks`: forbidden area (709) with lines at 45 degrees in both directions, 0.2 wide, 1.2 centre to centre, edge 0.25; boundary (708) 0.7; crossing point (710) 0.6 inside; forbidden route (711) crosses of 3.0; first aid (712) 4.0 with arms of 1.33; refreshments (713) 3.5 high, 2.1 at the bottom.
- The widths in a `.wcd` are kept for saving but not drawn. Printing "under the black" puts 709, 711 and the numbers over the black (ISOM's upper purple), the rest under it.
- Saving an `.omap` again gives the symbols of an earlier save the present drawing (`redo`). `.ocd` uses the map's own symbols, and the lines end at their size.

## Ski routes (beta)

- On a ski map (`runKind()` = `isskiom`, asked for with `skOn()`) the same search and analysis run with other tables: block "SKI ROUTES", names `sk*`. The green tracks 801 to 805 and 813 are line categories 4 to 9; everything else is snow (`sko`), except prepared areas (808) and what may not be entered.
- `mulOf(c)` gives the speed share of a class for any kind of map, `clsAll(c)` its name and colour. The ski values are not in `settings.mult`, so they are never saved on a device and can be changed freely.
- `skRun()` has only M21 and W21. Women's classes get W21, all others M21.
- `pnCross()` joins tracks that cross in the middle of a line, except within 15 m of a bridge or tunnel (512).
- The speeds are guesses. Climb and descent come from one published study of cross-country skiing. Keep the warning (`rkHtml`) until they are measured.
- Not taken into account: compulsory tracks (the .2 symbols) and one-way arrows (841).
- Test: `tests/map-tab/t25.js`.
