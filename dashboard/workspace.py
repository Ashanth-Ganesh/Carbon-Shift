"""Sign-in and CSV upload views for the private workspace."""
import hmac
import logging
import os
import secrets
from time import monotonic

import streamlit as st

from carbonshift.accounts import AttemptLimit, authenticate, register
from carbonshift.config import Settings
from carbonshift.storage import BlobStorage, Conflict, FileStorage, StorageUnavailable
from carbonshift.uploads import MAX_FILE_MB, PREVIEW_ROWS, list_uploads, load_upload, save_upload

log = logging.getLogger(__name__)
SESSION_SECONDS = 2 * 60 * 60
STORAGE_ERRORS = (OSError, StorageUnavailable, Conflict)


@st.cache_resource
def limiter():
    return AttemptLimit()


@st.cache_resource
def blob_store(url: str):
    return BlobStorage(url, managed_identity=True)


def workspace_storage(settings: Settings):
    if settings.workspace_backend == "blob":
        return blob_store(settings.workspace_url)
    return FileStorage(settings.data_root)


def active_account():
    session = st.session_state.get("workspace_session")
    if session and session[1] > monotonic():
        return session[0]
    clear_session()
    return None


def clear_session():
    for key in ("workspace_session", "workspace_receipt"):
        st.session_state.pop(key, None)


def login_page(settings: Settings):
    if settings.workspace_backend == "disabled":
        st.info("Accounts are unavailable on this deployment.")
        return
    account = active_account()
    if account:
        st.success(f"Signed in as {account.username}.")
        st.write("Open Data Upload to save or view your CSV files.")
        if st.button("Sign out"):
            clear_session()
            st.rerun()
        return

    invite = os.getenv("CARBONSHIFT_WORKSPACE_INVITE_CODE", "")
    can_register = settings.workspace_backend == "filesystem" or len(invite) >= 16
    create = st.checkbox("Create an account") if can_register else False
    with st.form("workspace_login", clear_on_submit=True, border=True):
        username = st.text_input("Username", max_chars=32)
        email = st.text_input("Email", max_chars=254)
        password = st.text_input("Password", type="password", max_chars=128)
        if create and invite:
            supplied_invite = st.text_input("Invite code", type="password", max_chars=256)
        else:
            supplied_invite = ""
        if create:
            st.caption("Use a password with at least 12 characters.")
        submit = st.form_submit_button("Create account" if create else "Sign in", type="primary")

    if not submit:
        return
    if "workspace_browser" not in st.session_state:
        st.session_state.workspace_browser = secrets.token_hex(16)
    if not limiter().allow("browser:" + st.session_state.workspace_browser, "user:" + username.strip().lower()):
        st.warning("Too many attempts. Try again in a minute.")
        return
    if create and invite and not hmac.compare_digest(supplied_invite.encode(), invite.encode()):
        st.error("The invite code is invalid.")
        return
    try:
        storage = workspace_storage(settings)
        if create:
            account = register(storage, username, email, password)
        else:
            account = authenticate(storage, username, email, password)
    except ValueError as error:
        st.error(str(error))
        return
    except STORAGE_ERRORS:
        log.warning("Workspace credentials could not be loaded or saved.")
        st.error("Account storage is temporarily unavailable.")
        return
    if account is None:
        st.error("The username, email, or password is incorrect.")
        return
    st.session_state.workspace_session = (account, monotonic() + SESSION_SECONDS)
    st.rerun()


def upload_page(settings: Settings):
    if settings.workspace_backend == "disabled":
        st.info("CSV storage is unavailable on this deployment.")
        return
    account = active_account()
    if not account:
        st.info("Sign in on the Login page to upload and view your CSV files.")
        return

    destination = "Azure Blob Storage" if settings.workspace_backend == "blob" else "local workspace storage"
    st.caption(f"Upload a UTF-8 CSV up to {MAX_FILE_MB} MB. Files are private to your account.")
    try:
        storage = workspace_storage(settings)
        file = st.file_uploader("Choose a CSV", type=["csv"], key="workspace_file_" + account.key)
        if st.button("Upload CSV", type="primary", disabled=file is None) and file is not None:
            upload, preview = save_upload(storage, account, file.name, file.getvalue())
            st.session_state.workspace_receipt = (account.key, upload.key, upload.filename, preview.rows)
            st.session_state.pop("workspace_selection_" + account.key, None)
        receipt = st.session_state.get("workspace_receipt")
        if receipt and receipt[0] == account.key:
            st.success(f"{receipt[2]} was uploaded to {destination}. {receipt[3]:,} rows validated.")
        uploads = list_uploads(storage, account)
        if not uploads:
            return
        st.subheader("Your uploaded data")
        selected = st.selectbox(
            "Uploaded CSV", uploads,
            format_func=lambda item: f"{item.filename} · {item.uploaded_at:%Y-%m-%d %H:%M:%S} UTC",
            key="workspace_selection_" + account.key,
        )
        preview = load_upload(storage, account, selected)
        st.caption(f"{preview.rows:,} rows · {preview.columns:,} columns · showing up to {PREVIEW_ROWS:,} rows")
        st.dataframe(preview.data, hide_index=True, width="stretch")
    except ValueError as error:
        st.error(str(error))
    except STORAGE_ERRORS:
        log.warning("Workspace CSV storage could not be accessed.")
        st.error("CSV storage is temporarily unavailable. Check your uploaded files before retrying.")
