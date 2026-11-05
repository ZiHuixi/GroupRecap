# -*- coding: utf-8 -*-
"""GroupReport v2 性能基准：分阶段计时 + 中位数。

用途
----
回答一个问题：**跑一份导出，时间花在哪一段、稳不稳。**
app 的流水线（app/pipeline.py 的 run_analysis）本来就把 10 段耗时写进
report.json 的 meta.timings，但那只是「单次、带落盘」的读数；
做优化前需要一个能重复跑、能对比、能存成 JSON 存档的基线。
本脚本就是那个基线工具。

怎么跑
------
    cd /d "."

    python tools/bench.py                          # 默认导出，跑 3 次
    python tools/bench.py --runs 5                 # 跑 5 次
    python tools/bench.py --export ../exports/named.json
    python tools/bench.py --json bench.json        # 同时把结果存成 JSON
    python tools/bench.py --stages segment,words   # 只看分词和新词两段
    python tools/bench.py --runs 2 --stages load,segment --json out.json

不传 --export 时，自动在 exports/ 里挑**字节数最大**的那份 .json
（最大的那份最有代表性：小文件测出来的秒数全是噪声）。
找不到就报错退出，绝不自己造数据。

为什么用中位数而不是平均值
--------------------------
1. 单机跑分析，耗时的分布是**右偏**的：绝大多数次落在 26~28 秒，
   偶尔一次撞上杀软扫描 / 磁盘整理 / 系统换页，飙到 60 秒。
   平均值会被这一个离群点拉高，中位数不会。
2. 我们关心的是「用户平常感受到几秒」，不是「所有次数的算术平均」。
   中位数就是那个「一半次数比它快」的数，正好对应体感。
3. 跑 3 次时中位数 = 第 2 名，对单次抖动天然免疫；配合 min/max 一起看，
   就能一眼分辨「这段本来就慢」还是「这次刚好抽风」：
   min 与 max 差得远 = 环境噪声；min 与 max 挨得近但都大 = 真实瓶颈。
   **所以表格里中位数、最小值、最大值三个一起给，缺一个都会误判。**

为什么默认 3 次
---------------
一次 27 秒，3 次约 1.5 分钟，是「等得起」和「能看出抖动」的折中。
要更稳就给 --runs 5 或 7（奇数，中位数取正中间那一个）。

设计上的几个取舍
----------------
* **不落盘报告**：run_analysis(output_path=None) 时它把 JSON 写进 os.devnull，
  所以跑基准不会在 data/reports/ 里堆一堆测试文件（这点很重要，
  项目本身的诉求就是「不在电脑各处生成文件」）。
* **不预热**：第一次跑包含磁盘冷缓存，那是真实用户第一次跑的体感，
  不预先吞掉它；但会在输出里提示「第 1 次通常偏慢」。
* **只用项目已有依赖**：纯标准库 + app 自己。
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]        # repo/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: 阶段顺序与中文名。顺序跟 app/pipeline.py 的 STAGES 一致，
#: 但这里只列 TimingBreakdown 真正有的 10 段（privacy/save 算进 render）。
STAGE_LABELS: Dict[str, str] = {
    "load": "读取导出文件",
    "identity": "身份合并",
    "filter": "过滤与剔机器人",
    "segment": "分词",
    "words": "新词与热词",
    "stats": "14 个常规榜",
    "memes": "长梗挖掘",
    "chains": "接龙检测",
    "avatars": "头像处理",
    "render": "组装与落盘",
}
STAGE_ORDER: List[str] = list(STAGE_LABELS) + ["total"]


# ---------------------------------------------------------------- 命令行


def find_default_export() -> Path:
    """在 exports/ 里挑最大的 .json。找不到就抛 SystemExit。"""

    candidates = [ROOT / "exports", ROOT.parent / "exports"]
    for folder in candidates:
        if not folder.is_dir():
            continue
        files = [p for p in folder.glob("*.json") if p.is_file()]
        if files:
            return max(files, key=lambda p: p.stat().st_size)
    raise SystemExit(
        "[bench] 找不到导出文件：在 %s 里都没有 *.json。\n"
        "        请用 --export PATH 指定一份 QQ Chat Exporter 导出。"
        % " / ".join(str(c) for c in candidates)
    )


def parse_stages(text: Optional[str]) -> List[str]:
    """--stages load,identity → ["load", "identity"]；缺省全部。"""

    if not text:
        return list(STAGE_ORDER)
    wanted: List[str] = []
    for raw in text.replace("，", ",").split(","):
        key = raw.strip().lower()
        if not key:
            continue
        if key not in STAGE_ORDER:
            raise SystemExit(
                "[bench] 未知阶段 %r。可选：%s" % (key, ", ".join(STAGE_ORDER))
            )
        if key not in wanted:
            wanted.append(key)
    if not wanted:
        raise SystemExit("[bench] --stages 解析后是空的")
    #: total 是墙钟，永远要算：表格里没有总计行就没法判断各段占比，
    #: 而且用户只写 --stages segment 时也得能跑。
    if "total" not in wanted:
        wanted.append("total")
    return wanted


# ---------------------------------------------------------------- 跑一次


def run_once(export: Path, report_dir: Optional[Path]) -> Tuple[Dict[str, float], int]:
    """跑一遍分析，返回 ({阶段: 秒}, 消息条数)，timings 里含 total（墙钟）。"""

    from app.pipeline import run_analysis  # noqa: PLC0415 - 延迟导入，--help 不必付启动费

    output = None
    if report_dir is not None:
        output = str(report_dir / ("bench-%s.json" % time.strftime("%H%M%S")))
    started = time.perf_counter()
    result = run_analysis(str(export), output_path=output)
    wall = time.perf_counter() - started

    timings: Dict[str, float] = {}
    for key in STAGE_LABELS:
        timings[key] = float(result.timings.get(key, 0.0))
    #: total 用墙钟而不是各段相加：各段相加会漏掉段与段之间的开销，
    #: 那样算出来的「总数」永远比用户等的时间小一点，容易误导。
    timings["total"] = wall
    #: 消息条数直接从报告 meta 里读，不再单独解析一遍文件（66 MiB 再解析要 2 秒）
    meta = (result.report or {}).get("meta") or {}
    count = int(meta.get("total_messages") or 0)
    return timings, count


# ---------------------------------------------------------------- 统计


def summarize(values: Sequence[float]) -> Dict[str, float]:
    """中位数 / 最小 / 最大，单位秒，保留 2 位。"""

    return {
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
    }


# ---------------------------------------------------------------- 表格


def _width(text: str) -> int:
    """显示宽度：东亚宽字符算 2，组合符算 0。中文表头全靠它对齐。"""

    total = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        total += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return total


def _pad(text: str, width: int, right: bool = False) -> str:
    gap = max(width - _width(text), 0)
    return (" " * gap + text) if right else (text + " " * gap)


def print_table(rows: List[Dict[str, object]], stages: List[str], total: Dict[str, float]) -> None:
    """控制台表格。数值右对齐，阶段名左对齐。"""

    headers = ["阶段", "中位数(s)", "最小(s)", "最大(s)", "占比"]
    body: List[List[str]] = []
    for key in stages:
        if key == "total":
            continue
        entry = rows[key]              # type: ignore[index]
        share = (entry["median"] / total["median"] * 100) if total["median"] else 0.0
        body.append(
            [
                "%s %s" % (STAGE_LABELS[key], key),
                "%.2f" % entry["median"],
                "%.2f" % entry["min"],
                "%.2f" % entry["max"],
                "%.1f%%" % share,
            ]
        )
    body.append(["总计 total", "%.2f" % total["median"], "%.2f" % total["min"], "%.2f" % total["max"], "100.0%"])

    widths = [max(_width(headers[i]), max(_width(r[i]) for r in body)) for i in range(len(headers))]
    line = "  ".join(_pad(headers[0], widths[0]) if i == 0 else _pad(headers[i], widths[i], right=True) for i in range(len(headers)))
    sep = "  ".join("-" * widths[i] for i in range(len(headers)))
    print(line)
    print(sep)
    for index, row in enumerate(body):
        if index == len(body) - 1:
            print(sep)
        print("  ".join(_pad(row[0], widths[0]) if i == 0 else _pad(row[i], widths[i], right=True) for i in range(len(row))))


# ---------------------------------------------------------------- 主流程


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="GroupReport 性能基准：分阶段计时，取中位数",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="例：python tools/bench.py --runs 3 --json bench.json",
    )
    parser.add_argument("--export", help="导出文件路径（缺省取 exports/ 里最大的 .json）")
    parser.add_argument("--runs", type=int, default=3, help="重复次数，默认 3")
    parser.add_argument("--json", dest="json_out", help="把结果写到这个 JSON 文件")
    parser.add_argument("--stages", help="只看这些阶段，逗号分隔，例如 load,segment,words")
    parser.add_argument(
        "--keep-reports",
        action="store_true",
        help="把每次的报告真的落到 data/reports/（默认写空设备，不留垃圾文件）",
    )
    args = parser.parse_args(argv)

    if args.runs < 1:
        raise SystemExit("[bench] --runs 至少 1")

    stages = parse_stages(args.stages)
    export = Path(args.export).expanduser().resolve() if args.export else find_default_export()
    if not export.is_file():
        raise SystemExit("[bench] 导出文件不存在：%s" % export)
    size = export.stat().st_size

    report_dir = None
    if args.keep_reports:
        from app.infra.paths import resolve as resolve_paths  # noqa: PLC0415

        report_dir = resolve_paths().reports
        report_dir.mkdir(parents=True, exist_ok=True)

    print("[bench] 导出 %s" % export)
    print("[bench] 体积 %d B = %.2f MiB" % (size, size / 1048576))
    print("[bench] 跑 %d 次，阶段：%s" % (args.runs, ", ".join(stages)))
    if args.keep_reports:
        print("[bench] 注意：--keep-reports 会把每次报告落进 %s" % report_dir)
    if args.runs > 1:
        print("[bench] 提示：第 1 次通常偏慢（磁盘冷缓存），中位数已把它摊平")
    print()

    samples: List[Dict[str, float]] = []
    messages = 0
    for index in range(1, args.runs + 1):
        timings, count = run_once(export, report_dir)
        samples.append(timings)
        if count:
            messages = count
        print(
            "  第 %d/%d 次：总计 %6.2f s（load %.2f / segment %.2f / words %.2f / memes %.2f / chains %.2f）"
            % (
                index,
                args.runs,
                timings["total"],
                timings["load"],
                timings["segment"],
                timings["words"],
                timings["memes"],
                timings["chains"],
            )
        )

    stats: Dict[str, Dict[str, float]] = {}
    for key in stages:
        stats[key] = summarize([sample[key] for sample in samples])

    print()
    print_table(stats, stages, stats["total"])

    spread = stats["total"]["max"] - stats["total"]["min"]
    print()
    print(
        "[bench] 总计 %d 次：中位数 %.2f s（min %.2f / max %.2f，极差 %.2f s）"
        % (args.runs, stats["total"]["median"], stats["total"]["min"], stats["total"]["max"], spread)
    )
    if args.runs >= 3 and spread > stats["total"]["median"] * 0.15:
        print("[bench] 注意：极差超过中位数的 15%，说明机器上有别的负载在抢资源，多跑几次再下结论。")

    payload = {
        "export": str(export),
        "bytes": size,
        "messages": messages,
        "runs": args.runs,
        "stages": {key: stats[key] for key in stages if key != "total"},
        "total": stats["total"],
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    if args.json_out:
        out = Path(args.json_out).expanduser()
        if not out.is_absolute():
            out = Path.cwd() / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("[bench] JSON 已写入 %s（%d B）" % (out, out.stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
