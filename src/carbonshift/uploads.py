"""Validate CSV files and persist private copies under the signed-in account."""
import csv
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from io import StringIO
from pathlib import PurePosixPath
from uuid import uuid4

import pandas as pd

from carbonshift.accounts import Account
from carbonshift.storage import Storage

MAX_FILE_MB = 5
MAX_ROWS = 50_000
MAX_COLUMNS = 100
PREVIEW_ROWS = 500
UPLOAD_ROOT = "dashboard-data/uploads/"


@dataclass(frozen=True)
class Upload:
    key: str
    filename: str
    uploaded_at: datetime


@dataclass(frozen=True)
class Preview:
    rows: int
    columns: int
    data: pd.DataFrame


def parse_csv(payload: bytes) -> Preview:
    """Check the entire CSV while keeping the preview memory bounded."""
    if not 0 < len(payload) <= MAX_FILE_MB * 1024**2:
        raise ValueError(f"Choose a nonempty CSV up to {MAX_FILE_MB} MB.")
    try:
        source = payload.decode("utf-8-sig")
        if "\x00" in source:
            raise ValueError("Choose a UTF-8 CSV text file.")
        reader = csv.reader(StringIO(source, newline=""), strict=True)
        headings = [col.strip() for col in next(reader, [])]
        columns = len(headings)
        if (
            not 1 <= columns <= MAX_COLUMNS
            or any(not col or len(col) > 200 for col in headings)
            or len(set(headings)) != columns
        ):
            raise ValueError(f"Supply a header row with up to {MAX_COLUMNS} distinct, nonempty names.")
        samples = []
        rows = 0
        for row in reader:
            if not row:
                continue
            rows += 1
            if len(row) != columns:
                raise ValueError(f"CSV line {reader.line_num} has {len(row)} fields. Expected {columns}.")
            if rows > MAX_ROWS:
                raise ValueError(f"Use a CSV with at most {MAX_ROWS:,} data rows.")
            if rows <= PREVIEW_ROWS:
                samples.append(row)
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError("Use a valid, comma-separated UTF-8 CSV.") from error
    if not rows:
        raise ValueError("The CSV must contain at least one data row.")
    return Preview(rows, columns, pd.DataFrame(samples, columns=headings))


def save_upload(storage: Storage, account: Account, filename: str, payload: bytes) -> tuple[Upload, Preview]:
    """Store the validated, original CSV and return a receipt after the write."""
    name = PurePosixPath(filename.replace("\\", "/")).name
    if not name.lower().endswith(".csv"):
        raise ValueError("Choose a file with a .csv extension.")
    safe_name = re.sub(r"[^A-Za-z0-9. _-]", "_", name[:-4]).strip(" ._")[:100] or "upload"
    preview = parse_csv(payload)
    uploaded_at = datetime.now(UTC)
    token = uploaded_at.strftime("%Y%m%dT%H%M%S%f") + "-" + uuid4().hex
    filename = safe_name + ".csv"
    key = f"{UPLOAD_ROOT}{account.key}/{token}--{filename}"
    storage.write(key, payload, expected=None)
    return Upload(key, filename, uploaded_at), preview


def list_uploads(storage: Storage, account: Account) -> list[Upload]:
    prefix = f"{UPLOAD_ROOT}{account.key}/"
    recent = []
    for key in sorted(storage.list_keys(prefix), reverse=True):
        if not key.startswith(prefix) or not key.endswith(".csv"):
            continue
        identifier, separator, filename = key.removeprefix(prefix).partition("--")
        if not separator or "/" in filename:
            continue
        try:
            stamp = datetime.strptime(identifier.split("-", 1)[0], "%Y%m%dT%H%M%S%f").replace(tzinfo=UTC)
        except ValueError:
            continue
        recent.append(Upload(key, filename, stamp))
    return recent


def load_upload(storage: Storage, account: Account, upload: Upload) -> Preview:
    prefix = f"{UPLOAD_ROOT}{account.key}/"
    if not upload.key.startswith(prefix) or "/" in upload.key.removeprefix(prefix):
        raise ValueError("That upload is unavailable.")
    payload, _ = storage.read(upload.key)
    if payload is None:
        raise ValueError("That upload is unavailable.")
    return parse_csv(payload)
