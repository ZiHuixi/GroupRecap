# -*- coding: utf-8 -*-
"""GroupRecap 打包脚本（PyInstaller onedir）。

用法（在本文件所在目录的上一级，也就是 repo/ 下执行）：

    python tools/build.py                # 正式构建（带控制台窗口：双击弹出黑窗，显示地址）
    python tools/build.py --windowed     # 无控制台构建（只在特殊场合用，没有窗口可关）
    python tools/build.py --no-zip       # 只出目录，不压 zip
    python tools/build.py --keep         # 不清 dist/build，增量重打

产物：
    dist/GroupRecap/GroupRecap.exe           可双击的主程序
    dist/GroupRecap/web/dist/              前端静态资源（必须在 exe 同级，见下方说明）
    dist/GroupRecap/templates/             报告模板（同上，必须在 exe 同级）
    dist/GroupRecap-v<version>-win64.zip   整个 GroupRecap 目录的压缩包

为什么 web/dist 与 templates 要单独摆到 exe 同级：
    app/infra/paths.py 的 program_dir() 打包后返回 **exe 所在目录**，
    app/server.py 的 _web_dist() 就在 program_dir()/web/dist 找 index.html，
    app/deliver/html.py 的 template_root() 就在 program_dir()/templates 找模板。
    而 PyInstaller 6.x 的 onedir 默认把数据文件塞进 _internal/ 子目录，
    所以这两份都必须在构建完成后额外拷一份到 exe 同级，
    否则打包出来的程序打开是空白的 404 页、导出站点 ZIP 直接 503。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # repo/
DIST = ROOT / "dist"
BUILD = ROOT / "build"
NAME = "GroupRecap"
ENTRY = ROOT / "tools" / "entry.py"
REPO_ONLY_DOCS = {"NAPCAT_USAGE.md", "CORPUS-OPERATIONS.md"}
WEB_LICENSES = "THIRD-PARTY-LICENSES.md"

#: 本机装了但这份程序一行都没用到的重依赖。
#: 不排的话光 paddle+cv2 就能把产物撑到 190 MiB 以上。
EXCLUDES = [
    "paddleocr", "paddle", "paddlepaddle", "paddlex",
    "cv2", "matplotlib", "pandas", "scipy",
    "IPython", "tkinter", "PyQt5", "PySide6", "PyQt6",
    "playwright", "patchright", "selenium",
    "notebook", "jupyter", "jupyterlab", "nbformat",
    "pytest", "_pytest",
    "torch", "transformers", "sklearn", "numba", "llvmlite", "sympy",
    "tensorflow", "chromadb", "onnxruntime", "modelscope",
    "numpy", "pandas", "imageio", "imageio_ffmpeg", "nltk", "babel",
    "Crypto", "lxml", "grpc", "kubernetes", "sqlalchemy",
    # ---- 第二轮瘦身：以下都是「被别的库顺带拖进来、本程序从不走那一步」的 ----
    # segment.py 只在 jieba_fast 缺失时才回退到纯 Python 的 jieba，
    # 而 jieba_fast 一定在包里，所以纯 Python jieba 那 29.6 MiB 可以整包排掉。
    "jieba",
    # OpenAI 初始化会导入自身的 _extras 代理，实际的音频和数组依赖仍可排除。
    "sounddevice", "_sounddevice_data",
    # uvicorn 只在 --reload 时用 watchfiles，只在读 .yml 配置时用 yaml，本程序都不走。
    "watchfiles", "yaml",
    # pywin32.pth 会把 Pythonwin / win32com 挂进 site-packages，PyInstaller 的
    # pywin32 hook 顺手带进来，本程序一个 Win32 COM 接口都没调用。
    "Pythonwin", "pythonwin", "win32com", "pywintypes", "pywin32_bootstrap",
    "pythonnet", "clr_loader", "clr",
    # PIL 的 AVIF 编解码器单文件 7.5 MiB，头像只可能是 jpg/png/webp。
    "PIL.AvifImagePlugin", "PIL._avif",
    # tzdata 是 zoneinfo 的后备数据，本程序零处用 zoneinfo/pytz（报告里的
    # 时间全部按本地时间算）。
    "tzdata",
]

#: uvicorn 靠字符串动态 import 的模块，静态分析看不到，必须显式声明。
HIDDEN = [
    "uvicorn.logging",
    "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols", "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan", "uvicorn.lifespan.on", "uvicorn.lifespan.off",
    "email.mime.text", "email.mime.multipart",
    "pydantic", "pydantic.deprecated.decorator",
    "PIL.Image", "PIL.ImageOps", "orjson",
    "app.main", "app.server", "app.api", "app.api.analysis",
    "app.api.plans", "app.api.system",
]


def version() -> str:
    """从 app/__init__.py 读版本号，避免两处写死。"""

    text = (ROOT / "app" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip().startswith("__version__"):
            return line.split("=", 1)[1].strip().strip("'\"")
    return "0.0.0"


def jieba_fast_dir() -> Path:
    """jieba_fast 的安装目录（要手工把 dict.txt 打进去）。"""

    import jieba_fast  # noqa: PLC0415 - 只在构建期需要

    return Path(jieba_fast.__file__).resolve().parent


def pyinstaller_args(*, windowed: bool) -> list[str]:
    ver = version()
    args = [
        "--noconfirm",
        "--clean",
        "--onedir",                     # 不用 onefile：实测每次启动多解压 4–6 秒
        "--name", NAME,
        "--icon", str(ROOT / "app" / "branding" / "grouprecap.ico"),
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        # 入口桩在 tools/ 下，PyInstaller 默认只把入口脚本所在目录加进
        # 分析期 sys.path，于是 "app" 包找不到、运行时报
        # ModuleNotFoundError: No module named 'app.main'。必须显式给 --paths。
        "--paths", str(ROOT),
        "--collect-submodules", "app",  # app/ 自己的子包全部收全，免得漏路由
        "--collect-submodules", "tiktoken_ext",
        "--add-data", f"{ROOT / 'app' / 'deliver' / 'ai_data'}{os.pathsep}app/deliver/ai_data",
        "--add-data", f"{ROOT / 'app' / 'napcat' / 'plugin'}{os.pathsep}app/napcat/plugin",
        "--add-data", f"{ROOT / 'app' / 'napcat' / 'NAPCAT-LICENSE'}{os.pathsep}app/napcat",
        "--add-data", f"{ROOT / 'app' / 'measure' / 'toolkit' / 'resources' / 'baidu_stopwords.txt'}{os.pathsep}app/measure/toolkit/resources",
        # web/dist 与 templates 刻意**不**走 --add-data：它们由下面 copy_web_dist()
        # 与 copy_templates() 摆到 exe 同级，而 template_root() / _web_dist() 只看
        # program_dir()（= exe 目录），从不读 _MEIPASS。加了 --add-data 只会在
        # _internal/ 里再多一份一模一样的，实测白占 3.0 MiB。
        # jieba_fast 的词典不在包里自带 hook（PyInstaller 只认识 jieba），
        # 不加这一条，冻结后第一次分词就会 FileNotFoundError。
        "--add-data", f"{jieba_fast_dir() / 'dict.txt'}{os.pathsep}jieba_fast",
    ]
    for mod in EXCLUDES:
        args += ["--exclude-module", mod]
    for mod in HIDDEN:
        args += ["--hidden-import", mod]
    args += ["--noupx"]
    if windowed:
        args += ["--windowed"]
    else:
        # 默认：带控制台。那个黑色窗口就是程序的开关键 —— 窗口里打印访问地址，
        # 关掉窗口即退出（见 app/launcher.py 顶部说明）。
        args += ["--console"]
    args.append(str(ENTRY))
    print(f"[build] version={ver}")
    return args


def run_pyinstaller(args: list[str]) -> int:
    # The generated spec evaluates collect_submodules() before Analysis applies
    # --paths, so the project package must already be importable here.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from PyInstaller.__main__ import run as pyi_run  # noqa: PLC0415

    started = time.time()
    try:
        pyi_run(args)
    except SystemExit as exc:            # PyInstaller 出错时抛 SystemExit
        code = exc.code if isinstance(exc.code, int) else 1
        if code:
            return code
    print(f"[build] pyinstaller 用时 {time.time() - started:.1f}s")
    return 0


def copy_web_dist() -> None:
    """把 web/dist 复制到 exe 同级（program_dir()/web/dist）。"""

    src = ROOT / "web" / "dist"
    dst = DIST / NAME / "web" / "dist"
    if not (src / "index.html").exists():
        raise SystemExit(f"[build] 前端产物不存在：{src / 'index.html'}，先构建前端")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    total = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file())
    print(f"[build] 已复制 web/dist -> {dst}（{total / 1024:.1f} KiB）")


def copy_templates() -> None:
    """把 templates/ 复制到 exe 同级（program_dir()/templates）。

    与 copy_web_dist() 同一个原因：PyInstaller 的 onedir 把 --add-data 的内容
    塞进 _internal/，而 program_dir() 打包后返回 exe 所在目录。
    少了这一步，打包版一调「导出站点 ZIP」就会 503「模板渲染不出来」。
    """

    src = ROOT / "templates"
    dst = DIST / NAME / "templates"
    # 主题是可换的（现在只有 standard），没有哪个 id 是固定的，所以这里只验
    # 「至少有一份完整主题」，不再点名具体目录。
    # 判据是 manifest.json 而不是 index.html：契约中入口 HTML 的文件名由
    # 清单的 entry.document 决定，写死 index.html 会把改了入口名的主题挡在外面。
    todo = [
        p for p in sorted(src.iterdir())
        if p.is_dir() and not p.name.startswith(("_", ".")) and (p / "manifest.json").is_file()
    ]
    if not todo:
        raise SystemExit(f"[build] templates/ 下一份主题都没有：{src}")
    names = "、".join(p.name for p in todo)
    if dst.exists():
        shutil.rmtree(dst)
    # 不分发开发工具、原始语料或草稿。只带示例阅读所需的快照和合成头像。
    shutil.copytree(
        src, dst, ignore=shutil.ignore_patterns("_toolkit", "_workshop", ".theme-publish-*", "__pycache__")
    )
    sample = dst / "_sample"
    sample.mkdir()
    fixture = src / "_toolkit" / "dataset"
    snapshot = json.loads((fixture / "analysis.json").read_text(encoding="utf-8"))
    if snapshot["analysisId"] != "toolkit":
        raise SystemExit("示例数据不匹配")
    shutil.copyfile(fixture / "analysis.json", sample / "analysis.json")
    with zipfile.ZipFile(fixture / "avatars.zip") as avatars, zipfile.ZipFile(sample / "avatars.zip", "w") as out:
        for member in snapshot["roster"]:
            name = f"avatar_{member['pid']}.webp"
            out.writestr(name, avatars.read(name))
    total = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file())
    print(f"[build] 已复制 templates -> {dst}（{total / 1024:.1f} KiB），主题：{names}")


def dir_size(path: Path) -> tuple[int, int]:
    files = [f for f in path.rglob("*") if f.is_file()]
    return sum(f.stat().st_size for f in files), len(files)


def make_zip(ver: str) -> Path:
    target = DIST / f"{NAME}-v{ver}-win64.zip"
    src = DIST / NAME
    if target.exists():
        target.unlink()
    started = time.time()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file in sorted(src.rglob("*")):
            if not file.is_file():
                continue
            relative = file.relative_to(src)
            # --keep may preserve a deployment that has already been used.
            # Runtime tasks, connection secrets and reports never belong in a release.
            if relative.parts[0].casefold() in ('data', '.grouprecap-update'):
                continue
            if len(relative.parts) == 1 and relative.name in REPO_ONLY_DOCS:
                continue
            # 运行期产物不进包：jieba 第一次分词会在**当前工作目录**写一个
            # 9 MB 的 jieba.cache（.gitignore 已忽略同名文件）。只要构建前
            # 从这个目录启动过一次程序，它就会躺在这里被压进 zip 里。
            if file.suffix == ".cache":
                continue
            zf.write(file, arcname=str(Path(NAME) / relative))
    print(f"[build] zip 用时 {time.time() - started:.1f}s")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GroupRecap 打包脚本")
    parser.add_argument("--windowed", action="store_true", help="无控制台构建（默认带控制台窗口）")
    parser.add_argument("--no-zip", action="store_true", help="不生成 zip")
    parser.add_argument("--update-signing-key", type=Path, help="Ed25519 私钥，用于签署 Windows 更新包清单")
    parser.add_argument("--keep", action="store_true", help="不清 dist/build，增量构建")
    parser.add_argument("--napcat-runtime", type=Path, help="将未经修改的 NapCat Framework 一起放入离线部署包")
    ns = parser.parse_args(argv)

    if not ENTRY.exists():
        raise SystemExit(f"[build] 入口桩不存在：{ENTRY}")
    if not (ROOT / "web" / "dist" / "index.html").exists():
        raise SystemExit("[build] web/dist/index.html 不存在，先构建前端")
    if not (ROOT / "web" / "dist" / WEB_LICENSES).is_file():
        raise SystemExit(f"[build] web/dist/{WEB_LICENSES} 不存在，请重新构建前端")

    if not ns.keep:
        for path in (DIST, BUILD):
            if path.exists():
                shutil.rmtree(path)
                print(f"[build] 已清理 {path}")
    BUILD.mkdir(parents=True, exist_ok=True)

    code = run_pyinstaller(pyinstaller_args(windowed=ns.windowed))
    if code:
        print(f"[build] PyInstaller 失败，退出码 {code}", file=sys.stderr)
        return code

    exe = DIST / NAME / f"{NAME}.exe"
    if not exe.exists():
        raise SystemExit(f"[build] 没找到产物 {exe}")

    copy_web_dist()
    copy_templates()
    delivery = DIST / NAME
    shutil.copy2(ROOT / 'LICENSE', delivery / 'GROUPRECAP-LICENSE.txt')
    from app.deliver.html import list_templates
    from app.infra.desktop_update import BUNDLED_TEMPLATES
    from app.infra.update_package import UPDATE_KEY_NAME
    from tools.release_index import load_signing_key, public_key_text, write_release_index

    bundled = [row['id'] for row in list_templates(delivery / 'templates')]
    (delivery / BUNDLED_TEMPLATES).write_text(json.dumps(bundled) + '\n', encoding='utf-8')
    signing_key = load_signing_key(ns.update_signing_key) if ns.update_signing_key else None
    trust_file = delivery / UPDATE_KEY_NAME
    if signing_key is not None:
        trust_file.write_bytes(public_key_text(signing_key))
    else:
        trust_file.unlink(missing_ok=True)
    if ns.napcat_runtime:
        from tools.package_napcat import package
        package(ns.napcat_runtime, DIST / NAME)
        print("[build] 已加入不含账号数据的 NapCat 运行环境")

    ver = version()
    size, count = dir_size(DIST / NAME)
    print(f"[build] 目录：{DIST / NAME}  {size} B = {size / 1048576:.2f} MiB / {count} 个文件")

    if not ns.no_zip:
        target = make_zip(ver)
        zsize = target.stat().st_size
        print(f"[build] zip：{target}  {zsize} B = {zsize / 1048576:.2f} MiB")
        index = write_release_index(delivery / 'templates', DIST, ver, archive=target, signing_key=signing_key)
        print(f"[build] 发行版本清单：{index}")

    print("[build] OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
