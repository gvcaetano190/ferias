from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DocumentToolSettings:
    """Configuracao de pastas seguras usadas pelas tools."""

    base_dir: Path = Path.cwd()
    uploads_dir: str = "uploads"
    outputs_dir: str = "saida"
    templates_dir: str = "templates_docx"
    pdf_templates_dir: str = "templates_pdf"
    logs_dir: str = "logs"
    max_text_chars: int = 30_000

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        return (
            (self.base_dir / self.uploads_dir).resolve(),
            (self.base_dir / self.outputs_dir).resolve(),
            (self.base_dir / self.templates_dir).resolve(),
            (self.base_dir / self.pdf_templates_dir).resolve(),
        )

    @property
    def output_root(self) -> Path:
        return (self.base_dir / self.outputs_dir).resolve()

    @property
    def audit_root(self) -> Path:
        return (self.base_dir / self.logs_dir).resolve()


DEFAULT_SETTINGS = DocumentToolSettings()
