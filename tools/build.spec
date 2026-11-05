# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import jieba_fast

_repo_root = Path(SPECPATH).resolve().parent
_jieba_dir = Path(jieba_fast.__file__).resolve().parent
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto', 'uvicorn.loops.asyncio', 'uvicorn.protocols', 'uvicorn.protocols.http', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.http.h11_impl', 'uvicorn.protocols.websockets', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan', 'uvicorn.lifespan.on', 'uvicorn.lifespan.off', 'email.mime.text', 'email.mime.multipart', 'pydantic', 'pydantic.deprecated.decorator', 'ijson.backends', 'ijson.backends.python', 'ijson.backends.yajl2_c', 'PIL.Image', 'PIL.ImageOps', 'orjson', 'app.main', 'app.server', 'app.api', 'app.api.reports', 'app.api.jobs']
hiddenimports += collect_submodules('app')


a = Analysis(
    [str(_repo_root / 'tools/entry.py')],
    pathex=[str(_repo_root)],
    binaries=[],
    datas=[(str(_repo_root / 'app/core/resources/baidu_stopwords.txt'), 'app/core/resources'), (str(_repo_root / 'web/dist'), 'web/dist'), (str(_repo_root / 'templates'), 'templates'), (str(_jieba_dir / 'dict.txt'), 'jieba_fast')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['paddleocr', 'paddle', 'paddlepaddle', 'paddlex', 'cv2', 'matplotlib', 'pandas', 'scipy', 'IPython', 'tkinter', 'PyQt5', 'PySide6', 'PyQt6', 'playwright', 'patchright', 'selenium', 'notebook', 'jupyter', 'jupyterlab', 'nbformat', 'pytest', '_pytest', 'torch', 'transformers', 'sklearn', 'numba', 'llvmlite', 'sympy', 'tensorflow', 'chromadb', 'onnxruntime', 'modelscope', 'numpy', 'pandas', 'imageio', 'imageio_ffmpeg', 'nltk', 'babel', 'Crypto', 'cryptography', 'lxml', 'grpc', 'kubernetes', 'sqlalchemy', 'jieba', 'openai._extras', 'sounddevice', '_sounddevice_data', 'watchfiles', 'yaml', 'Pythonwin', 'pythonwin', 'win32com', 'pywintypes', 'pywin32_bootstrap', 'pythonnet', 'clr_loader', 'clr', 'PIL.AvifImagePlugin', 'PIL._avif', 'tzdata', 'zstandard'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GroupReport',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='GroupReport',
)
