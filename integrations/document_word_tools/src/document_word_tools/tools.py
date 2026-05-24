from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from .asset_normalizer import normalizar_ativo_texto
from .assets import build_output_path, formatar_bloco_ativos, normalizar_ativos
from .audit import novo_request_id, registrar_auditoria, resumir_payload, resumir_resultado
from .comodato_validator import validar_termo_comodato_pdf
from .config import DEFAULT_SETTINGS, DocumentToolSettings
from .converter import documento_para_markdown
from .editor import substituir_texto_docx
from .pdf_template import preencher_bloco_ativos_pdf
from .reader import ler_docx_texto
from .schemas import ToolPayload, ToolResult, ToolSpec
from .templates import listar_templates
from .templating import gerar_docx_template
from .validators import ensure_different_paths, resolve_safe_path


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("ler_documento", "Le .docx ou .pdf e retorna texto/Markdown para analise.", ("caminho",)),
    ToolSpec(
        "escrever_documento",
        "Edita um documento existente e salva um novo arquivo.",
        ("arquivo_entrada", "arquivo_saida", "substituicoes"),
    ),
    ToolSpec(
        "criar_documento",
        "Cria documentos em Word ou PDF. Para comodato, gera PDF alterando somente o bloco de ativos.",
        ("tipo",),
    ),
    ToolSpec(
        "criar_termo_comodato",
        "Tool de negocio para criar termo de comodato de equipamentos em PDF.",
        ("nome_colaborador", "ativos"),
    ),
    ToolSpec(
        "gerar_termo_comodato",
        "Cria e valida termo de comodato de equipamentos em PDF em uma unica chamada.",
        ("nome_colaborador", "ativos"),
    ),
    ToolSpec(
        "validar_termo_comodato",
        "Valida se um termo de comodato PDF foi gerado corretamente.",
        ("arquivo",),
    ),
    ToolSpec(
        "normalizar_ativo",
        "Transforma texto livre de ativo em modelo, hostname, ST e acessorios.",
        ("texto",),
    ),
    ToolSpec(
        "listar_templates",
        "Lista templates DOCX/PDF disponiveis para criacao de documentos.",
        tuple(),
    ),
)


def listar_tools_documento() -> list[dict[str, object]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "required_args": list(spec.required_args),
        }
        for spec in TOOL_SPECS
    ]


def listar_tools_word() -> list[dict[str, object]]:
    return listar_tools_documento()


def executar_tool_documento(
    nome_tool: str,
    args: ToolPayload,
    *,
    settings: DocumentToolSettings = DEFAULT_SETTINGS,
) -> ToolResult:
    registry: dict[str, Callable[[ToolPayload, DocumentToolSettings], ToolResult]] = {
        "ler_documento": _tool_ler_documento,
        "escrever_documento": _tool_escrever_documento,
        "criar_documento": _tool_criar_documento,
        "criar_termo_comodato": _tool_criar_termo_comodato,
        "gerar_termo_comodato": _tool_gerar_termo_comodato,
        "validar_termo_comodato": _tool_validar_termo_comodato,
        "normalizar_ativo": _tool_normalizar_ativo,
        "listar_templates": _tool_listar_templates,
    }

    request_id = str(args.get("request_id") or novo_request_id())
    started_at = time.perf_counter()
    try:
        try:
            handler = registry[nome_tool]
        except KeyError as exc:
            raise ValueError(f"Tool de documento desconhecida: {nome_tool}") from exc

        _validar_args(nome_tool, args)
        result = handler(args, settings)
    except Exception as exc:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        registrar_auditoria(
            settings,
            {
                "request_id": request_id,
                "tool": nome_tool,
                "status": "erro",
                "duration_ms": duration_ms,
                "args": resumir_payload(args),
                "error": {"type": exc.__class__.__name__, "message": str(exc)},
            },
        )
        raise

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    log_path = registrar_auditoria(
        settings,
        {
            "request_id": request_id,
            "tool": nome_tool,
            "status": result.get("status", "ok"),
            "duration_ms": duration_ms,
            "args": resumir_payload(args),
            "result": resumir_resultado(result),
        },
    )
    result.setdefault("request_id", request_id)
    result.setdefault("tool", nome_tool)
    result.setdefault("duration_ms", duration_ms)
    result.setdefault("audit_log", str(log_path))
    return result


def executar_tool_word(
    nome_tool: str,
    args: ToolPayload,
    *,
    settings: DocumentToolSettings = DEFAULT_SETTINGS,
) -> ToolResult:
    return executar_tool_documento(nome_tool, args, settings=settings)


