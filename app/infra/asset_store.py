"""Content-addressed binary resources, isolated by retained input identity."""
import hashlib
import os
from pathlib import Path
import re
import uuid

from .analysis_store import analysis_path

_RESOURCE = re.compile(r"^[a-f0-9]{64}$")


def resource_path(root, input_id, resource_id):
    if not isinstance(resource_id, str) or not _RESOURCE.fullmatch(resource_id):
        raise ValueError("Invalid resource identity")
    folder = analysis_path(Path(root), input_id).with_suffix("")
    target = (folder / (resource_id + ".webp")).resolve()
    if not target.is_relative_to(Path(root).resolve()):
        raise ValueError("Resource escapes storage")
    return target


def publish(root, input_id, data):
    resource_id = hashlib.sha256(data).hexdigest()
    target = resource_path(root, input_id, resource_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != resource_id:
        temp = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temp.write_bytes(data)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    return resource_id


def read(root, input_id, resource_id):
    data = resource_path(root, input_id, resource_id).read_bytes()
    if hashlib.sha256(data).hexdigest() != resource_id:
        raise ValueError("Resource content does not match identity")
    return data


def delete_input(root, input_id):
    folder = analysis_path(Path(root), input_id).with_suffix("")
    if folder.is_symlink() or folder.resolve().parent != Path(root).resolve():
        raise ValueError("Resource directory escapes storage")
    if folder.is_dir():
        for path in folder.iterdir():
            # Generated flat files only; never follow resource symlinks.
            if path.is_symlink() or path.is_file():
                path.unlink()
        folder.rmdir()
