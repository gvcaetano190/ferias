from __future__ import annotations

from pathlib import Path

import fitz


PAGE_MARGIN_X = 85
TEXT_RIGHT_X = 530
BLOCK_PADDING_TOP = 4
BLOCK_PADDING_BOTTOM = 8
BLOCK_EXTRA_HEIGHT = 22
MIN_FONT_SIZE = 8


class PdfTemplateError(ValueError):
    pass


def preencher_bloco_ativos_pdf(
    template_pdf_path: str | Path,
    output_pdf_path: str | Path,
    bloco_ativos: str,
) -> Path:
    template = Path(template_pdf_path)
    output = Path(output_pdf_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(template)
    try:
        page, block_rect = _find_equipment_block(doc)
        redact_rect = _expanded_rect(block_rect, page)
        text_rect = fitz.Rect(
            PAGE_MARGIN_X,
            block_rect.y0,
            TEXT_RIGHT_X,
            max(block_rect.y1 + BLOCK_EXTRA_HEIGHT, block_rect.y0 + 48),
        )

        page.add_redact_annot(redact_rect, fill=(1, 1, 1))
        page.apply_redactions()
        _insert_equipment_text(page, text_rect, bloco_ativos)

        _remove_blank_pages(doc)
        doc.save(output, garbage=4, deflate=True)
    finally:
        doc.close()
    return output


def _find_equipment_block(doc) -> tuple[fitz.Page, fitz.Rect]:
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            block_text = " ".join(span["text"] for line in block["lines"] for span in line["spans"])
            if "Ativo:" in block_text and ("Service Tag" in block_text or "Número" in block_text or "Numero" in block_text):
                return page, fitz.Rect(block["bbox"])
    raise PdfTemplateError("Bloco de ativo nao encontrado no PDF modelo.")


def _expanded_rect(rect: fitz.Rect, page) -> fitz.Rect:
    return fitz.Rect(
        PAGE_MARGIN_X - 5,
        max(0, rect.y0 - BLOCK_PADDING_TOP),
        min(page.rect.width, TEXT_RIGHT_X + 5),
        min(page.rect.height, rect.y1 + BLOCK_PADDING_BOTTOM + BLOCK_EXTRA_HEIGHT),
    )


def _insert_equipment_text(page, text_rect: fitz.Rect, bloco_ativos: str) -> None:
    fontsize = _best_font_size(page, text_rect, bloco_ativos)
    if fontsize is None:
        raise PdfTemplateError(
            "Bloco de ativos nao cabe na area do PDF modelo. "
            "Reduza a quantidade de ativos/acessorios ou ajuste o template."
        )

    page.insert_textbox(
        text_rect,
        bloco_ativos,
        fontname="Helvetica-Bold",
        fontsize=fontsize,
        color=(0, 0, 0),
        align=fitz.TEXT_ALIGN_LEFT,
    )


def _best_font_size(page, text_rect: fitz.Rect, bloco_ativos: str) -> float | None:
    for fontsize in range(17, MIN_FONT_SIZE - 1, -1):
        scratch = fitz.open()
        try:
            scratch_page = scratch.new_page(width=page.rect.width, height=page.rect.height)
            remaining = scratch_page.insert_textbox(
                text_rect,
                bloco_ativos,
                fontname="Helvetica-Bold",
                fontsize=fontsize,
            )
        finally:
            scratch.close()
        if remaining >= 0:
            return fontsize
    return None


def _remove_blank_pages(doc) -> None:
    for page_index in reversed(range(doc.page_count)):
        page = doc[page_index]
        if _is_blank_page(page):
            doc.delete_page(page_index)


def _is_blank_page(page) -> bool:
    has_text = bool(page.get_text().strip())
    has_drawings = bool(page.get_drawings())
    has_images = bool(page.get_images())
    return not has_text and not has_drawings and not has_images
