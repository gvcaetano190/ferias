from __future__ import annotations

from pathlib import Path

from docx import Document
from pypdf import PdfReader


def ler_docx_texto(caminho: str | Path) -> str:
    doc = Document(str(caminho))
    partes: list[str] = []

    for paragraph in doc.paragraphs:
        texto = paragraph.text.strip()
        if texto:
            partes.append(texto)

    for tabela in doc.tables:
        for linha in tabela.rows:
            celulas = [celula.text.strip() for celula in linha.cells]
            if any(celulas):
                partes.append(" | ".join(celulas))

    for section in doc.sections:
        partes.extend(_paragraphs_text(section.header.paragraphs))
        partes.extend(_paragraphs_text(section.footer.paragraphs))

    return "\n".join(partes)


def ler_pdf_texto(caminho: str | Path) -> str:
    reader = PdfReader(str(caminho))
    paginas = []
    for index, page in enumerate(reader.pages, start=1):
        texto = page.extract_text() or ""
        if texto.strip():
            paginas.append(f"## Pagina {index}\n\n{texto.strip()}")
    return "\n\n".join(paginas)


def _paragraphs_text(paragraphs) -> list[str]:
    textos = []
    for paragraph in paragraphs:
        texto = paragraph.text.strip()
        if texto:
            textos.append(texto)
    return textos

