"""Cover credential validation, per-account CSV access, and the Azure Blob adapter."""
from unittest.mock import Mock

import pandas as pd
import pytest

from carbonshift.accounts import ACCOUNT_ROOT, authenticate, register
from carbonshift.storage import BlobStorage, FileStorage
from carbonshift.uploads import list_uploads, load_upload, parse_csv, save_upload


def test_accounts_hash_password_and_require_all_credentials(tmp_path):
    storage = FileStorage(tmp_path)
    password = "reasonably-long-password"
    alice = register(storage, "Alice", "ALICE@example.org", password)
    stored, _ = storage.read(ACCOUNT_ROOT + alice.key + ".json")
    assert password.encode() not in stored
    assert authenticate(storage, "alice", "alice@example.org", password) == alice
    assert authenticate(storage, "alice", "other@example.org", password) is None
    assert authenticate(storage, "alice", "alice@example.org", "incorrect-password") is None
    assert authenticate(storage, "unknown", "alice@example.org", password) is None
    with pytest.raises(ValueError, match="already registered"):
        register(storage, "ALICE", "other@example.org", password)


def test_uploads_remain_private_and_load_the_exact_csv(tmp_path):
    storage = FileStorage(tmp_path)
    alice = register(storage, "alice", "alice@example.org", "alice-test-password")
    bob = register(storage, "bob", "bob@example.org", "bob-test-password")
    content = b'zone,reading\n"East, US",123\n'
    uploaded, preview = save_upload(storage, alice, "../grid.CSV", content)
    assert uploaded.filename == "grid.csv"
    assert storage.read(uploaded.key)[0] == content
    assert list_uploads(storage, alice) == [uploaded]
    assert list_uploads(storage, bob) == []
    assert preview.rows == 1 and preview.columns == 2
    pd.testing.assert_frame_equal(load_upload(storage, alice, uploaded).data, preview.data)
    with pytest.raises(ValueError, match="unavailable"):
        load_upload(storage, bob, uploaded)


@pytest.mark.parametrize("content", [b"", b"a,a\n1,2", b"a,b\n1", b"a\n", b"a\n\x00", b"a\n\xff"])
def test_invalid_csv_is_rejected(content):
    with pytest.raises(ValueError):
        parse_csv(content)


def test_blob_adapter_uploads_original_csv_and_lists_the_account_prefix():
    client = Mock()
    container = client.get_container_client.return_value
    container.list_blob_names.return_value = ["uploads/test/file.csv"]
    store = BlobStorage("https://example.invalid", client)
    store.write("dashboard-data/uploads/test/file.csv", b"field\n1\n", expected=None)
    client.get_blob_client.assert_called_once_with(container="dashboard-data", blob="uploads/test/file.csv")
    args, kwargs = client.get_blob_client.return_value.upload_blob.call_args
    assert args == (b"field\n1\n",)
    assert kwargs["overwrite"] is False
    assert kwargs["content_settings"].content_type == "text/csv; charset=utf-8"
    assert store.list_keys("dashboard-data/uploads/test/") == ["dashboard-data/uploads/test/file.csv"]
    container.list_blob_names.assert_called_once_with(name_starts_with="uploads/test/")
