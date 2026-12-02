"""The signed Windows package descriptor embedded in a release index."""

import base64
import json
import re

from ..versioning import parse_release_version

UPDATE_KEY_NAME = 'grouprecap-update-key.pub'
MAX_PACKAGE_BYTES = 4 * 1024**3


def package_payload(version, package):
    if parse_release_version(version) is None or not isinstance(package, dict):
        raise ValueError('无效的更新包版本')
    filename = f'GroupRecap-v{version}-win64.zip'
    if (set(package) - {'file', 'bytes', 'sha256', 'databaseFormat', 'corpusFormat', 'signature'}
            or package.get('file') != filename or type(package.get('bytes')) is not int
            or not 0 < package['bytes'] <= MAX_PACKAGE_BYTES
            or not isinstance(package.get('sha256'), str)
            or not re.fullmatch(r'[a-f0-9]{64}', package['sha256'])
            or any(type(package.get(key)) is not int or package[key] < 1
                   for key in ('databaseFormat', 'corpusFormat'))):
        raise ValueError('无效的 Windows 更新包描述')
    value = {'appVersion': version, **{key: package[key] for key in ('file', 'bytes', 'sha256', 'databaseFormat', 'corpusFormat')}}
    return b'GroupRecap Windows update v1\n' + json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')


def verify_package(version, package, key_path):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    payload = package_payload(version, package)
    try:
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key_path.read_bytes().strip(), validate=True))
        signature = base64.b64decode(package['signature'], validate=True)
        public.verify(signature, payload)
    except (KeyError, ValueError, TypeError, InvalidSignature, OSError) as error:
        raise ValueError('更新包的发布签名无法验证') from error
