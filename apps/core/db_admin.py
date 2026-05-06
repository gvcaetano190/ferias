from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import connections


@dataclass(frozen=True)
class DatabaseBackupFile:
    name: str
    path: Path
    size: int
    modified_at: datetime

    @property
    def size_label(self) -> str:
        units = ["bytes", "KB", "MB", "GB", "TB"]
        size = float(self.size)
        unit_index = 0
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        if unit_index == 0:
            return f"{int(size)} {units[unit_index]}"
        return f"{size:.1f} {units[unit_index]}"


class DatabaseAdminService:
    def __init__(
        self,
        *,
        database_path: Path | None = None,
        backup_dir: Path | None = None,
    ) -> None:
        self.database_path = Path(database_path or settings.DATABASES["default"]["NAME"]).resolve()
        self.backup_dir = Path(backup_dir or (settings.DATA_DIR / "backups")).resolve()
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def list_backups(self) -> list[DatabaseBackupFile]:
        items: list[DatabaseBackupFile] = []
        for path in sorted(self.backup_dir.glob("*.sqlite"), key=lambda item: item.stat().st_mtime, reverse=True):
            stat = path.stat()
            items.append(
                DatabaseBackupFile(
                    name=path.name,
                    path=path,
                    size=stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime),
                )
            )
        return items

    def create_backup(self, *, label: str = "manual") -> Path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = self.backup_dir / f"controle_ferias_{label}_{timestamp}.sqlite"
        source_connection = sqlite3.connect(str(self.database_path))
        try:
            target_connection = sqlite3.connect(str(target))
            try:
                source_connection.backup(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()
        return target

    def save_uploaded_backup(self, uploaded_file: UploadedFile) -> Path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = Path(uploaded_file.name or "restore.sqlite").name
        target = self.backup_dir / f"upload_{timestamp}_{safe_name}"
        with target.open("wb") as handle:
            for chunk in uploaded_file.chunks():
                handle.write(chunk)
        return target

    def find_backup(self, backup_name: str) -> Path | None:
        candidate = (self.backup_dir / backup_name).resolve()
        if candidate.parent != self.backup_dir:
            return None
        if not candidate.exists() or not candidate.is_file():
            return None
        return candidate

    def restore_backup(self, source_path: Path | str) -> Path:
        source = Path(source_path).resolve()
        if not source.exists():
            raise FileNotFoundError(f"Backup nao encontrado: {source}")

        safeguard = self.create_backup(label="auto_before_restore")

        for connection in connections.all():
            connection.close()

        source_connection = sqlite3.connect(str(source))
        try:
            target_connection = sqlite3.connect(str(self.database_path))
            try:
                source_connection.backup(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()

        return safeguard

    def export_backup_copy(self, backup_name: str, *, destination_dir: Path) -> Path:
        source = self.find_backup(backup_name)
        if source is None:
            raise FileNotFoundError(f"Backup nao encontrado: {backup_name}")
        destination_dir.mkdir(parents=True, exist_ok=True)
        target = destination_dir / source.name
        shutil.copy2(source, target)
        return target
