# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['uvicorn.logging', 'uvicorn.loops', 'uvicorn.loops.auto', 'uvicorn.loops.asyncio', 'uvicorn.protocols', 'uvicorn.protocols.http', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.http.h11_impl', 'uvicorn.protocols.websockets', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan', 'uvicorn.lifespan.on', 'uvicorn.lifespan.off', 'email.mime.text', 'email.mime.multipart', 'pydantic', 'pydantic.deprecated.decorator', 'ijson.backends', 'ijson.backends.python', 'ijson.backends.yajl2_c', 'PIL.Image', 'PIL.ImageOps', 'orjson', 'app.main', 'app.server', 'app.api', 'app.api.analysis', 'app.api.plans', 'app.api.system']
hiddenimports += collect_submodules('app')
hiddenimports += collect_submodules('tiktoken_ext')


a = Analysis(
    ['{{REPO_ROOT}}/tools/entry.py'],
    pathex=['{{REPO_ROOT}}'],
    binaries=[],
    datas=[('{{REPO_ROOT}}/app/deliver/ai_data', 'app/deliver/ai_data'), ('{{REPO_ROOT}}/app/napcat/plugin', 'app/napcat/plugin'), ('{{REPO_ROOT}}/app/napcat/NAPCAT-LICENSE', 'app/napcat'), ('{{REPO_ROOT}}/app/ingest/data', 'app/ingest/data'), ('{{REPO_ROOT}}/app/measure/toolkit/resources/baidu_stopwords.txt', 'app/measure/toolkit/resources'), ('{{JIEBA_FAST_DIR}}/dict.txt', 'jieba_fast')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['paddleocr', 'paddle', 'paddlepaddle', 'paddlex', 'cv2', 'matplotlib', 'pandas', 'scipy', 'IPython', 'tkinter', 'PyQt5', 'PySide6', 'PyQt6', 'playwright', 'patchright', 'selenium', 'notebook', 'jupyter', 'jupyterlab', 'nbformat', 'pytest', '_pytest', 'torch', 'transformers', 'sklearn', 'numba', 'llvmlite', 'sympy', 'tensorflow', 'chromadb', 'onnxruntime', 'modelscope', 'numpy', 'pandas', 'imageio', 'imageio_ffmpeg', 'nltk', 'babel', 'Crypto', 'cryptography', 'lxml', 'grpc', 'kubernetes', 'sqlalchemy', 'jieba', 'openai._extras', 'sounddevice', '_sounddevice_data', 'watchfiles', 'yaml', 'Pythonwin', 'pythonwin', 'win32com', 'pywintypes', 'pywin32_bootstrap', 'pythonnet', 'clr_loader', 'clr', 'PIL.AvifImagePlugin', 'PIL._avif', 'tzdata'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GroupRecap',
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
    icon=['{{REPO_ROOT}}/app/branding/grouprecap.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='GroupRecap',
)
