from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class SpreadsheetSnapshot:
    records: list[dict[str, Any]]
    sheets: list[dict[str, Any]]
    content_hash: str
    source: str
    file_label: str
