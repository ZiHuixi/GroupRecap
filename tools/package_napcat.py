"""Add a clean, pinned NapCat runtime to a GroupRecap deployment folder.

Usage: python tools/package_napcat.py --source <Framework directory> --app-dir <deployment>
Excludes login state, third-party plugins, and user chat data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.napcat.runtime import COPY_FILES, COPY_DIRS, CORE_FILES, native_copy_ignore, sha256


def package(source, app_dir, *, target_platform: str | None = 'win32', target_arch: str | None = 'x64'):
    source, app_dir = Path(source).resolve(), Path(app_dir).resolve()
    target = app_dir / 'napcat-runtime'
    if target.exists():
        raise ValueError('目标运行环境已存在，请选择新的部署目录，避免覆盖')
    if any(not (source / name).is_file() for name in CORE_FILES):
        raise ValueError('来源不是完整 NapCat Framework')
    if b'"napcat-plugin-groupreport"' in (source / 'napcat.mjs').read_bytes():
        raise ValueError('此运行环境已在本机适配，请使用未经修改的原始 Framework 作为部署来源')
    if source == target or source in target.parents or target in source.parents:
        raise ValueError('来源目录与部署目标必须独立')
    target.mkdir(parents=True)
    for name in COPY_FILES:
        if (source / name).is_file():
            shutil.copy2(source / name, target / name)
    for name in COPY_DIRS:
        if (source / name).is_dir():
            ignore = native_copy_ignore(target_platform, target_arch or 'x64') if name == 'native' and target_platform else None
            shutil.copytree(source / name, target / name, ignore=ignore)
    for file in source.glob('conout-*.js'):
        shutil.copy2(file, target / file.name)
    license_file = Path(__file__).resolve().parents[1] / 'app/napcat/NAPCAT-LICENSE'
    shutil.copy2(license_file, target / 'NAPCAT-LICENSE')
    manifest = dict(upstream='https://github.com/ZiHuixi/NapCatQQ',
                    notice='NapCat retains its original copyright and limited redistribution license; non-commercial use only.',
                    files={p.relative_to(target).as_posix():sha256(p) for p in target.rglob('*') if p.is_file()})
    (target / 'distribution.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--app-dir', required=True)
    parser.add_argument('--all-platforms', action='store_true', help='保留所有平台的原生二进制文件，不做 Windows x64 裁剪')
    args = parser.parse_args()
    result = package(
        args.source,
        args.app_dir,
        target_platform=None if args.all_platforms else 'win32',
        target_arch=None if args.all_platforms else 'x64',
    )
    print('已准备离线采集运行环境：', result)
