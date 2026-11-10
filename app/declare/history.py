"""Explicit readers for historical named-output contracts; never used by Emit.

The initial v2 catalog classified seven group rankings as personal-only. Their
stored main is a personal projection, not a missing group ranking to reconstruct.
"""
from types import MappingProxyType

from .item import OutputDecl


_PERSONAL_ONLY = MappingProxyType({
    item_id: MappingProxyType({"main": OutputDecl(
        subject="person", prim="rank", schema=item_id + "/main",
        format={"unit": unit}, rule={"rank": "desc", "filter": "nonzero"})})
    for item_id, unit in {
        "emoji.top": "次", "market.top": "次", "media.cards": "条",
        "media.links": "条", "meme.short": "次", "meme.numeric": "次",
        "meme.chain": "条",
    }.items()
})


def stored_outputs(item, result):
    """Select a complete known contract, without relaxing current output writes."""
    if (item.id in _PERSONAL_ONLY and item.outputs["main"].subject == "group"
            and "personal" in item.outputs
            and result.get("outputRevisions") == {"main": 1}):
        return _PERSONAL_ONLY[item.id]
    return item.outputs


def stored_output(analysis, item, output_id):
    return stored_outputs(item, analysis.get("results", {}).get(item.id, {})).get(output_id)


def personal_source(analysis, item, output_id):
    """Read old main as personal only for the explicitly registered old contract."""
    declarations = stored_outputs(item, analysis.get("results", {}).get(item.id, {}))
    source = output_id
    if output_id == "personal" and output_id not in declarations and declarations is not item.outputs:
        source = "main"
    return declarations.get(source), analysis.get("measures", {}).get(item.id, {}).get(source, {})


def output_notice(item_id, result, output_id):
    """Describe changed historical semantics without rewriting their numbers."""
    if (item_id in {"emote.byHour", "emote.byMonth", "emote.byWeek", "emote.heat", "emote.ribbon"}
            and result.get("outputRevisions", {}).get(output_id) == 1):
        return ("旧快照口径：全群仅统计 Unicode emoji" if output_id == "main"
                else "旧快照口径：个人仅统计 QQ 自带表情、商城表情和表情包")
    return ""
