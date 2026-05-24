from __future__ import annotations

import re
from pathlib import Path

from .editor import substituir_texto_docx


def gerar_docx_template(
    template_path: str | Path,
    output_path: str | Path,
    dados: dict[str, object],
) -> None:
    try:
        from docxtpl import DocxTemplate
    except ImportError:
        substituicoes = _dados_para_substituicoes(dados)
        substituir_texto_docx(template_path, output_path, substituicoes)
        return

    doc = DocxTemplate(str(template_path))
    doc.render(dados)
    doc.save(str(output_path))


def _dados_para_substituicoes(dados: dict[str, object]) -> dict[str, str]:
    substituicoes: dict[str, str] = {}
    for chave, valor in dados.items():
        texto = "" if valor is None else str(valor)
        substituicoes[f"{{{{ {chave} }}}}"] = texto
        substituicoes[f"{{{{{chave}}}}}"] = texto
    return substituicoes


def extrair_placeholders_docx_texto(texto: str) -> list[str]:
    return sorted(set(re.findall(r"{{\s*([a-zA-Z0-9_]+)\s*}}", texto)))
