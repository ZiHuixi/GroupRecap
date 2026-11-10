"""Validate a template using the application manifest, composer and HTML writer."""
from pathlib import Path
import json
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.compose.expand import expand
from app.compose.manifest import LayoutError, source_ref
from app.declare.item import PRIMITIVES
from app.declare.registry import DOMAIN_NAMES
from app.deliver import html

def check(folder):
    folder = Path(folder).resolve()
    errors = []
    try:
        manifest = html.read_manifest(folder)
        if manifest.get("id") != folder.name:
            raise LayoutError("模板标识必须与目录名一致")
        html.template_dir(manifest["id"], root=folder.parent)
        html.resolve_entry(folder, manifest)
        page = manifest.get("page", {})
        if set(page) != {"width", "height"} or any(type(v) not in (int, float) or v <= 0 for v in page.values()):
            raise LayoutError("页面尺寸必须是正数 width / height")
        motions = manifest.get("motions")
        if not isinstance(motions, dict) or not motions or any(not isinstance(k, str) or not k or not isinstance(v, str) or not v for k,v in motions.items()):
            raise LayoutError("motions 必须声明非空的动效名称与 CSS 映射")
        if manifest.get("defaultMotion") not in motions:
            raise LayoutError("defaultMotion 必须引用已声明的动效")
        for module in manifest["modules"].values():
            for ref in module.get("inputs", {}).values():
                source_ref(ref)
            for ref in module.get("accepts", []):
                if ref.startswith("prim:"):
                    if ref[5:] not in PRIMITIVES:
                        raise LayoutError("未声明的原语选择器：" + ref)
                elif ref.startswith("domain:"):
                    if ref[7:] not in DOMAIN_NAMES:
                        raise LayoutError("未声明的领域选择器：" + ref)
                else:
                    source_ref(ref)
            for option in module.get("options", {}).values():
                if option.get("type") not in ("text", "longtext", "number", "range", "bool", "select", "color") or not option.get("label") or "default" not in option:
                    raise LayoutError("选项必须声明有效 type、label 和 default")
                if option["type"] == "select" and option["default"] not in [c.get("value") for c in option.get("choices", [])]:
                    raise LayoutError("select 默认值必须位于 choices 中")
            if module.get("tier") not in ("full", "half", "third") or not module.get("renderer"):
                raise LayoutError("模块必须声明 tier 与 renderer")
        for module in manifest.get("slotModules", {}).values():
            slots = module.get("slots", [])
            if module.get("tier") not in ("half", "third") or len(slots) != {"half":2,"third":3}.get(module.get("tier")) or len(set(slots)) != len(slots):
                raise LayoutError("槽位数量必须与档位一致，且名称不能重复")
        # Synthetic facts exercise all item bindings without depending on a
        # retired rendered-report fixture.
        snapshot = json.loads((ROOT / "templates/_toolkit/dataset/analysis.json").read_text(encoding="utf-8"))
        layout = expand(manifest, snapshot)
        errors.extend(issue["message"] for issue in layout["issues"] if issue["code"] != "instance")
        html.render(manifest["id"], snapshot, layout, root=folder.parent)
        def visit(nodes, stack=()):
            for node in nodes:
                if node.get("source"):
                    source_ref(node["source"])
                if "contents" in node or "ops" in node or "span" in node or "slotModule" in node:
                    raise LayoutError("版面节点包含无效字段")
                if node.get("module") and node["module"] not in manifest["modules"]:
                    raise LayoutError("版面引用了未声明的模块")
                if node.get("background") and node["background"] not in manifest.get("slotModules", {}):
                    raise LayoutError("版面引用了未声明的背景")
                if "modules" in node:
                    visit(node["modules"], stack)
                group = node.get("group")
                if group:
                    if group in stack or group not in manifest.get("groups", {}):
                        raise LayoutError("模块组引用不存在或存在循环")
                    visit(manifest["groups"][group]["items"], stack+(group,))
                if "items" in node:
                    visit(node["items"], stack)
        visit(manifest.get("defaultPlan", []))
        visit(manifest.get("personalPlan", []))
        personal = expand(manifest, snapshot, scope="person")
        errors.extend(issue["message"] for issue in personal["issues"])
        for group in manifest.get("groups", {}).values():
            visit(group.get("items", []))
    except (ValueError, KeyError, TypeError, OSError, html.TemplateError) as error:
        errors.append(str(error))
    return errors

def main(argv=None):
    folders = [Path(p) for p in (sys.argv[1:] if argv is None else argv)]
    if not folders:
        folders = [p for p in (ROOT / "templates").iterdir() if p.is_dir() and not p.name.startswith(("_", "."))]
    failed = False
    for folder in folders:
        errors = check(folder)
        failed |= bool(errors)
        print(folder.name + (": FAIL" if errors else ": OK"))
        for message in errors:
            print("  " + message)
    return int(failed)

if __name__ == "__main__":
    raise SystemExit(main())
