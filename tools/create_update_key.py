"""Create the encrypted Ed25519 key for signing GroupRecap updates."""

import argparse
from getpass import getpass
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, Encoding, PrivateFormat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error('把发行签名私钥保存到仓库之外')
    if destination.exists():
        parser.error('目标文件已存在')
    password = getpass('发布签名口令：')
    if not password or password != getpass('再次输入口令：'):
        parser.error('两次口令必须一致且不能为空')
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(password.encode()))
    with destination.open('xb') as output:
        output.write(data)
    print(destination)


if __name__ == '__main__':
    main()
