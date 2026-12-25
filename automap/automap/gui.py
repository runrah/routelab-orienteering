"""AutOmap desktop app: choose the data folder, press "Make map".

    python -m automap.gui          (Windows: double-click AutOmap.bat)

The window only collects the settings; the map is made by `python -m automap`
in a separate process, so a run can be stopped and a crash (out of memory ...)
never takes the window with it.  Everything the program prints is shown in
the log box.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__

APP_DIR = Path(__file__).resolve().parent.parent            # the folder that holds `automap`
LOGO_CANDIDATES = [APP_DIR / 'automap' / 'data' / 'logo.png', APP_DIR / 'logo.png', APP_DIR.parent / 'logo.png']
SETTINGS = Path(os.environ.get('APPDATA') or Path.home()) / 'AutOmap' / 'settings.json'
ADD_TYPES = [('Map data', '*.laz *.las *.zip *.dxf *.gpkg *.json *.osm *.tif *.tiff *.jpg *.jpeg *.png'),
             ('LiDAR', '*.laz *.las'), ('FOT / GeoDanmark / contours', '*.zip *.dxf *.gpkg'),
             ('OpenStreetMap', '*.json *.osm'), ('Images', '*.tif *.tiff *.jpg *.jpeg *.png'), ('All files', '*.*')]


def python_exe():
    """python.exe, also when the window runs under pythonw.exe (no console)."""
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe' and exe.with_name('python.exe').exists():
        return str(exe.with_name('python.exe'))
    return str(exe)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'AutOmap {__version__}')
        self._set_icon()
        self.minsize(820, 640)
        self.q = queue.Queue()
        self.proc = None
        self.extra = []                       # files added with "Add files..." (not in the data folder)
        self.preview_png = None
        self.t_start = 0.0
        self._build()
        self._load()
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.after(150, self._poll)
        self._scan()

    def _set_icon(self):
        """logo.png as the window / taskbar icon (top left of the window)."""
        for p in LOGO_CANDIDATES:
            if p.is_file():
                try:
                    self._icon = tk.PhotoImage(file=str(p))      # keep a reference
                    self.iconphoto(True, self._icon)
                except tk.TclError:
                    continue
                return

    # ------------------------------------------------------------------ layout
    def _build(self):
        pad = dict(padx=6, pady=3)
        root = ttk.Frame(self, padding=8)
        root.pack(fill='both', expand=True)
        root.columnconfigure(1, weight=1)
        self.v = {k: tk.StringVar() for k in ('folder', 'out', 'name', 'interval', 'scale', 'extent', 'index', 'symbols',
                                              'osm', 'device', 'osm_dist', 'overlap')}
        self.b = {k: tk.BooleanVar(value=True) for k in ('form', 'models', 'unet', 'preview')}

        r = 0
        ttk.Label(root, text='Data folder').grid(row=r, column=0, sticky='w', **pad)
        e = ttk.Entry(root, textvariable=self.v['folder'])
        e.grid(row=r, column=1, sticky='ew', **pad)
        e.bind('<FocusOut>', lambda _e: self._scan())
        ttk.Button(root, text='Browse...', command=self._pick_folder).grid(row=r, column=2, **pad)
        r += 1
        ttk.Label(root, text='LAZ tiles, FOT / GeoDanmark, contours, ortho photo, OSM files. Subfolders are included.',
                  foreground='#555').grid(row=r, column=1, columnspan=2, sticky='w', padx=6)
        r += 1
        ttk.Label(root, text='Extra files').grid(row=r, column=0, sticky='nw', **pad)
        box = ttk.Frame(root)
        box.grid(row=r, column=1, sticky='ew', **pad)
        box.columnconfigure(0, weight=1)
        self.lst = tk.Listbox(box, height=3, selectmode='extended')
        self.lst.grid(row=0, column=0, sticky='ew')
        side = ttk.Frame(root)
        side.grid(row=r, column=2, sticky='n', **pad)
        ttk.Button(side, text='Add files...', command=self._add_files).pack(fill='x')
        ttk.Button(side, text='Remove', command=self._remove_files).pack(fill='x', pady=(4, 0))
        r += 1
        self.found = ttk.Label(root, text='', foreground='#044')
        self.found.grid(row=r, column=1, columnspan=2, sticky='w', padx=6)
        r += 1
        ttk.Label(root, text='Output folder').grid(row=r, column=0, sticky='w', **pad)
        ttk.Entry(root, textvariable=self.v['out']).grid(row=r, column=1, sticky='ew', **pad)
        ttk.Button(root, text='Browse...', command=self._pick_out).grid(row=r, column=2, **pad)
        r += 1
        ttk.Label(root, text='Map name').grid(row=r, column=0, sticky='w', **pad)
        ttk.Entry(root, textvariable=self.v['name']).grid(row=r, column=1, sticky='ew', **pad)
        r += 1

        opt = ttk.LabelFrame(root, text='Settings', padding=6)
        opt.grid(row=r, column=0, columnspan=3, sticky='ew', **pad)
        for c in (1, 3, 5):
            opt.columnconfigure(c, weight=1)

        def combo(row, col, label, key, values, width=10, editable=False):
            ttk.Label(opt, text=label).grid(row=row, column=col, sticky='w', padx=4, pady=2)
            cb = ttk.Combobox(opt, textvariable=self.v[key], values=values, width=width,
                              state='normal' if editable else 'readonly')
            cb.grid(row=row, column=col + 1, sticky='w', padx=4, pady=2)
            return cb
        combo(0, 0, 'Contour interval (m)', 'interval', ['2.5', '5'])
        combo(0, 2, 'Scale 1:', 'scale', ['10000', '15000', '7500', '5000'], editable=True)
        combo(0, 4, 'Map area', 'extent', ['auto', 'laz'], editable=True, width=14)
        combo(1, 0, 'Index contours', 'index', ['auto', 'on', 'off'])
        combo(1, 2, 'OpenStreetMap', 'osm', ['auto', 'local', 'off'])
        combo(1, 4, 'Neural network on', 'device', ['auto', 'cuda', 'cpu'])
        ttk.Label(opt, text='OSM: auto = use the file in the data folder, else download it; local = only a file that is there; off = FOT only',
                  foreground='#555').grid(row=2, column=0, columnspan=6, sticky='w', padx=4)
        ck = ttk.Frame(opt)
        ck.grid(row=3, column=0, columnspan=6, sticky='w')
        for txt, key in (('Form lines', 'form'), ('Trained models', 'models'), ('Neural network', 'unet'), ('PNG preview', 'preview')):
            ttk.Checkbutton(ck, text=txt, variable=self.b[key]).pack(side='left', padx=8, pady=2)

        adv = ttk.LabelFrame(root, text='FOT + OpenStreetMap', padding=6)
        adv.grid(row=r + 1, column=0, columnspan=3, sticky='ew', **pad)
        ttk.Label(adv, text='Add an OSM road/path only where FOT has none within (m)').grid(row=0, column=0, sticky='w')
        ttk.Spinbox(adv, textvariable=self.v['osm_dist'], from_=0, to=30, increment=1, width=6).grid(row=0, column=1, padx=6)
        ttk.Label(adv, text='Draw lines closer than (m) once (0 = off)').grid(row=0, column=2, sticky='w', padx=(20, 0))
        ttk.Spinbox(adv, textvariable=self.v['overlap'], from_=0, to=15, increment=0.5, width=6).grid(row=0, column=3, padx=6)
        r += 2
        ttk.Label(root, text='Symbol file (optional .ocd)').grid(row=r, column=0, sticky='w', **pad)
        ttk.Entry(root, textvariable=self.v['symbols']).grid(row=r, column=1, sticky='ew', **pad)
        ttk.Button(root, text='Browse...', command=self._pick_symbols).grid(row=r, column=2, **pad)
        r += 1

        bar = ttk.Frame(root)
        bar.grid(row=r, column=0, columnspan=3, sticky='ew', pady=6)
        self.btn_run = ttk.Button(bar, text='Make map', command=self._run)
        self.btn_run.pack(side='left', padx=4)
        self.btn_stop = ttk.Button(bar, text='Stop', command=self._stop, state='disabled')
        self.btn_stop.pack(side='left', padx=4)
        self.btn_open = ttk.Button(bar, text='Open output folder', command=self._open_out)
        self.btn_open.pack(side='left', padx=4)
        self.btn_prev = ttk.Button(bar, text='Show preview', command=self._show_preview, state='disabled')
        self.btn_prev.pack(side='left', padx=4)
        self.prog = ttk.Progressbar(bar, mode='indeterminate', length=140)
        self.prog.pack(side='right', padx=4)
        r += 1
        self.status = ttk.Label(root, text='Ready.')
        self.status.grid(row=r, column=0, columnspan=3, sticky='w', padx=6)
        r += 1
        root.rowconfigure(r, weight=1)
        logf = ttk.Frame(root)
        logf.grid(row=r, column=0, columnspan=3, sticky='nsew', **pad)
        logf.columnconfigure(0, weight=1)
        logf.rowconfigure(0, weight=1)
        self.log = tk.Text(logf, height=12, wrap='none', state='disabled', font=('Consolas', 9))
        sy = ttk.Scrollbar(logf, command=self.log.yview)
        self.log.configure(yscrollcommand=sy.set)
        self.log.grid(row=0, column=0, sticky='nsew')
        sy.grid(row=0, column=1, sticky='ns')

    # --------------------------------------------------------------- settings
    DEFAULTS = dict(folder='', out='', name='', interval='2.5', scale='10000', extent='auto', index='auto', symbols='',
                    osm='auto', device='auto', osm_dist='8', overlap='3', form=True, models=True, unet=True, preview=True)

    def _load(self):
        d = dict(self.DEFAULTS)
        try:
            d.update(json.loads(SETTINGS.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            pass
        for k, var in self.v.items():
            var.set(str(d.get(k, self.DEFAULTS[k])))
        for k, var in self.b.items():
            var.set(bool(d.get(k, True)))

    def _save(self):
        d = {k: var.get() for k, var in self.v.items()}
        d.update({k: var.get() for k, var in self.b.items()})
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps(d, indent=1), encoding='utf-8')
        except OSError:
            pass

    def _close(self):
        if self.proc is not None and self.proc.poll() is None:
            if not messagebox.askyesno('AutOmap', 'A map is still being made. Stop it and close?'):
                return
            self._stop()
        self._save()
        self.destroy()

    # --------------------------------------------------------------- pickers
    def _pick_folder(self):
        p = filedialog.askdirectory(title='Folder with the downloaded data', initialdir=self.v['folder'].get() or None)
        if p:
            self.v['folder'].set(os.path.normpath(p))
            self.v['out'].set('')
            self.v['name'].set('')
            self._scan()

    def _pick_out(self):
        p = filedialog.askdirectory(title='Output folder', initialdir=self.v['out'].get() or self.v['folder'].get() or None)
        if p:
            self.v['out'].set(os.path.normpath(p))

    def _pick_symbols(self):
        p = filedialog.askopenfilename(title='OCD file to take the symbol set from', filetypes=[('OCAD map', '*.ocd'), ('All files', '*.*')])
        if p:
            self.v['symbols'].set(os.path.normpath(p))

    def _add_files(self):
        fs = filedialog.askopenfilenames(title='Add FOT, LAZ, OSM or image files', filetypes=ADD_TYPES)
        for f in fs:
            f = os.path.normpath(f)
            if f not in self.extra:
                self.extra.append(f)
                self.lst.insert('end', f)
        self._scan()

    def _remove_files(self):
        for i in reversed(self.lst.curselection()):
            self.extra.pop(i)
            self.lst.delete(i)
        self._scan()

    # ---------------------------------------------------------- what is found
    def _scan(self):
        folder = self.v['folder'].get().strip()
        if not folder or not Path(folder).is_dir():
            self.found.configure(text='')
            return
        self.found.configure(text='Looking at the folder ...')
        extra = list(self.extra)

        def work():
            try:
                from .pipeline import discover
                inp = discover(folder, extra=extra)
                txt = (f'Found: {len(inp.point_clouds)} LAZ/LAS, {len(inp.vectors)} FOT/vector, {len(inp.contours)} contour, '
                       f'{len(inp.images)} image, {len(inp.osm)} OSM file(s).  Map name: {inp.name}')
                self.q.put(('found', (txt, inp.name)))
            except Exception as e:                       # a scan problem must not stop the window
                self.q.put(('found', (f'Could not read the folder: {e}', '')))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ run
    def _command(self):
        folder = self.v['folder'].get().strip()
        if not folder or not Path(folder).is_dir():
            raise ValueError('Choose the data folder first.')
        cmd = [python_exe(), '-u', '-m', 'automap', folder]
        out = self.v['out'].get().strip()
        if out:
            cmd += ['-o', out]
        if self.v['name'].get().strip():
            cmd += ['--name', self.v['name'].get().strip()]
        interval = self.v['interval'].get().strip() or '2.5'
        if float(interval) not in (2.5, 5.0):
            raise ValueError('Contour interval must be 2.5 or 5 m.')
        cmd += ['--interval', interval]
        scale = self.v['scale'].get().strip() or '10000'
        int(scale)
        cmd += ['--scale', scale]
        ext = self.v['extent'].get().strip() or 'auto'
        if ext not in ('auto', 'laz'):
            if len(ext.split(',')) != 4:
                raise ValueError("Map area: 'auto', 'laz' or xmin,ymin,xmax,ymax")
        cmd += ['--extent', ext, '--index-contours', self.v['index'].get() or 'auto', '--device', self.v['device'].get() or 'auto']
        if not self.b['form'].get():
            cmd.append('--no-form-lines')
        if not self.b['models'].get():
            cmd.append('--no-models')
        if not self.b['unet'].get():
            cmd.append('--no-unet')
        if not self.b['preview'].get():
            cmd.append('--no-preview')
        if self.v['symbols'].get().strip():
            cmd += ['--symbols', self.v['symbols'].get().strip()]
        cmd += ['--osm', self.v['osm'].get() or 'auto']
        float(self.v['osm_dist'].get() or 8)
        float(self.v['overlap'].get() or 3)
        cmd += ['--set', f"osm_road_dist={self.v['osm_dist'].get() or 8}", '--set', f"road_overlap_m={self.v['overlap'].get() or 3}"]
        for f in self.extra:
            cmd += ['--add', f]
        return cmd, (Path(out) if out else Path(folder) / 'automap_output')

    def _run(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        try:
            cmd, out = self._command()
        except ValueError as e:
            messagebox.showerror('AutOmap', str(e))
            return
        self._save()
        self.out_dir = out
        self.preview_png = None
        self.btn_prev.configure(state='disabled')
        self._log_clear()
        self._log('> ' + ' '.join(f'"{c}"' if ' ' in c else c for c in cmd) + '\n')
        env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            self.proc = subprocess.Popen(cmd, cwd=str(APP_DIR), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         creationflags=flags)
        except OSError as e:
            messagebox.showerror('AutOmap', f'Could not start Python: {e}')
            return
        self.t_start = time.time()
        self.btn_run.configure(state='disabled')
        self.btn_stop.configure(state='normal')
        self.prog.start(12)
        self.status.configure(text='Working ...')
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc):
        for raw in iter(proc.stdout.readline, b''):
            self.q.put(('line', raw.decode('utf-8', 'replace')))
        proc.wait()
        self.q.put(('done', proc.returncode))

    def _stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            self.status.configure(text='Stopping ...')

    def _open_out(self):
        p = getattr(self, 'out_dir', None) or (Path(self.v['out'].get()) if self.v['out'].get() else None)
        if p is None and self.v['folder'].get():
            p = Path(self.v['folder'].get()) / 'automap_output'
        if p is None or not Path(p).exists():
            messagebox.showinfo('AutOmap', 'The output folder does not exist yet.')
            return
        self._open(p)

    @staticmethod
    def _open(p):
        p = str(p)
        if hasattr(os, 'startfile'):
            os.startfile(p)                                   # Windows
        else:
            subprocess.Popen(['xdg-open', p])

    # -------------------------------------------------------------- preview
    def _show_preview(self):
        if not self.preview_png or not Path(self.preview_png).exists():
            return
        try:
            from PIL import Image, ImageTk
            Image.MAX_IMAGE_PIXELS = None
            im = Image.open(self.preview_png)
            im.draft('RGB', (1400, 1000))
            im = im.convert('RGB')
            im.thumbnail((1200, 900))
        except Exception as e:
            self._open(self.preview_png)
            self._log(f'(preview opened outside the program: {e})\n')
            return
        w = tk.Toplevel(self)
        w.title(Path(self.preview_png).name)
        if getattr(self, '_icon', None):
            w.iconphoto(False, self._icon)
        ph = ImageTk.PhotoImage(im)
        lab = ttk.Label(w, image=ph)
        lab.image = ph
        lab.pack()
        ttk.Button(w, text='Open full size', command=lambda: self._open(self.preview_png)).pack(pady=4)

    # ------------------------------------------------------------------ log
    def _log(self, s):
        self.log.configure(state='normal')
        self.log.insert('end', s)
        self.log.see('end')
        self.log.configure(state='disabled')

    def _log_clear(self):
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == 'line':
                    self._log(val)
                    s = val.strip()
                    if s:
                        self.status.configure(text=s[:140])
                        if s.startswith('Wrote ') and s.endswith('_preview.png'):
                            self.preview_png = s[len('Wrote '):]
                elif kind == 'found':
                    txt, name = val
                    self.found.configure(text=txt)
                    if name and not self.v['name'].get().strip():
                        self.v['name'].set(name)
                elif kind == 'done':
                    self.prog.stop()
                    self.btn_run.configure(state='normal')
                    self.btn_stop.configure(state='disabled')
                    dt = time.time() - self.t_start
                    if val == 0:
                        self.status.configure(text=f'Done in {dt:.0f} s.  Output: {self.out_dir}')
                        if self.preview_png and Path(self.preview_png).exists():
                            self.btn_prev.configure(state='normal')
                    else:
                        self.status.configure(text=f'Stopped or failed (exit code {val}). See the log.')
        except queue.Empty:
            pass
        self.after(150, self._poll)


def main():
    App().mainloop()


if __name__ == '__main__':
    main()
