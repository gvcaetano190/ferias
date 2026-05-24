from __future__ import annotations

from pathlib import Path

import fitz

from .assets import formatar_bloco_ativos, normalizar_ativos


def validar_termo_comodato_pdf(
    caminho_pdf: str | Path,
    *,
    ativos: object | None = None,
) -> dict[str, object]:
    path = Path(caminho_pdf)
    doc = fitz.open(path)
    try:
        page_count = doc.page_count
        blank_pages = [index + 1 for index, page in enumerate(doc) if _is_blank_page(page)]
        text = "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()
    normalized_text = " ".join(text.split())

    checks: dict[str, bool] = {
        "pdf_tem_2_paginas": page_count == 2,
        "sem_paginas_em_branco": not blank_pages,
        "campos_colaborador_em_branco": _campos_colaborador_em_branco(normalized_text),
        "possui_bloco_ativo": "Ativo:" in normalized_text and "Service Tag:" in normalized_text,
    }

    bloco_esperado = None
    if ativos is not None:
        bloco_esperado = formatar_bloco_ativos(normalizar_ativos(ativos))
        checks["bloco_ativo_esperado"] = " ".join(bloco_esperado.split()) in normalized_text

    ok = all(checks.values())
    return {
        "status": "ok" if ok else "falha",
        "valido": ok,
        "arquivo": str(path),
        "paginas": page_count,
        "paginas_em_branco": blank_pages,
        "checks": checks,
        "bloco_esperado": bloco_esperado,
    }


def _campos_colaborador_em_branco(texto: str) -> bool:
    return (
        "COMODATÁRIO(A): _______________________________" in texto
        and "RG nº ______________" in texto
        and "CPF/MF sob o nº ________________" in texto
        and "domiciliado(a) na ________________________________________" in texto
    )


def _is_blank_page(page) -> bool:
    has_text = bool(page.get_text().strip())
    has_drawings = bool(page.get_drawings())
    has_images = bool(page.get_images())
    return not has_text and not has_drawings and not has_images
