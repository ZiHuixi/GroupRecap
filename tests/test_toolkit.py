from pathlib import Path
import json
import subprocess
import sys
from app.declare.registry import OUTPUTS_BY_REF
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_theme
import theme

def test_installed_theme_passes():
    assert check_theme.check(ROOT / "templates/standard") == []

def test_showroom_theme_has_a_dedicated_module_for_each_named_output():
    manifest = json.loads((ROOT / "templates/standard/manifest.json").read_text(encoding="utf8"))
    result = theme.coverage(manifest)
    assert result["total"] == result["covered"] == len(OUTPUTS_BY_REF)
    assert not result["missing"]
    assert all(any(manifest["modules"][key]["tier"] == "full"
                   and row["ref"] in manifest["modules"][key].get("accepts", [])
                   for key in row["modules"]) for row in result["outputs"])
    assert len(manifest["defaultPlan"]) < len(manifest["modules"])

def test_catalog_filtered_counts_match_filtered_items(tmp_path):
    target = tmp_path / "catalog.json"
    assert theme.main(["catalog", "--item", "time.hour,social.balance", "--out", str(target)]) == 0
    result = json.loads(target.read_text(encoding="utf8"))
    assert {row["id"] for row in result["items"]} == {"time.hour", "social.balance"}
    assert result["counts"] == {"items": 2, "outputs": sum(len(row["outputs"]) for row in result["items"])}
    assert all(out["example"] for row in result["items"] for out in row["outputs"].values())

def test_checker_reports_invalid_files(tmp_path):
    assert check_theme.check(tmp_path)
    (tmp_path / "manifest.json").write_text("{bad", encoding="utf8")
    assert check_theme.check(tmp_path)

def test_scaffold_has_only_current_sources_and_fields():
    manifest = json.loads((theme.SEED / "manifest.json").read_text(encoding="utf8"))
    assert manifest["version"] == "1.0.0" and "formatVersion" not in manifest
    assert all("::" in value for mod in manifest["modules"].values() for value in mod.get("inputs", {}).values())

def test_theme_tool_rejects_bad_id():
    result = subprocess.run([sys.executable, "tools/theme.py", "new", "../escape"], cwd=ROOT, capture_output=True)
    assert result.returncode != 0


def test_publish_copies_multiple_declared_asset_folders_and_excludes_private_notes(tmp_path, monkeypatch):
    import shutil
    themes = tmp_path / "templates"
    workshop = themes / "_workshop"
    shared = themes / "_shared"
    shared.mkdir(parents=True)
    for name in ("util.js", "stage.js", "reader.css"):
        shutil.copy2(ROOT / "templates/_shared" / name, shared / name)
    monkeypatch.setattr(theme, "THEMES", themes)
    monkeypatch.setattr(theme, "WORKSHOP", workshop)
    monkeypatch.setattr(theme, "verify_for_publish", lambda *_: None)
    assert theme.main(["new", "example"]) == 0
    source = workshop / "example"
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf8"))
    for name in ("scripts", "logic", "images", "icons"):
        (source / name).mkdir()
    shutil.copy2(source / "renderers.js", source / "scripts/main.js")
    (source / "logic/extra.js").write_text("window.EXTRA = true;", encoding="utf8")
    manifest["entry"]["scripts"] = ["scripts/main.js", "logic/extra.js"]
    manifest["assets"] = [{"path": "images/a.svg"}, {"path": "icons/b.svg"}]
    for path in ("images/a.svg", "icons/b.svg"):
        (source / path).write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf8")
    (source / "private-data.txt").write_text("private fixture", encoding="utf8")
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    assert theme.main(["publish", "example"]) == 0
    published = themes / "example"
    assert all((published / path).is_file() for path in ("scripts/main.js", "logic/extra.js", "images/a.svg", "icons/b.svg"))
    assert not (published / "private-data.txt").exists()
    assert not (published / ".devlog").exists()
    assert not (published / "renderers.js").exists()
