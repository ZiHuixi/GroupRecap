"""Generate the version index to upload alongside a GroupRecap release."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path

from app import __version__
from app.corpus.schema import SCHEMA_VERSION
from app.deliver.html import list_templates
from app.infra.db import DATABASE_FORMAT
from app.infra.update_package import package_payload
from app.infra.updates import RELEASE_INDEX_NAME
from app.versioning import parse_release_version


def load_signing_key(path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    password = os.environ.get('GROUPRECAP_SIGNING_PASSWORD')
    key = load_pem_private_key(path.read_bytes(), password.encode() if password else None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError('需要 Ed25519 发布签名密钥')
    return key


def public_key_text(key):
    return base64.b64encode(key.public_key().public_bytes_raw()) + b'\n'


def write_release_index(template_root: Path, destination: Path, version: str = __version__, *,
                        archive: Path | None = None, signing_key=None) -> Path:
    if parse_release_version(version) is None:
        raise ValueError("Invalid application release version")
    templates = {item["id"]: item["version"] for item in list_templates(template_root)}
    if not templates:
        raise ValueError(f"No installed templates under {template_root}")
    target = destination / RELEASE_INDEX_NAME
    destination.mkdir(parents=True, exist_ok=True)
    document = {"schema": 1, "appVersion": version, "templates": templates}
    if archive is not None and signing_key is not None:
        with archive.open('rb') as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        package = {'file': archive.name, 'bytes': archive.stat().st_size,
                   'sha256': digest.hexdigest(), 'databaseFormat': DATABASE_FORMAT, 'corpusFormat': SCHEMA_VERSION}
        package['signature'] = base64.b64encode(signing_key.sign(package_payload(version, package))).decode('ascii')
        document['windows'] = package
    target.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template_root", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument('--zip', type=Path, help='现有的 Windows 发行 ZIP')
    parser.add_argument('--signing-key', type=Path, help='Ed25519 发布签名私钥')
    args = parser.parse_args()
    if bool(args.zip) != bool(args.signing_key):
        parser.error('--zip 和 --signing-key 必须成对指定')
    key = load_signing_key(args.signing_key) if args.signing_key else None
    print(write_release_index(args.template_root, args.destination, archive=args.zip, signing_key=key))


if __name__ == "__main__":
    main()
