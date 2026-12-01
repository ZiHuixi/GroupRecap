"""Copy or reanalyze the theme toolkit's bundled synthetic chat fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copyfile
import sys
from typing import Any, Dict
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _text(text: str) -> Dict[str, Any]:
    return {"type": "text", "data": {"text": text}}


def _image(md5: str, size: int, filename: str, subtype: str = "photo") -> Dict[str, Any]:
    return {
        "type": "image",
        "data": {
            "filename": filename,
            "size": size,
            "width": 1280,
            "height": 720,
            "md5": md5,
            "url": "",
            "subType": subtype,
        },
    }


def _face(face_id: str, name: str) -> Dict[str, Any]:
    return {"type": "face", "data": {"id": face_id, "name": name, "faceType": 1}}


def _market(name: str, pack: str) -> Dict[str, Any]:
    #: 用 crc32 而不是内置 hash()：后者对字符串带 per-process 随机化（PYTHONHASHSEED），
    #: 同一份语料跑两遍会得到不同的 emojiId，corpus.json 的哈希就不稳定了。
    return {
        "type": "market_face",
        "data": {
            "name": name,
            "packName": pack,
            "emojiId": "e" + str(zlib.crc32(name.encode("utf-8")) % 100000),
            "emojiPackageId": zlib.crc32(pack.encode("utf-8")) % 1000,
            "url": "https://gxh.vip.qq.com/club/item/parcel/item/%s.png" % name,
        },
    }


def _uid(uin: str) -> str:
    """样例里的 uid 是 `u_` 加一串十六进制；这里按 uin 派生，稳定且不重复。"""

    return "u_" + uin


def _at(uin: str, name: str) -> Dict[str, Any]:
    return {"type": "at", "data": {"uid": _uid(uin), "uin": uin, "name": name, "atType": 2}}


def _reply(message_id: str, sender_uin: str, sender_name: str, preview: str) -> Dict[str, Any]:
    return {
        "type": "reply",
        "data": {
            "messageId": message_id,
            "senderUin": sender_uin,
            "senderName": sender_name,
            "content": preview,
            "timestamp": 0,
        },
    }


def _card(title: str, url: str) -> Dict[str, Any]:
    return {"type": "json", "data": {"title": title, "url": url, "preview": url, "app": "com.tencent.structmsg"}}


def _forward(count: int = 3) -> Dict[str, Any]:
    return {"type": "forward", "data": {"title": "群聊的聊天记录", "messageCount": count}}


def _video(name: str = "v.mp4", size: int = 3_145_728) -> Dict[str, Any]:
    #: 真实导出的 video 元素**没有 duration**，qa.videoDuration 就是量这件事的。
    return {"type": "video", "data": {"filename": name, "size": size, "md5": "v" * 32}}


def _audio(name: str = "a.amr", size: int = 24_576) -> Dict[str, Any]:
    return {"type": "audio", "data": {"filename": name, "size": size, "duration": "6"}}


def _file(name: str, size: int) -> Dict[str, Any]:
    return {"type": "file", "data": {"filename": name, "size": size, "md5": "f" * 32}}


def _wallet() -> Dict[str, Any]:
    return {"type": "wallet", "data": {"title": "红包"}}


def build_analysis(corpus_path, target, privacy):
    from tests.fixture_messages import load_export
    from app.ingest.identity import build_identity_index
    from app.ingest.privacy import PrivacyPolicy
    from app.ingest.analysis_privacy import apply_analysis_privacy
    from app.declare.privacy import schemas_for_analysis
    from app.declare.analysis import validate_analysis
    from app.measure.analysis import AnalysisSession
    export = load_export(str(corpus_path))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "toolkit-corpus").run("toolkit")
    snapshot["createdAt"] = "2026-12-31T23:59:59+08:00"
    snapshot = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode(privacy), schemas_for_analysis(snapshot))
    validate_analysis(snapshot)
    target.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description="使用套件自带的新语料重新生成分析快照")
    parser.add_argument("--analysis", action="store_true", help="基于现有 corpus.json 重新计算 analysis.json")
    parser.add_argument("--out", type=Path, default=HERE, help="输出目录，默认为当前素材目录")
    parser.add_argument("--privacy", choices=("private", "share", "public"), default="private")
    args = parser.parse_args()

    corpus = HERE / "corpus.json"
    out = args.out.resolve()
    if out != HERE:
        out.mkdir(parents=True, exist_ok=True)
        copyfile(corpus, out / corpus.name)
        corpus = out / corpus.name
    print(f"语料 {corpus}（{corpus.stat().st_size} 字节）")
    if args.analysis:
        report = out / "analysis.json"
        snapshot = build_analysis(corpus, report, args.privacy)
        results = snapshot["results"]
        successful = sum(item["status"] == "ok" for item in results.values())
        print(f"分析 {report}，成功 {successful} / {len(results)} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
