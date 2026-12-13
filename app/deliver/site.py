"""Offline static site: compressed report scripts, shared binary assets, strict Drop budgets.

The normal renderer remains the only HTML assembler. Packaging can group and re-encode resources:
classic local script chunks work both under file:// and at a static host's subdirectory.
No server, CDN, fetch, or host-specific compression headers are needed.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from functools import cached_property

from ..media.images import compact_for_export
from .export_limits import DEFAULT_LIMITS, MIB

FILE_LIMIT = DEFAULT_LIMITS["fileLimitMb"] * MIB
TOTAL_LIMIT = DEFAULT_LIMITS["totalLimitMb"] * MIB
FILE_COUNT_LIMIT = DEFAULT_LIMITS["fileCountLimit"]
CHUNK_BYTES = 2_000_000
ZIP_LIMIT = DEFAULT_LIMITS["zipLimitMb"] * MIB
MAX_CHUNK_BYTES = 16 * MIB
MAX_MEDIA_PACK_BYTES = 8 * MIB
_EXTENSIONS = {"image/webp": "webp", "image/png": "png", "image/jpeg": "jpg",
               "image/svg+xml": "svg", "image/gif": "gif", "font/woff2": "woff2", "text/plain": "txt"}

_MEDIA = re.compile(r"data:([\w.+-]+/[\w.+-]+);base64,([A-Za-z0-9+/=]+)", re.ASCII)
_SCRIPT = re.compile(r"<script>([\s\S]*?)</script>")
_STYLE = re.compile(r"<style>([\s\S]*?)</style>")
_ASSET = re.compile(r"\./(assets/[a-f0-9]{24}\.[a-z0-9]+)")

LOADER = r"""(async function(){
  var status=document.getElementById('report-loading');
  status.textContent='正在打开群聊报告…';
  function fail(message){status.hidden=false;status.textContent=message;}
  try{
    var chunks=window.__REPORT_CHUNKS__||[];
    if(chunks.length!==window.__REPORT_CHUNK_COUNT__||Object.keys(chunks).length!==window.__REPORT_CHUNK_COUNT__||chunks.some(function(x){return !x;}))throw new Error('报告资源缺失，请完整解压并上传整个站点文件夹。');
    if(typeof DecompressionStream==='undefined')throw new Error('请使用新版 Chrome、Edge、Firefox 或 Safari 打开这份报告。');
    function decode(encoded){
      var raw=atob(encoded),bytes=new Uint8Array(raw.length);
      for(var i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
      return bytes;
    }
    var stream=new Blob(chunks.map(decode)).stream().pipeThrough(new DecompressionStream('gzip'));
    window.__REPORT_CHUNKS__=null;chunks=null;
    var scripts=JSON.parse(await new Response(stream).text()),urls=window.__REPORT_MEDIA__;
    if(urls){
      if(urls.size!==window.__REPORT_MEDIA_COUNT__)throw new Error('报告资源缺失，请完整解压并上传整个站点文件夹。');
      scripts=scripts.map(function(code){return code.replace(/\.\/assets\/[a-f0-9]{24}\.[a-z0-9]+/g,function(path){return urls.get(path)||path;});});
      delete window.__REPORT_MEDIA__;delete window.__REPORT_ADD_MEDIA__;
    }
    var bootError=null;
    function onError(event){bootError=event.error||new Error(event.message);}
    window.addEventListener('error',onError);
    try{scripts.forEach(function(code){if(bootError)throw bootError;var script=document.createElement('script');script.textContent=code;document.body.appendChild(script);script.remove();});if(bootError)throw bootError;}
    finally{window.removeEventListener('error',onError);}
    status.hidden=true;
  }catch(error){fail('报告未能打开：'+error.message);}
})();"""


# Classic scripts populate object URLs as they load, so the browser never decodes all
# bundled images as one giant JSON string before rendering the report.
MEDIA_INIT = r"""window.__REPORT_MEDIA__=new Map();
window.__REPORT_ADD_MEDIA__=function(path,mime,encoded){
  var raw=atob(encoded),bytes=new Uint8Array(raw.length);
  for(var i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
  window.__REPORT_MEDIA__.set(path,URL.createObjectURL(new Blob([bytes],{type:mime})));
};"""


@dataclass(frozen=True)
class SiteLimits:
    file: int
    total: int
    count: int
    zip: int = ZIP_LIMIT


class SiteBudgetError(ValueError):
    def __init__(self, info):
        self.info = info
        issues = []
        count, limit = info["fileCount"], info["fileCountLimit"]
        if count >= limit:
            issues.append(f"静态站点实际有 {count} 个文件，文件总数必须小于 {limit}（需再减少 {count - limit + 1} 个）")
        for label, name, actual, cap in ((f"最大文件 {info['largestFile']}", "单文件", "largestFileBytes", "fileLimit"),
                                         ("解压后站点", "站点总大小", "deployedBytes", "totalLimit"),
                                         ("ZIP", "ZIP", "zipBytes", "zipLimit")):
            size, limit = info.get(actual), info[cap]
            if size is not None and size >= limit:
                cap_text = f"{limit // MIB} MiB" if limit % MIB == 0 else f"{limit:,} 字节"
                issues.append(f"{label}为 {size:,} 字节，{name}上限 {cap_text}（需再减少 {size - limit + 1:,} 字节）")
        super().__init__("达到导出大小限制。" + "；".join(issues) + "。请缩小报告范围、调整素材选择或修改导出上限。")


def _measure(files, limits):
    sizes = {name: len(content) for name, content in files.items()}
    largest = max(sizes, key=sizes.get)
    return {"deployedBytes": sum(sizes.values()), "fileCount": len(files), "largestFile": largest,
            "largestFileBytes": sizes[largest], "fileLimit": limits.file, "totalLimit": limits.total,
            "fileCountLimit": limits.count, "zipLimit": limits.zip}


def _fits(info):
    return (info["fileCount"] < info["fileCountLimit"] and info["largestFileBytes"] < info["fileLimit"]
            and info["deployedBytes"] < info["totalLimit"] and info.get("zipBytes", 0) < info["zipLimit"])


def budget(files, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT, file_count_limit=FILE_COUNT_LIMIT):
    info = _measure(files, SiteLimits(file_limit, total_limit, file_count_limit))
    if not _fits(info):
        raise SiteBudgetError(info)
    return info


def _asset_name(mime, content):
    digest = hashlib.sha256(content)
    if mime not in _EXTENSIONS:
        digest.update(mime.encode("ascii"))
    return f"assets/{digest.hexdigest()[:24]}.{_EXTENSIONS.get(mime, 'bin')}"


def _noop(*args):
    pass


@dataclass(frozen=True)
class Site:
    document: str
    styles: str
    scripts: list[str]
    assets: dict[str, tuple[str, bytes]]

    @classmethod
    def parse(cls, document, check):
        assets = {}
        references = 0

        def media(match):
            nonlocal references
            if references % 32 == 0:
                check()
            references += 1
            mime, encoded = match.groups()
            content = base64.b64decode(encoded, validate=True)
            name = _asset_name(mime, content)
            assets.setdefault(name, (mime, content))
            return "./" + name

        document = _MEDIA.sub(media, document)
        scripts = _SCRIPT.findall(document)
        if not scripts:
            raise ValueError("报告没有可打包的脚本")
        document = _SCRIPT.sub("", document)
        styles = "\n".join(_STYLE.findall(document))
        if styles:
            document = _STYLE.sub("", document).replace("</head>", '<link rel="stylesheet" href="./report.css"></head>')
        message = ('<p id="report-loading" role="status" style="padding:24px;font:16px/1.8 sans-serif"></p>'
                   '<noscript>请启用 JavaScript 阅读报告。</noscript>')
        document = re.sub(r"<body\b[^>]*>", lambda match: match[0] + message, document, count=1)
        return cls(document, styles, scripts, assets)

    def with_images(self, replacements):
        assets = self.assets.copy()
        names = {}
        for name, (mime, content) in replacements.items():
            del assets[name]
            names[name] = _asset_name(mime, content)
        for name, asset in replacements.items():
            assets[names[name]] = asset

        def replace(text):
            return _ASSET.sub(lambda match: "./" + names.get(match[1], match[1]), text)

        return Site(replace(self.document), replace(self.styles), [replace(code) for code in self.scripts], assets)

    @cached_property
    def packed_scripts(self):
        encoded = json.dumps(self.scripts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return base64.b64encode(gzip.compress(encoded, compresslevel=6, mtime=0))

    def pack(self, limits, check, *, merged=(), chunk_size=CHUNK_BYTES):
        bundled = set(merged)
        files = {name: content for name, (_, content) in self.assets.items() if name not in bundled}
        if self.styles:
            files["report.css"] = self.styles.encode("utf-8")
        check()
        packed = self.packed_scripts
        check()
        # Each chunk is independently decoded. Reserve room for the JS assignment and strict limit.
        width = max(4, min(chunk_size, limits.file - 64) // 4 * 4)
        count = (len(packed) + width - 1) // width
        tags = [f"<script>window.__REPORT_CHUNKS__=[];window.__REPORT_CHUNK_COUNT__={count};</script>"]
        digits = max(3, len(str(count)))
        for index, offset in enumerate(range(0, len(packed), width)):
            name = f"report-{index + 1:0{digits}}.js"
            files[name] = f'window.__REPORT_CHUNKS__[{index}]="'.encode() + packed[offset:offset + width] + b'";'
            tags.append(f'<script src="./{name}"></script>')
        if merged:
            tags.append(f"<script>window.__REPORT_MEDIA_COUNT__={len(merged)};{MEDIA_INIT}</script>")
            for index, content in enumerate(self.media_packs(limits, merged, check), 1):
                name = f"media-{index:03d}.js"
                files[name] = content
                tags.append(f'<script src="./{name}"></script>')
        files["open-report.js"] = LOADER.encode("utf-8")
        tags.append('<script src="./open-report.js"></script>')
        files["index.html"] = self.document.replace("</body>", "".join(tags) + "</body>").encode("utf-8")
        files["上传说明.txt"] = ("将本压缩包完整解压，将文件夹内所有文件（含子目录）一起上传到花生壳 Drop。\n"
                              "入口为 index.html，保留相对目录结构；不要只上传 index.html，也不要把压缩包作为网页入口。\n"
                              "本地可双击 index.html 阅读，无需启动本项目服务。浏览器需支持 DecompressionStream(gzip)。\n"
                              f"报告的单文件须小于 {limits.file:,} 字节，全站须小于 {limits.total:,} 字节，文件总数须小于 {limits.count:,}。\n"
                              "报告内容可离线阅读；选择接口头像时，头像需要联网请求 QQ 接口，地址包含 QQ 号。\n").encode("utf-8")
        return files

    def media_packs(self, limits, merged, check):
        width = min(limits.file - 1, MAX_MEDIA_PACK_BYTES)
        pack = bytearray()
        for name in merged:
            check()
            mime, data = self.assets[name]
            prefix, suffix = _media_entry(name, mime)
            size = _media_size(prefix, suffix, len(data))
            if len(pack) + size > width and pack:
                yield bytes(pack)
                pack.clear()
            pack.extend(prefix)
            pack.extend(base64.b64encode(data))
            pack.extend(suffix)
        if pack:
            yield bytes(pack)


def _media_entry(name, mime):
    prefix = f'window.__REPORT_ADD_MEDIA__("./{name}","{mime}","'.encode("ascii")
    return prefix, b'");\n'


def _media_size(prefix, suffix, size):
    return len(prefix) + (size + 2) // 3 * 4 + len(suffix)


def archive_preview(data: bytes) -> str:
    """Inline a verified site for a sandboxed local reader without rebuilding its report."""
    extensions = {ext: mime for mime, ext in _EXTENSIONS.items()}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        html = archive.read('index.html').decode()
        if 'report.css' in names:
            styles = archive.read('report.css').decode()
            html = html.replace('<link rel="stylesheet" href="./report.css">', f'<style>{styles}</style>')

        def direct(match):
            path = match[1]
            mime = extensions.get(path.rsplit('.', 1)[-1], 'application/octet-stream')
            return f'data:{mime};base64,' + base64.b64encode(archive.read(path)).decode('ascii')

        direct_assets = set(_ASSET.findall(html))
        html = _ASSET.sub(direct, html)
        # The loader already maps script asset references to object URLs for merged sites.
        # Extend that table with the remaining standalone images, preserving packed chunks.
        packs = []
        for path in sorted(names):
            if not _ASSET.fullmatch('./' + path):
                continue
            mime = extensions.get(path.rsplit('.', 1)[-1], 'application/octet-stream')
            if mime.startswith('font/') and path in direct_assets:
                continue
            prefix, suffix = _media_entry(path, mime)
            packs.append(prefix + base64.b64encode(archive.read(path)) + suffix)

        def script(match):
            path = match[1]
            source = archive.read(path).decode()
            if path == 'open-report.js' and packs:
                source = ('if(!window.__REPORT_MEDIA__){' + MEDIA_INIT + '}\n'
                          + f'window.__REPORT_MEDIA_COUNT__=(window.__REPORT_MEDIA_COUNT__||0)+{len(packs)};\n'
                          + b''.join(packs).decode('ascii') + source)
            return '<script>' + source + '</script>'

        return re.sub(r'<script src="\./((?:report-\d+|media-\d+|open-report)\.js)"></script>', script, html)


def _compact_files(site, limits, check, files):
    if len(files) < limits.count:
        return files, 0
    wide = site.pack(limits, check, chunk_size=MAX_CHUNK_BYTES)
    best = wide if len(wide) < len(files) else files
    if len(best) < limits.count:
        return best, 0
    # HTML and CSS have to work before the loader runs. Keep their assets as ordinary files.
    direct = set(_ASSET.findall(site.document)) | set(_ASSET.findall(site.styles))
    max_size = min(limits.file - 1, MAX_MEDIA_PACK_BYTES)
    candidates = sorted((len(data), name) for name, (mime, data) in site.assets.items()
                        if mime.startswith("image/") and name not in direct
                        and _media_size(*_media_entry(name, mime), len(data)) <= max_size)
    merged = 0
    needed = len(wide) - limits.count + 2
    limit = min(len(candidates), needed)
    while limit:
        attempt = site.pack(limits, check, merged=[name for _, name in candidates[:limit]], chunk_size=MAX_CHUNK_BYTES)
        if len(attempt) < len(best):
            best, merged = attempt, limit
        if len(best) < limits.count or limit == len(candidates):
            break
        limit = min(len(candidates), limit + max(len(attempt) - limits.count + 1, limit // 2, 1))
    return best, merged


def build_site(document, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT, file_count_limit=FILE_COUNT_LIMIT):
    limits = SiteLimits(file_limit, total_limit, file_count_limit)
    site = Site.parse(document, _noop)
    baseline = site.pack(limits, _noop, chunk_size=CHUNK_BYTES)
    files, _ = _compact_files(site, limits, _noop, baseline)
    return files, budget(files, file_limit=file_limit, total_limit=total_limit, file_count_limit=file_count_limit)


def _zip(files, total, progress):
    progress(0, total)
    stream = io.BytesIO()
    completed = 0
    chunk_size = MIB
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_STORED if name.endswith(".woff2") else zipfile.ZIP_DEFLATED
            entry.file_size = len(content)
            with archive.open(entry, "w") as target:
                view = memoryview(content)
                for offset in range(0, len(view), chunk_size):
                    completed += target.write(view[offset:offset + chunk_size])
                    progress(completed, total)
    return stream.getvalue()


def measure_baseline(document, *, file_limit, total_limit, file_count_limit, zip_limit):
    """Measure the site before adding chat images, including its ZIP cost."""
    limits = SiteLimits(file_limit, total_limit, file_count_limit, zip_limit)
    site = Site.parse(document, _noop)
    files = site.pack(limits, _noop)
    files, _ = _compact_files(site, limits, _noop, files)
    info = _measure(files, limits)
    info["zipBytes"] = len(_zip(files, info["deployedBytes"], _noop))
    return info


def _size_pressure(info):
    return max(info["deployedBytes"] - info["totalLimit"] + 1,
               info.get("zipBytes", 0) - info["zipLimit"] + 1, 0)


def _compress_images(site, limits, pressure, edge, quality, minimum, update):
    candidates = sorted(((len(data), name) for name, (mime, data) in site.assets.items()
                         if mime in {"image/jpeg", "image/png", "image/webp", "image/gif"}), reverse=True)
    replacements, saved = {}, 0
    for index, (size, name) in enumerate(candidates):
        update(index, len(candidates))
        if size < limits.file and (saved >= pressure or size < minimum):
            break
        _, content = site.assets[name]
        result = compact_for_export(content, edge, quality, lambda: update(index, len(candidates)))
        if result:
            replacements[name] = result
            saved += size - len(result[1])
    return replacements


def site_archive(document, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT, file_count_limit=FILE_COUNT_LIMIT,
                 zip_limit=ZIP_LIMIT, compress_images=True, progress=None, update=_noop):
    limits = SiteLimits(file_limit, total_limit, file_count_limit, zip_limit)

    def archive(files, info, stage, start, end):
        if not _fits(info):
            return None

        def measure(done, total):
            update(stage, start + (end - start) * done // total)
            if progress:
                progress(done, total)

        data = _zip(files, info["deployedBytes"], measure)
        info["zipBytes"] = len(data)
        return data if _fits(info) else None

    site = Site.parse(document, lambda: update("package", 60))
    files = site.pack(limits, lambda: update("package", 62), chunk_size=CHUNK_BYTES)
    info = _measure(files, limits)
    data = archive(files, info, "compress", 64, 72)
    if data is not None:
        return data, info
    before = {key: info[key] for key in ("fileCount", "deployedBytes", "largestFileBytes", "zipBytes") if key in info}
    merged, compressed = 0, 0
    if info["fileCount"] >= limits.count:
        files, merged = _compact_files(site, limits, lambda: update("optimize", 73), files)
        info = _measure(files, limits)
        data = archive(files, info, "optimize", 74, 78)
    # Use the measured overage to target the largest images first. The retry starts from
    # original images, avoiding generation loss from recompressing the first attempt.
    count_passed = info["fileCount"] < limits.count
    initial_pressure = _size_pressure(info)
    for edge, quality, minimum, start in ((1920, 78, 16 * 1024, 79), (1024, 62, 4 * 1024, 87)):
        if data is not None or not compress_images:
            break
        pressure = _size_pressure(info)
        if not pressure and count_passed and info["largestFileBytes"] < limits.file:
            break
        goal = pressure if edge == 1920 else initial_pressure + pressure
        if not count_passed:
            shortfall = info["fileCount"] - limits.count + 1
            goal = max(goal, shortfall * min(limits.file, MAX_MEDIA_PACK_BYTES) // 4)
        replacements = _compress_images(site, limits, goal, edge, quality, minimum,
                                        lambda done, total: update("optimize", start + 4 * done // total))
        if not replacements:
            continue
        candidate = site.with_images(replacements)

        def check():
            update("optimize", start + 4)

        files = candidate.pack(limits, check, chunk_size=CHUNK_BYTES)
        files, combined = _compact_files(candidate, limits, check, files)
        measured = _measure(files, limits)
        result = archive(files, measured, "optimize", start + 5, start + 8)
        if result is not None or (not count_passed or measured["fileCount"] < limits.count):
            data, info, merged, compressed = result, measured, combined, len(replacements)
            count_passed = info["fileCount"] < limits.count
    info["optimization"] = {"before": before, "mergedAssets": merged, "compressedImages": compressed}
    if data is None:
        raise SiteBudgetError(info)
    return data, info
