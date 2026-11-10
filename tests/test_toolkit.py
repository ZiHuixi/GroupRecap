from pathlib import Path
import json
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_theme
import theme

def test_installed_theme_passes():
    assert check_theme.check(ROOT / "templates/ring") == []

def test_checker_reports_invalid_files(tmp_path):
    assert check_theme.check(tmp_path)
    (tmp_path / "manifest.json").write_text("{bad", encoding="utf8")
    assert check_theme.check(tmp_path)

def test_scaffold_has_only_current_sources_and_fields():
    manifest = theme.SCAFFOLD_MANIFEST
    assert "version" not in manifest and "formatVersion" not in manifest
    assert all("::" in value for mod in manifest["modules"].values() for value in mod.get("inputs", {}).values())

def test_theme_tool_rejects_bad_id():
    result = subprocess.run([sys.executable, "tools/theme.py", "new", "../escape"], cwd=ROOT, capture_output=True)
    assert result.returncode != 0
