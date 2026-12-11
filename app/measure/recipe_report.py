"""Human-readable diagnostics projected from shared report readings."""

from .checks import write_checks
from ..infra.formatting import human_bytes
from .context import fmt_num, date_label, pct
from .toolkit.extra import RESOURCE_LABELS


def report_recipe(op, m, ctx, out):
    raw = m.get("raw")
    s = m.get("selected")
    checks = []
    note = ""

    def add(label, value, display=None, ok=True, hint=""):
        row = dict(
            label=label, value=value, display=fmt_num(value) if display is None else display, ok=ok
        )
        if hint:
            row["hint"] = hint
        checks.append(row)

    def count(label, n, ok=True, hint=""):
        add(label, n, fmt_num(n, " 条"), ok, hint)

    if op == "group.profile":
        chat = m["chat"]
        if chat is None:
            return
        add("群名", chat["name"])
        add("群号", chat["group_id"])
        add("发言人数", s["people"], fmt_num(s["people"], " 人"))
        if chat["members"]:
            add("成员总数", chat["members"], fmt_num(chat["members"], " 人"))
            coverage = s["people"] / chat["members"]
            add(
                "发言覆盖率",
                round(coverage * 100, 1),
                pct(coverage),
                hint="发言人数 ÷ 导出成员总数；不代表导出覆盖完整性",
            )
        for key, label in (
            ("exporter", "导出工具"),
            ("exported_at", "导出时间"),
        ):
            if m["meta"].get(key):
                add(label, m["meta"][key], str(m["meta"][key]))
        note = "这份报告讲的是哪个群、用什么导出的"
    elif op == "group.span":
        if m["first"] is None:
            return
        add("第一天", date_label(m["first"]))
        add("最后一天", date_label(m["last"]))
        for k, label in (("span", "跨度"), ("active", "活跃日"), ("quiet", "沉默日")):
            add(label, m[k], fmt_num(m[k], " 天"))
        longest, at = m["longest"]
        if longest:
            add(
                "最长沉默",
                longest,
                "%d 天（%s 之后）" % (longest, date_label(at)),
                hint="连续无消息记录，不能据此判断无人发言或导出遗漏",
            )
        note = "%s 到 %s，共 %d 天里有 %d 天有发言记录" % (
            date_label(m["first"]),
            date_label(m["last"]),
            m["span"],
            m["active"],
        )
    elif op == "group.volume":
        if not s["total"]:
            return
        count("消息条数", s["total"])
        add("文本字数", s["chars"], fmt_num(s["chars"], " 字"))
        add("参与人数", s["people"], fmt_num(s["people"], " 人"))
        for k, label, unit in (
            ("perDay", "日均条数", "条/活跃日"),
            ("perPerson", "人均条数", "条/人"),
            ("perMessage", "平均每条", "字/条"),
        ):
            add(label, round(m[k], 1), "%.1f %s" % (m[k], unit))
        note = "只统计通过报告统一筛选的消息；日均分母为有发言记录的天数"
    elif op == "group.filter":
        f = m["filters"]
        total = f["totalInput"]
        kept = f.get("kept", 0)
        dropped = f.get("dropped", {})
        n = sum(dropped.values())
        count("原始条数", total)
        count("保留条数", kept)
        count("剔除条数", n)
        share = kept / total if total else 0
        add("保留率", round(share * 100, 1), pct(share))
        labels = {
            "system": "系统消息",
            "unknownSender": "发送者无法识别",
            "recalled": "撤回",
            "bot": "机器人",
            "card": "卡片",
            "forward": "合并转发",
            "sticker": "纯表情包",
            "excluded": "手动排除",
            "excludedInteraction": "互动屏蔽",
            "not_only": "不在白名单",
            "short": "过短",
            "empty": "空消息",
        }
        for key, n in sorted(dropped.items(), key=lambda row: (-row[1], row[0])):
            if n:
                count(labels.get(key, key), n)
        note = "保留 %d 条 / 原始 %d 条" % (kept, total)
        if f.get("bots"):
            note += "；判出 %d 个机器人" % len(f["bots"])
    elif op == "group.identity":
        i = m["identity"]
        for key, label in (
            ("senders", "归并人数"),
            ("multi_card", "多名片身份"),
            ("merged", "合并身份数"),
            ("renamed", "改过昵称"),
            ("backfilled", "靠名字回填"),
            ("null_uin", "uin 缺失"),
            ("no_identity", "完全无身份"),
        ):
            if not i.get('has_name_history', True) and key in ('multi_card', 'merged', 'renamed', 'null_uin'):
                continue
            add(
                label,
                i[key],
                fmt_num(
                    i[key], " 条" if key in ("backfilled", "null_uin", "no_identity") else " 个"
                ),
            )
        note = ("按稳定成员 ID 归并 %d 人，缺少历史改名证据。" % i["senders"]
                if not i.get('has_name_history', True)
                else "整份导出归并后 %d 人；%d 个身份曾被合并" % (i["senders"], i["merged"]))
    elif op == "group.resources":
        resources = ctx.resource_facts
        if not resources.kind_counts:
            return
        total = 0
        for kind, count in resources.kind_counts.items():
            mb = round(resources.kind_bytes.get(kind, 0) / 1048576, 1)
            total += mb
            add(
                RESOURCE_LABELS.get(kind, kind),
                count,
                "%.1f MB · %d 个" % (mb, count),
            )
        if m["source_bytes"]:
            add("导出文件", m["source_bytes"], human_bytes(m["source_bytes"]))
        note = "媒体资源合计 %.1f MB（不含文本）" % total
    elif op == "group.notices":
        if not raw["total"]:
            return
        if raw["no_seq"]:
            count("序号缺失", raw["no_seq"], False, "没有序号无法做缺号诊断")
        if raw.get("empty_text"):
            count("空文本消息", raw["empty_text"], False, "类型是文本但正文为空")
        if raw.get("durations"):
            add(
                "时长缺失",
                raw.get("zero_duration", 0),
                "%d / %d" % (raw.get("zero_duration", 0), raw["durations"]),
                m["durationShare"] < 0.1,
            )
        if not checks:
            count("未发现已知缺陷", raw["total"])
        note = "整份导出的已知字段检查；未发现缺陷不代表导出完整"
    elif op == "qa.seqGap":
        if raw["valid_seqs"] < 2:
            return
        count("缺号条数", m["missingSeq"], m["seqShare"] < 0.05)
        add("缺口占比", round(m["seqShare"] * 100, 1), pct(m["seqShare"]), m["seqShare"] < 0.05)
        interval = "%d–%d" % (raw["seq_low"], raw["seq_high"])
        add("序号区间", interval)
        note = "序号区间 %s，应有 %d 条，实际 %d 个不同序号；缺号仅作质量提示" % (
            interval,
            m["expectedSeq"],
            raw["distinct_seqs"],
        )
    elif op == "qa.emptyRef":
        if not raw.get("replies"):
            return
        count("回复消息", raw["replies"])
        count("空引用", raw.get("dangling", 0), m["referenceShare"] < 0.05)
        add(
            "解析率",
            round((1 - m["referenceShare"]) * 100, 1),
            pct(1 - m["referenceShare"]),
            m["referenceShare"] < 0.05,
        )
        note = "在整份导出中查找引用，报告筛选不制造假缺失"
    elif op == "qa.cardParse":
        if not raw.get("cards"):
            return
        count("卡片消息", raw["cards"])
        count("取到标题或链接", raw.get("parsed_cards", 0), m["cardShare"] >= 0.5)
        add("解析率", round(m["cardShare"] * 100, 1), pct(m["cardShare"]), m["cardShare"] >= 0.5)
        note = "卡片字段解析情况"
    elif op == "qa.missingField":
        if not raw["total"]:
            return
        for label, n in raw["fields"].items():
            add(label, n, "%s · %.1f%%" % (fmt_num(n, " 条"), n / raw["total"] * 100))
        note = "全量 %d 条消息的字段填充情况；图片与系统消息没有正文是正常情况" % raw["total"]
    elif op == "qa.videoDuration":
        if not raw.get("videos"):
            return
        count("视频消息", raw["videos"])
        count("时长为空", raw.get("zero_video", 0), False, "导出未提供时长时，不能分析视频长度")
        add("占比", round(m["videoShare"] * 100, 1), pct(m["videoShare"]), m["videoShare"] < 0.1)
        note = "视频资源实际时长字段的填充情况"
    elif op == "qa.systemShare":
        if not raw["total"]:
            return
        count("全量消息", raw["total"])
        count("系统消息", raw.get("systems", 0))
        add("占比", round(m["systemShare"] * 100, 1), pct(m["systemShare"]), m["systemShare"] < 0.2)
        note = "全量 %d 条里系统消息 %d 条" % (raw["total"], raw.get("systems", 0))
    else:
        raise ValueError(op)
    write_checks(out, checks, note=note)
