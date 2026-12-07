"""Filesystem and Azure Blob object stores with optimistic writes."""
import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from filelock import FileLock


class Conflict(RuntimeError):
    """Another writer updated the same object."""


class Storage(Protocol):
    def read(self, key: str) -> tuple[bytes | None, str | None]: ...
    def write(self, key: str, contents: bytes, *, expected: str | None) -> None: ...


class FileStorage:
    def __init__(self, root: Path):
        self.root = root

    def read(self, key: str) -> tuple[bytes | None, str | None]:
        try:
            data = (self.root / key).read_bytes()
        except FileNotFoundError:
            return None, None
        return data, hashlib.sha256(data).hexdigest()

    def write(self, key: str, contents: bytes, *, expected: str | None) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path) + ".lock"):
            if self.read(key)[1] != expected:
                raise Conflict(key)
            temp = path.with_name(f".{path.name}-{uuid4().hex}.tmp")
            try:
                temp.write_bytes(contents)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)


class BlobStorage:
    """Use managed identity in Functions and developer credentials locally."""

    def __init__(self, url: str, client=None):
        if client is None:
            from azure.identity import DefaultAzureCredential
            from azure.storage.blob import BlobServiceClient

            client = BlobServiceClient(url, credential=DefaultAzureCredential())
        self.client = client

    def _blob(self, key: str):
        container, blob = key.split("/", 1)
        return self.client.get_blob_client(container=container, blob=blob)

    def read(self, key: str) -> tuple[bytes | None, str | None]:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            download = self._blob(key).download_blob()
            return download.readall(), download.properties.etag
        except ResourceNotFoundError:
            return None, None

    def write(self, key: str, contents: bytes, *, expected: str | None) -> None:
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceExistsError, ResourceModifiedError

        options = {}
        if expected is not None:
            options = {"etag": expected, "match_condition": MatchConditions.IfNotModified}
        try:
            self._blob(key).upload_blob(contents, overwrite=expected is not None, **options)
        except (ResourceExistsError, ResourceModifiedError) as exc:
            raise Conflict(key) from exc


def update(storage: Storage, key: str, merge: Callable[[bytes | None], bytes]) -> bytes:
    """Retry a read/merge/write if a concurrent run wins the write."""
    for _ in range(6):
        previous, version = storage.read(key)
        result = merge(previous)
        if result == previous:
            return result
        try:
            storage.write(key, result, expected=version)
        except Conflict:
            continue
        return result
    raise Conflict(f"Concurrent writes prevented updating {key}.")


def json_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
