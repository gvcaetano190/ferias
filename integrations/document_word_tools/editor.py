from __future__ import annotations

from pathlib import Path

from docx import Document


def substituir_texto_docx(
    entrada: str | Path,
    saida: str | Path,
    substituicoes: dict[str, str],
) -> None:
    doc = Document(str(entrada))

    for paragraph in doc.paragraphs:
        _replace_in_paragraph(paragraph, substituicoes)

    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    _replace_in_paragraph(paragraph, substituicoes)

    for section in doc.sections:
        for paragraph in section.header.paragraphs:
            _replace_in_paragraph(paragraph, substituicoes)
        for paragraph in section.footer.paragraphs:
            _replace_in_paragraph(paragraph, substituicoes)

    doc.save(str(saida))


def _replace_in_paragraph(paragraph, substituicoes: dict[str, str]) -> None:
    if not paragraph.text:
        return

    changed = False
    for antigo, novo in substituicoes.items():
        if antigo not in paragraph.text:
            continue

        replaced_inside_run = False
        for run in paragraph.runs:
            if antigo in run.text:
                run.text = run.text.replace(antigo, str(novo))
                replaced_inside_run = True
                changed = True

        if not replaced_inside_run:
            changed = True

    if not changed:
        return

    texto_final = paragraph.text
    for antigo, novo in substituicoes.items():
        texto_final = texto_final.replace(antigo, str(novo))

    if texto_final == paragraph.text:
        return

    if paragraph.runs:
        paragraph.runs[0].text = texto_final
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.add_run(texto_final)

