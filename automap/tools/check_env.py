"""Print what AutOmap needs to know about this Python environment.
Run from the AutOmap_program folder:  python tools/check_env.py"""
import importlib
import sys

print('python', sys.version.split()[0], '-', sys.executable)
for name, mod in (('numpy', 'numpy'), ('scipy', 'scipy'), ('scikit-image', 'skimage'), ('opencv', 'cv2'), ('Pillow', 'PIL'),
                  ('scikit-learn', 'sklearn'), ('laspy', 'laspy')):
    try:
        m = importlib.import_module(mod)
        print(f'{name:13s} {getattr(m, "__version__", "?")}')
    except Exception as e:
        print(f'{name:13s} MISSING ({type(e).__name__}: {e})')
try:
    import laspy
    ok = [b.name for b in laspy.LazBackend if b.is_available()]
    print('LAZ reading  ', 'ok (' + ', '.join(ok) + ')' if ok else 'NOT available - pip install "laspy[lazrs]"')
except Exception:
    pass
try:
    import torch
    print(f'torch         {torch.__version__} (built for CUDA {torch.version.cuda})')
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        x = torch.randn(1024, 1024, device='cuda')
        print(f'GPU           {p.name}, {p.total_memory / 2 ** 30:.1f} GB - test calculation ok: {tuple((x @ x).shape)}')
    else:
        print('GPU           NOT visible to PyTorch - the neural network would train on the CPU')
except Exception as e:
    print(f'torch         MISSING ({type(e).__name__}: {e}) - only needed for the neural network')
