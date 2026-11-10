"""Binary resource references are stable, verified and confined to their store."""
import hashlib

import pytest

from app.infra import asset_store


def test_binary_dedup_integrity_and_last_input_cleanup(tmp_path):
    resource = asset_store.publish(tmp_path, "input-one", b"binary")
    assert resource == hashlib.sha256(b"binary").hexdigest()
    assert asset_store.publish(tmp_path, "input-one", b"binary") == resource
    assert len(list((tmp_path / "input-one").iterdir())) == 1
    assert asset_store.read(tmp_path, "input-one", resource) == b"binary"
    path = asset_store.resource_path(tmp_path, "input-one", resource)
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="identity"):
        asset_store.read(tmp_path, "input-one", resource)
    asset_store.delete_input(tmp_path, "input-one")
    assert not (tmp_path / "input-one").exists()


@pytest.mark.parametrize("input_id,resource", [("../outside", "a" * 64), ("valid", "../outside"), ("valid", "a" * 64 + ".webp")])
def test_resource_paths_reject_untrusted_names(tmp_path, input_id, resource):
    with pytest.raises(ValueError):
        asset_store.resource_path(tmp_path, input_id, resource)
