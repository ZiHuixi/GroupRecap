"""Generate the version index to upload alongside a GroupRecap release."""

import argparse
import json
from pathlib import Path

from app import __version__
from app.deliver.html import list_templates
from app.infra.updates import RELEASE_INDEX_NAME
from app.versioning import parse_release_version


def write_release_index(template_root: Path, destination: Path, version: str = __version__) -> Path:
    if parse_release_version(version) is None:
        raise ValueError("Invalid application release version")
    templates = {item["id"]: item["version"] for item in list_templates(template_root)}
    if not templates:
        raise ValueError(f"No installed templates under {template_root}")
    target = destination / RELEASE_INDEX_NAME
    destination.mkdir(parents=True, exist_ok=True)
    document = {"schema": 1, "appVersion": version, "templates": templates}
    target.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template_root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(write_release_index(args.template_root, args.destination))


if __name__ == "__main__":
    main()
