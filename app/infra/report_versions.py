"""Local report format metadata and compatibility checks."""

from .. import __version__
from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports

ANALYSIS_FORMAT = 1
PLAN_FORMAT = 1


def analysis_versions(analysis):
    return {
        "appVersion": __version__,
        "analysisFormat": ANALYSIS_FORMAT,
        "outputs": {
            item: {name: result["outputRevisions"][name] for name in outputs}
            for item, outputs in analysis.get("measures", {}).items()
            if (result := analysis.get("results", {}).get(item, {})).get("outputRevisions")
        },
    }


def plan_versions(manifest):
    return {"format": PLAN_FORMAT, "templateId": manifest["id"], "templateVersion": manifest["version"]}


def snapshot_status(versions):
    if not versions:
        return "unchecked"
    revision = versions.get("analysisFormat")
    if type(revision) is not int:
        return "unchecked"
    if revision > ANALYSIS_FORMAT:
        return "newer"
    if revision < ANALYSIS_FORMAT:
        return "reanalyze"
    status = "compatible"
    for item_id, outputs in versions.get("outputs", {}).items():
        item = ITEMS_BY_ID.get(item_id)
        for name, output_revision in outputs.items():
            output = item.outputs.get(name) if item else None
            if output and type(output_revision) is int and output_revision > output.schemaRevision:
                return "newer"
            if not output or not supports(output, output_revision):
                status = "reanalyze"
    return status


def newer_plan(versions):
    revision = (versions.get("plan") or {}).get("format")
    return type(revision) is int and revision > PLAN_FORMAT
