from __future__ import annotations

import json
from pathlib import Path

from document_word_tools import executar_tool_documento


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    payload = json.loads((ROOT / "examples" / "comodato_sidnaldo_args.json").read_text())
    generated = executar_tool_documento(
        "gerar_termo_comodato",
        {
            "nome_colaborador": payload["dados"]["nome_colaborador_arquivo"],
            "ativos": payload["ativos"],
        },
    )
    assert generated["valido"] is True
    print("gerar_termo_comodato:", generated["status"])

    validation = executar_tool_documento(
        "validar_termo_comodato",
        {
            "arquivo": generated["arquivo_saida"],
            "ativos": payload["ativos"],
        },
    )
    assert validation["valido"] is True
    print("validar_termo_comodato:", validation["status"])

    normalized = executar_tool_documento(
        "normalizar_ativo",
        {"texto": "Monitor Acer PRINTI999 ST: ABC12345 com Cabo HDMI"},
    )
    assert normalized["ativo"]["hostname"] == "PRINTI999"
    print("normalizar_ativo:", normalized["status"])

    templates = executar_tool_documento("listar_templates", {})
    assert templates["total"] >= 1
    print("listar_templates:", templates["status"])

    read_result = executar_tool_documento("ler_documento", {"caminho": generated["arquivo_saida"]})
    assert "MONITOR ACER V226HQL" in read_result["conteudo"]
    print("ler_documento:", read_result["status"])

    template_docx = "templates_docx/comodato_equipamentos_modelo.docx"
    edited_path = "saida/comodato_sidnaldo_editado.docx"
    edited = executar_tool_documento(
        "escrever_documento",
        {
            "arquivo_entrada": template_docx,
            "arquivo_saida": edited_path,
            "substituicoes": {"Notebook Vostro 14-3468": "Notebook Vostro 14-3468 - TESTE"},
        },
    )
    print("escrever_documento:", edited["status"])

    edited_text = executar_tool_documento("ler_documento", {"caminho": edited_path, "modo": "texto"})["conteudo"]
    assert "Notebook Vostro 14-3468 - TESTE" in edited_text
    print("smoke: ok")


if __name__ == "__main__":
    main()