def _tool_ler_documento(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    caminho = resolve_safe_path(
        args["caminho"],
        allowed_suffixes={".docx", ".pdf"},
        settings=settings,
    )
    modo = str(args.get("modo", "markdown")).lower().strip()
    if caminho.suffix.lower() == ".docx" and modo == "texto":
        conteudo = ler_docx_texto(caminho)
        tipo = "texto"
    else:
        conteudo = documento_para_markdown(caminho)
        tipo = "markdown"
    return {"status": "ok", "tipo": tipo, "conteudo": conteudo[: settings.max_text_chars]}


def _tool_escrever_documento(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    entrada = resolve_safe_path(
        args["arquivo_entrada"],
        allowed_suffixes={".docx"},
        settings=settings,
    )
    saida = resolve_safe_path(
        args["arquivo_saida"],
        allowed_suffixes={".docx"},
        must_exist=False,
        settings=settings,
    )
    ensure_different_paths(entrada, saida)
    substituir_texto_docx(entrada, saida, _normalizar_substituicoes(args["substituicoes"]))
    return {"status": "ok", "arquivo_saida": str(saida)}


def _tool_criar_documento(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    tipo = str(args["tipo"]).lower().strip()
    if tipo == "comodato_equipamentos":
        return _criar_comodato_equipamentos(args, settings)
    if tipo == "word_template":
        return _criar_word_template(args, settings)
    raise ValueError("tipo deve ser comodato_equipamentos ou word_template.")


def _tool_criar_termo_comodato(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    nome_colaborador = str(args["nome_colaborador"]).strip()
    if not nome_colaborador:
        raise ValueError("nome_colaborador e obrigatorio.")

    return _criar_comodato_equipamentos(
        {
            "tipo": "comodato_equipamentos",
            "dados": {"nome_colaborador_arquivo": nome_colaborador},
            "ativos": args["ativos"],
            **({"template_pdf_path": args["template_pdf_path"]} if "template_pdf_path" in args else {}),
        },
        settings,
    )


def _tool_gerar_termo_comodato(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    created = _tool_criar_termo_comodato(args, settings)
    validation = validar_termo_comodato_pdf(Path(created["arquivo_saida"]), ativos=args["ativos"])
    return {
        "status": "ok" if validation.get("valido") is True else "erro",
        "arquivo_saida": created["arquivo_saida"],
        "formato": created["formato"],
        "bloco_ativos": created["bloco_ativos"],
        "validacao": validation,
        "valido": validation.get("valido") is True,
        "tools_executadas": ["criar_termo_comodato", "validar_termo_comodato"],
    }


def _tool_validar_termo_comodato(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    arquivo = resolve_safe_path(
        args["arquivo"],
        allowed_suffixes={".pdf"},
        settings=settings,
    )
    return validar_termo_comodato_pdf(arquivo, ativos=args.get("ativos"))


def _tool_normalizar_ativo(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    return normalizar_ativo_texto(str(args["texto"]))


def _tool_listar_templates(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    return listar_templates(settings)


def _criar_word_template(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    template_path = resolve_safe_path(
        args["template_path"],
        allowed_suffixes={".docx"},
        settings=settings,
    )
    output_path = resolve_safe_path(
        args["output_path"],
        allowed_suffixes={".docx"},
        must_exist=False,
        settings=settings,
    )
    gerar_docx_template(template_path, output_path, dict(args["dados"]))
    return {"status": "ok", "arquivo_saida": str(output_path)}


def _criar_comodato_equipamentos(args: ToolPayload, settings: DocumentToolSettings) -> ToolResult:
    dados = dict(args["dados"])
    ativos = normalizar_ativos(args["ativos"])
    nome_colaborador_arquivo = str(
        dados.get("nome_colaborador_arquivo")
        or dados.get("comodatario_nome")
        or dados.get("nome_colaborador")
        or dados.get("colaborador")
        or ""
    ).strip()
    if not nome_colaborador_arquivo:
        raise ValueError(
            "dados precisa conter nome_colaborador_arquivo, comodatario_nome, nome_colaborador ou colaborador."
        )

    dados.setdefault("comodatario_nome", "")
    dados.setdefault("comodante_nome", "")
    dados.setdefault("comodante_endereco", "")
    dados.setdefault("comodante_cnpj", "")
    dados.setdefault("comodatario_rg", "")
    dados.setdefault("comodatario_cpf", "")
    dados.setdefault("comodatario_endereco", "")
    dados.setdefault("cidade", "")
    dados.setdefault("dia", "")
    dados.setdefault("mes", "")
    dados.setdefault("ano", "")
    dados["bloco_ativos"] = formatar_bloco_ativos(ativos)

    template_pdf_path = resolve_safe_path(
        args.get("template_pdf_path", "templates_pdf/comodato_equipamentos_modelo.pdf"),
        allowed_suffixes={".pdf"},
        settings=settings,
    )
    pdf_output = build_output_path(settings.output_root, nome_colaborador_arquivo, ativos, "pdf")
    pdf_output = resolve_safe_path(
        str(pdf_output),
        allowed_suffixes={".pdf"},
        must_exist=False,
        settings=settings,
    )
    preencher_bloco_ativos_pdf(template_pdf_path, pdf_output, dados["bloco_ativos"])
    return {
        "status": "ok",
        "arquivo_saida": str(pdf_output),
        "formato": "pdf",
        "bloco_ativos": dados["bloco_ativos"],
    }


def _validar_args(nome_tool: str, args: ToolPayload) -> None:
    spec_by_name = {spec.name: spec for spec in TOOL_SPECS}
    missing = [key for key in spec_by_name[nome_tool].required_args if key not in args]
    if missing:
        raise ValueError(f"Argumentos obrigatorios ausentes para {nome_tool}: {', '.join(missing)}")


def _normalizar_substituicoes(substituicoes: object) -> dict[str, str]:
    if not isinstance(substituicoes, dict):
        raise ValueError("substituicoes deve ser um objeto/dict.")
    return {str(chave): str(valor) for chave, valor in substituicoes.items()}
