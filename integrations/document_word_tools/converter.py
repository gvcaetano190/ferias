from __future__ import annotations

from pathlib import Path

from .reader import ler_docx_texto, ler_pdf_texto


def documento_para_markdown(caminho: str | Path) -> str:
    path = Path(caminho)

    if path.suffix.lower() == ".docx":
        markdown = _converter_markitdown(path)
        return markdown if markdown else _texto_para_markdown(ler_docx_texto(path))

    if path.suffix.lower() == ".pdf":
        markdown = _converter_docling(path)
        return markdown if markdown else ler_pdf_texto(path)

    raise ValueError("Formato nao suportado para conversao. Use .docx ou .pdf.")


def _converter_markitdown(path: Path) -> str | None:
    try:
        from markitdown import MarkItDown
    except ImportError:
        return None

    result = MarkItDown().convert(str(path))
    return getattr(result, "text_content", None)


def _converter_docling(path: Path) -> str | None:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError:
        return None

    result = DocumentConverter().convert(str(path))
    return result.document.export_to_markdown()


def _texto_para_markdown(texto: str) -> str:
    linhas = [linha.strip() for linha in texto.splitlines() if linha.strip()]
    return "\n\n".join(linhas)

