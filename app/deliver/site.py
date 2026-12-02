"""Offline static site: compressed report scripts, shared binary assets, strict Drop budgets.

The normal renderer remains the only HTML assembler. Packaging changes transport only:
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

from .export_limits import DEFAULT_LIMITS, MIB

FILE_LIMIT = DEFAULT_LIMITS["fileLimitMb"] * MIB
TOTAL_LIMIT = DEFAULT_LIMITS["totalLimitMb"] * MIB
FILE_COUNT_LIMIT = DEFAULT_LIMITS["fileCountLimit"]
CHUNK_BYTES = 2_000_000

_MEDIA = re.compile(r"data:([\w.+-]+/[\w.+-]+);base64,([A-Za-z0-9+/=]+)")
_SCRIPT = re.compile(r"<script>([\s\S]*?)</script>")
_STYLE = re.compile(r"<style>([\s\S]*?)</style>")

LOADER = r"""(async function(){
  var status=document.getElementById('report-loading');
  status.textContent='正在打开群聊报告…';
  function fail(message){status.hidden=false;status.textContent=message;}
  try{
    var chunks=window.__REPORT_CHUNKS__||[];
    if(chunks.length!==window.__REPORT_CHUNK_COUNT__||Object.keys(chunks).length!==window.__REPORT_CHUNK_COUNT__||chunks.some(function(x){return !x;}))throw new Error('报告资源缺失，请完整解压并上传整个站点文件夹。');
    if(typeof DecompressionStream==='undefined')throw new Error('请使用新版 Chrome、Edge、Firefox 或 Safari 打开这份报告。');
    var raw=atob(chunks.join('')),bytes=new Uint8Array(raw.length);
    for(var i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
    var stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    var scripts=JSON.parse(await new Response(stream).text());
    window.__REPORT_CHUNKS__=null;raw=null;bytes=null;
    var bootError=null;
    function onError(event){bootError=event.error||new Error(event.message);}
    window.addEventListener('error',onError);
    try{scripts.forEach(function(code){if(bootError)throw bootError;var script=document.createElement('script');script.textContent=code;document.body.appendChild(script);script.remove();});if(bootError)throw bootError;}
    finally{window.removeEventListener('error',onError);}
    status.hidden=true;
  }catch(error){fail('报告未能打开：'+error.message);}
})();"""


def budget(files, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT, file_count_limit=FILE_COUNT_LIMIT):
    file_count = len(files)
    if file_count >= file_count_limit:
        raise ValueError(f"静态站点实际有 {file_count} 个文件，文件总数必须小于 {file_count_limit}。"
                         "请减少素材、缩小报告范围，或在设置中调整文件总数上限。")
    sizes = {name: len(content) for name, content in files.items()}
    total = sum(sizes.values())
    largest = max(sizes, key=sizes.get)
    oversized = [name for name, size in sizes.items() if size >= file_limit]
    if oversized or total >= total_limit:
        top = sorted(sizes.items(), key=lambda row: row[1], reverse=True)[:3]
        detail = "、".join(f"{name} {size / MIB:.2f} MiB" for name, size in top)
        raise ValueError(f"静态站点达到或超出导出大小限制：单文件上限 {file_limit / MIB:g} MiB，"
                         f"总大小上限 {total_limit / MIB:g} MiB；实际合计 {total / MIB:.2f} MiB。"
                         f"最大资源：{detail}。请缩小报告范围、减少素材，或在设置中调整导出大小限制。")
    return {"deployedBytes": total, "fileCount": file_count, "largestFile": largest,
            "largestFileBytes": sizes[largest], "fileLimit": file_limit, "totalLimit": total_limit,
            "fileCountLimit": file_count_limit}


def build_site(document, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT, file_count_limit=FILE_COUNT_LIMIT):
    files = {}

    def media(match):
        mime, encoded = match.groups()
        content = base64.b64decode(encoded, validate=True)
        ext = {"image/webp": "webp", "image/png": "png", "image/jpeg": "jpg",
               "image/svg+xml": "svg", "image/gif": "gif", "font/woff2": "woff2",
               "text/plain": "txt"}.get(mime, "bin")
        name = "assets/" + hashlib.sha256(content).hexdigest()[:24] + "." + ext
        files[name] = content
        return "./" + name

    document = _MEDIA.sub(media, document)
    scripts = _SCRIPT.findall(document)
    if not scripts:
        raise ValueError("报告没有可打包的脚本")
    document = _SCRIPT.sub("", document)
    styles = _STYLE.findall(document)
    if styles:
        files["report.css"] = "\n".join(styles).encode("utf-8")
        document = _STYLE.sub("", document).replace("</head>", '<link rel="stylesheet" href="./report.css"></head>')
    packed = base64.b64encode(gzip.compress(json.dumps(scripts, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0)).decode("ascii")
    tags = ["<script>window.__REPORT_CHUNKS__=[];window.__REPORT_CHUNK_COUNT__=%d;</script>" % ((len(packed) + CHUNK_BYTES - 1) // CHUNK_BYTES)]
    for index, offset in enumerate(range(0, len(packed), CHUNK_BYTES)):
        name = f"report-{index + 1:03d}.js"
        files[name] = (f"window.__REPORT_CHUNKS__[{index}]=" + json.dumps(packed[offset:offset + CHUNK_BYTES]) + ";").encode("ascii")
        tags.append(f'<script src="./{name}"></script>')
    files["open-report.js"] = LOADER.encode("utf-8")
    tags.append('<script src="./open-report.js"></script>')
    message = '<p id="report-loading" role="status" style="padding:24px;font:16px/1.8 sans-serif"></p><noscript>请启用 JavaScript 阅读报告。</noscript>'
    document = re.sub(r"<body\b[^>]*>", lambda match: match.group(0) + message, document, count=1)
    document = document.replace("</body>", "".join(tags) + "</body>")
    files["index.html"] = document.encode("utf-8")
    # The instructions are uploaded too, so they count toward the actual budget.
    files["上传说明.txt"] = ("将本压缩包完整解压，将文件夹内所有文件及 assets 子目录一起上传到花生壳 Drop。\n"
                           "入口为 index.html，保留相对目录结构；不要只上传 index.html，也不要把压缩包作为网页入口。\n"
                           "本地可双击 index.html 阅读，无需启动本项目服务。浏览器需支持 DecompressionStream(gzip)。\n"
                           f"报告的单文件须小于 {file_limit:,} 字节，全站须小于 {total_limit:,} 字节，文件总数须小于 {file_count_limit:,}。\n"
                           "报告内容可离线阅读；选择接口头像时，头像需要联网请求 QQ 接口，地址包含 QQ 号。\n").encode("utf-8")
    return files, budget(files, file_limit=file_limit, total_limit=total_limit, file_count_limit=file_count_limit)


def site_archive(document, *, file_limit=FILE_LIMIT, total_limit=TOTAL_LIMIT,
                 file_count_limit=FILE_COUNT_LIMIT, progress=None):
    files, info = build_site(document, file_limit=file_limit, total_limit=total_limit, file_count_limit=file_count_limit)
    total, completed = info["deployedBytes"], 0
    if progress is not None:
        progress(completed, total)
    stream = io.BytesIO()
    chunk_size = 1024 * 1024
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.file_size = len(content)
            with archive.open(entry, "w") as target:
                view = memoryview(content)
                for offset in range(0, len(view), chunk_size):
                    completed += target.write(view[offset:offset + chunk_size])
                    if progress is not None:
                        progress(completed, total)
    return stream.getvalue(), info
