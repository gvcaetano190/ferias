from __future__ import annotations

from pathlib import Path

import fitz
import pytest
from docx import Document

from document_word_tools.assets import sanitize_filename
from document_word_tools.config import DocumentToolSettings
from document_word_tools.pdf_template import PdfTemplateError, preencher_bloco_ativos_pdf
from document_word_tools.templating import extrair_placeholders_docx_texto
from document_word_tools.tools import executar_tool_documento


def test_escrever_documento_substitui_docx(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    entrada = tmp_path / "uploads" / "modelo.docx"
    saida = tmp_path / "saida" / "editado.docx"

    doc = Document()
    doc.add_paragraph("Colaborador: {{ nome }}")
    doc.save(entrada)

    result = executar_tool_documento(
        "escrever_documento",
        {
            "arquivo_entrada": str(entrada),
            "arquivo_saida": str(saida),
            "substituicoes": {"{{ nome }}": "Gabriel"},
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert result["status"] == "ok"
    assert "Gabriel" in "\n".join(p.text for p in Document(saida).paragraphs)


def test_criar_documento_word_template(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template = tmp_path / "templates_docx" / "comodato.docx"
    output = tmp_path / "saida" / "comodato_final.docx"

    doc = Document()
    doc.add_paragraph("Ativo: {{ ativo }}")
    doc.save(template)

    result = executar_tool_documento(
        "criar_documento",
        {
            "tipo": "word_template",
            "template_path": str(template),
            "output_path": str(output),
            "dados": {"ativo": "MONITOR ACER V226HQL"},
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert result["status"] == "ok"
    assert "MONITOR ACER V226HQL" in "\n".join(p.text for p in Document(output).paragraphs)


def test_criar_documento_word_template_com_bloco_ativos(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template = tmp_path / "templates_docx" / "comodato_equipamentos.docx"

    doc = Document()
    doc.add_paragraph("Colaborador: {{ comodatario_nome }}")
    doc.add_paragraph("{{ bloco_ativos }}")
    doc.save(template)

    result = executar_tool_documento(
        "criar_documento",
        {
            "tipo": "word_template",
            "template_path": str(template),
            "output_path": str(tmp_path / "saida" / "Comodato de Equipamentos - Joao Victor Fonseca Rocha Santos - PRINTI758.docx"),
            "dados": {
                "comodatario_nome": "",
                "bloco_ativos": "Ativo: Notebook Vostro 14-3468 - PRINTI758 - Service Tag: ST123456",
            },
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    output = Path(result["arquivo_saida"])
    assert output.name == "Comodato de Equipamentos - Joao Victor Fonseca Rocha Santos - PRINTI758.docx"
    text = "\n".join(p.text for p in Document(output).paragraphs)
    assert "Ativo: Notebook Vostro 14-3468 - PRINTI758" in text
    assert "Service Tag: ST123456" in text


def test_criar_comodato_pdf_preserva_campos_e_remove_pagina_branca(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    _create_pdf_template(template_pdf)

    result = executar_tool_documento(
        "criar_documento",
        {
            "tipo": "comodato_equipamentos",
            "template_pdf_path": str(template_pdf),
            "dados": {"nome_colaborador_arquivo": "Joao Victor Fonseca Rocha Santos"},
            "ativos": [
                {
                    "modelo": "Notebook Vostro 14-3468",
                    "hostname": "PRINTI500",
                    "st": "JKN39T2",
                    "acessorios": "Carregador",
                }
            ],
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    output = Path(result["arquivo_saida"])
    doc = fitz.open(output)
    assert doc.page_count == 2
    text = "\n".join(page.get_text() for page in doc)
    normalized_text = " ".join(text.split())
    assert "COMODATÁRIO(A): _______________________________" in text
    assert "Ativo: Notebook Vostro 14-3468 - PRINTI500 - Service Tag: JKN39T2 + Carregador" in normalized_text
    assert "Ativo: Notebook Antigo - Service Tag: OLD" not in text


def test_preencher_bloco_ativos_pdf_falha_quando_texto_nao_cabe(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    output_pdf = tmp_path / "saida" / "comodato_grande.pdf"
    _create_pdf_template(template_pdf)
    bloco_ativos = "\n".join(
        f"Ativo: Notebook Dell G15 muito extenso {index} - PRINTI{index:03d} - Service Tag: ST{index:06d} + "
        "Carregador + Dock Station + Kit Mouse e Teclado + Cabo HDMI"
        for index in range(1, 25)
    )

    with pytest.raises(PdfTemplateError, match="nao cabe"):
        preencher_bloco_ativos_pdf(template_pdf, output_pdf, bloco_ativos)


def test_criar_termo_comodato_reutiliza_fluxo_pdf(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    _create_pdf_template(template_pdf)

    result = executar_tool_documento(
        "criar_termo_comodato",
        {
            "template_pdf_path": str(template_pdf),
            "nome_colaborador": "Gabriel Vinicius Caetano",
            "ativos": [
                {
                    "modelo": "Notebook Dell G15",
                    "hostname": "PRINTI123",
                    "st": "ST1213GG",
                    "acessorios": "Kit Mouse e Teclado",
                }
            ],
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    output = Path(result["arquivo_saida"])
    assert output.name == "Comodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf"
    assert result["bloco_ativos"] == "Ativo: Notebook Dell G15 - PRINTI123 - Service Tag: ST1213GG + Kit Mouse e Teclado"


def test_criar_termo_comodato_normaliza_acessorios_com_mais(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    _create_pdf_template(template_pdf)

    result = executar_tool_documento(
        "criar_termo_comodato",
        {
            "template_pdf_path": str(template_pdf),
            "nome_colaborador": "Gabriel",
            "ativos": [
                {
                    "modelo": "Notebook Dell G15",
                    "hostname": "PRINTI123",
                    "st": "ST1213GG",
                    "acessorios": "Carregador mais kit mouse e teclado",
                }
            ],
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert result["bloco_ativos"] == (
        "Ativo: Notebook Dell G15 - PRINTI123 - Service Tag: ST1213GG + "
        "Carregador + Kit Mouse e Teclado"
    )


def test_gerar_termo_comodato_cria_valida_e_audita(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    _create_pdf_template(template_pdf)

    result = executar_tool_documento(
        "gerar_termo_comodato",
        {
            "request_id": "teste-request-id",
            "template_pdf_path": str(template_pdf),
            "nome_colaborador": "Gabriel",
            "ativos": [
                {
                    "modelo": "Notebook Dell G15",
                    "hostname": "PRINTI123",
                    "st": "ST1213GG",
                    "acessorios": "Carregador",
                }
            ],
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert result["status"] == "ok"
    assert result["valido"] is True
    assert result["request_id"] == "teste-request-id"
    assert result["tool"] == "gerar_termo_comodato"
    assert result["tools_executadas"] == ["criar_termo_comodato", "validar_termo_comodato"]
    assert Path(result["arquivo_saida"]).exists()
    audit_log = Path(result["audit_log"])
    assert audit_log.exists()
    audit_text = audit_log.read_text(encoding="utf-8")
    assert '"tool": "gerar_termo_comodato"' in audit_text
    assert '"request_id": "teste-request-id"' in audit_text


def test_executar_tool_documento_audita_erro_de_argumento(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)

    with pytest.raises(ValueError, match="Argumentos obrigatorios"):
        executar_tool_documento(
            "normalizar_ativo",
            {"request_id": "erro-validacao"},
            settings=DocumentToolSettings(base_dir=tmp_path),
        )

    audit_logs = sorted((tmp_path / "logs").glob("document_tools-*.jsonl"))
    assert audit_logs
    audit_text = audit_logs[-1].read_text(encoding="utf-8")
    assert '"request_id": "erro-validacao"' in audit_text
    assert '"status": "erro"' in audit_text
    assert '"tool": "normalizar_ativo"' in audit_text


def test_validar_termo_comodato_aprova_pdf_gerado(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    template_pdf = tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf"
    _create_pdf_template(template_pdf)
    ativos = [
        {
            "modelo": "Notebook Dell G15",
            "hostname": "PRINTI123",
            "st": "ST1213GG",
            "acessorios": "Kit Mouse e Teclado",
        }
    ]

    created = executar_tool_documento(
        "criar_termo_comodato",
        {
            "template_pdf_path": str(template_pdf),
            "nome_colaborador": "Gabriel Vinicius Caetano",
            "ativos": ativos,
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    validation = executar_tool_documento(
        "validar_termo_comodato",
        {
            "arquivo": created["arquivo_saida"],
            "ativos": ativos,
        },
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert validation["valido"] is True
    assert validation["paginas"] == 2
    assert validation["paginas_em_branco"] == []
    assert all(validation["checks"].values())


def test_validar_termo_comodato_reprova_pdf_sem_bloco(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    pdf = tmp_path / "saida" / "sem_bloco.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((85, 120), "COMODATÁRIO(A): _______________________________", fontsize=11)
    doc.save(pdf)
    doc.close()

    validation = executar_tool_documento(
        "validar_termo_comodato",
        {"arquivo": str(pdf)},
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert validation["valido"] is False
    assert validation["checks"]["possui_bloco_ativo"] is False


def test_normalizar_ativo_texto_livre() -> None:
    result = executar_tool_documento(
        "normalizar_ativo",
        {"texto": "Notebook Dell G15 PRINTI123 ST: ST1213GG com Kit Mouse e Teclado"},
    )

    assert result["status"] == "ok"
    assert result["ativo"] == {
        "modelo": "Notebook Dell G15",
        "hostname": "PRINTI123",
        "st": "ST1213GG",
        "acessorios": "Kit Mouse e Teclado",
    }
    assert result["faltando"] == []


def test_normalizar_ativo_acessorios_com_mais() -> None:
    result = executar_tool_documento(
        "normalizar_ativo",
        {"texto": "Notebook Dell G15 PRINTI123 ST1213GG com Carregador mais kit mouse e teclado"},
    )

    assert result["status"] == "ok"
    assert result["ativo"]["acessorios"] == "Carregador + Kit Mouse e Teclado"


def test_listar_templates(tmp_path: Path) -> None:
    _setup_dirs(tmp_path)
    (tmp_path / "templates_pdf" / "comodato_equipamentos_modelo.pdf").write_bytes(b"%PDF-1.4\n")
    Document().save(tmp_path / "templates_docx" / "modelo.docx")

    result = executar_tool_documento(
        "listar_templates",
        {},
        settings=DocumentToolSettings(base_dir=tmp_path),
    )

    assert result["status"] == "ok"
    assert result["total"] == 2
    assert result["templates"]["pdf"][0]["nome"] == "comodato_equipamentos_modelo.pdf"
    assert result["templates"]["docx"][0]["nome"] == "modelo.docx"


def test_sanitize_filename_remove_invalidos_e_normaliza_espacos() -> None:
    assert sanitize_filename('  Contrato:  Gabriel   / PRINTI123  . ') == "Contrato Gabriel PRINTI123"


def test_extrair_placeholders_docx_texto_detecta_espacos_e_deduplica() -> None:
    texto = "Colaborador: {{ nome }}\nAtivo: {{ativo_1}}\nRepetido: {{ nome }}"
    assert extrair_placeholders_docx_texto(texto) == ["ativo_1", "nome"]


def _setup_dirs(base: Path) -> None:
    for dirname in ("uploads", "saida", "templates_docx", "templates_pdf"):
        (base / dirname).mkdir(parents=True, exist_ok=True)


def _create_pdf_template(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((85, 120), "COMODATÁRIO(A): _______________________________", fontsize=11)
    page.insert_text((85, 140), "portador(a) do RG nº ______________", fontsize=11)
    page.insert_text((85, 160), "e inscrito(a) no CPF/MF sob o nº ________________", fontsize=11)
    page.insert_text((85, 180), "residente e domiciliado(a) na ________________________________________", fontsize=11)
    page.insert_text((85, 220), "1 - DO OBJETO", fontsize=11)
    page.insert_text((85, 270), "Ativo: Notebook Antigo - Service Tag: OLD", fontsize=16, fontname="Helvetica-Bold")
    doc.new_page().insert_text((85, 120), "4 - DA DEVOLUÇÃO", fontsize=11)
    doc.new_page()
    doc.save(path)
    doc.close()
