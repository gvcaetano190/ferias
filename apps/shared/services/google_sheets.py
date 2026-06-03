from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings

try:
    import gspread
except ModuleNotFoundError:  # pragma: no cover
    gspread = None

try:
    from google.oauth2.service_account import Credentials
except ModuleNotFoundError:  # pragma: no cover
    Credentials = None


def extract_sheet_id(url: str) -> str | None:
    if not url:
        return None

    patterns = [
        r"/spreadsheets/d/([a-zA-Z0-9-_]+)",
        r"id=([a-zA-Z0-9-_]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def build_export_url(sheet_id: str, file_format: str = "xlsx", gid: str | None = None) -> str:
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format={file_format}"
    if gid:
        url += f"&gid={gid}"
    return url


def resolve_credentials_path() -> Path:
    configured_path = getattr(settings, "GOOGLE_SERVICE_ACCOUNT_FILE", None)
    if configured_path and configured_path.exists():
        return configured_path

    legacy_path = settings.BASE_DIR / "credenciais.json"
    if legacy_path.exists():
        return legacy_path

    return configured_path or legacy_path


def build_gspread_client():
    if gspread is None or Credentials is None:
        return None

    credentials_path = resolve_credentials_path()
    if not credentials_path.exists():
        return None

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_file(str(credentials_path), scopes=scopes)
    return gspread.authorize(creds)
