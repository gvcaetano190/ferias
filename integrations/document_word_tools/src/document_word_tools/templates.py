from __future__ import annotations

from pathlib import Path

from .config import DocumentToolSettings


def listar_templates(settings: DocumentToolSettings) -> dict[str, object]:
    pdf_templates = _list_files(settings.base_dir / settings.pdf_templates_dir, ".pdf")
    docx_templates = _list_files(settings.base_dir / settings.templates_dir, ".docx")
    return {
        "status": "ok",
        "templates": {
            "pdf": pdf_templates,
            "docx": docx_templates,
        },
        "total": len(pdf_templates) + len(docx_templates),
    }


def _list_files(directory: Path, suffix: str) -> list[dict[str, str]]:
    if not directory.exists():
        return []
    files = []
    for path in sorted(directory.glob(f"*{suffix}")):
        files.append(
            {
                "nome": path.name,
                "caminho": str(path.resolve()),
                "tipo": suffix.lstrip("."),
            }
        )
    return files
