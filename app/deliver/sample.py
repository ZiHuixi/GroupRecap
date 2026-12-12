"""Read-only sample. Never open the user's archive, job registry or export history."""
import base64
import hashlib
import json
from pathlib import Path

from ..compose.expand import expand
from ..declare.analysis import validate_analysis
from .analysis import render_analysis
from .assets import load_avatars
from .html import read_manifest, template_root


def _uri(data: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def sample_media(root: Path, snapshot: dict) -> dict:
    """Resolve the synthetic sticker hashes against the bundled Fluent artwork."""
    top = snapshot["measures"]["pack.top"]
    wanted = set(top["main"]["rows"])
    personal = {}
    for pid, cell in top["personal"]["rows"].items():
        rows = cell.get("x", {}).get("top", [])
        if rows:
            personal[pid] = rows
            wanted.update(row["md5"] for row in rows)
    images = {}
    for path in sorted((root / "emoji-pop/assets/emoji").glob("*.png")):
        data = path.read_bytes()
        key = hashlib.md5(data).hexdigest()
        if key in wanted:
            images[key] = _uri(data)
    return {"images": images, "personal": personal, "summary": {"selected": len(images)}}


def render_sample(snapshot, layout, *, root, avatars):
    """Use local artwork for the public fixture, including its offline license."""
    assets = template_root()
    media = sample_media(assets, snapshot)
    avatars = dict(avatars or {})
    icon = assets / "emoji-pop/assets/emoji/trophy.png"
    if icon.is_file():
        avatars["__group__"] = _uri(icon.read_bytes())
    document = render_analysis(snapshot, layout, root=root, avatars=avatars, media=media)
    if media["images"] or "__group__" in avatars:
        license_path = assets / "emoji-pop/assets/FLUENT-EMOJI-LICENSE.txt"
        notice = _uri(license_path.read_bytes(), "text/plain")
        document = document.replace("</head>", f'<link rel="license" href="{notice}"></head>', 1)
    return document


def sample_document() -> str:
    root = template_root()
    folder = root / "_sample"
    if not folder.is_dir():
        folder = root / "_toolkit/dataset"
    snapshot = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    validate_analysis(snapshot)
    if snapshot["analysisId"] != "toolkit":
        raise ValueError("示例数据不匹配")
    snapshot["group"]["name"] += " · 示例群"
    # Omit the synthetic group number and any external avatar references.
    snapshot["group"]["id"] = ""
    for member in snapshot["roster"]:
        member.pop("avatarUrl", None)
    avatars = load_avatars(folder / "avatars.zip", [m["pid"] for m in snapshot["roster"]]).as_data_uris()
    layout = expand(read_manifest(root / "standard"), snapshot)
    return render_sample(snapshot, layout, root=root, avatars=avatars)
