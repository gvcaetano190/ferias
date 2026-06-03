from __future__ import annotations

from pathlib import Path
from typing import Any


def format_capabilities_answer(tool_result: dict[str, Any]) -> str:
    capabilities = tool_result.get("capabilities") or []
    tool_count = int(tool_result.get("tool_count") or 0)
    confirmation_tools = tool_result.get("confirmation_tools") or []
    lines = [f"Posso te ajudar com {tool_count} capacidades organizadas por frentes:"]
    for group in capabilities:
        group_name = group.get("name") or "Geral"
        tools = group.get("tools") or []
        confirmation_count = int(group.get("requires_confirmation_count") or 0)
        suffix = f" ({confirmation_count} acao(oes) com confirmacao)" if confirmation_count else ""
        lines.append(f"\n{group_name} [{len(tools)}]{suffix}:")
        for example in (group.get("examples") or [])[:3]:
            lines.append(f"- {example}")
    if confirmation_tools:
        lines.append("")
        lines.append("Acoes sensiveis pedem confirmacao antes de executar.")
    lines.append("\nPode escrever natural, sem comando fixo.")
    return "\n".join(lines)


def format_resumo_ferias_answer(tool_result: dict[str, Any]) -> str:
    summary = tool_result.get("summary") or {}
    department = tool_result.get("department_impact") or {}
    month = tool_result.get("month")
    year = tool_result.get("year")
    total_saiu = summary.get("total_saiu", 0)
    ja_sairam = summary.get("ja_sairam", 0)
    faltam_sair = summary.get("faltam_sair", 0)
    ja_voltou = summary.get("ja_voltou", 0)
    ainda_fora = summary.get("ainda_fora", 0)
    lines = [
        f"Resumo de ferias {month:02d}/{year}:",
        f"- Total previsto/iniciado no mes: {total_saiu}",
        f"- Ja sairam: {ja_sairam}",
        f"- Faltam sair: {faltam_sair}",
        f"- Ja voltou: {ja_voltou}",
        f"- Ainda fora: {ainda_fora}",
    ]
    if total_saiu > 0 and faltam_sair == 0:
        lines.append("- Status de saida: todas as pessoas desse mes ja sairam de ferias.")
    elif faltam_sair > 0:
        lines.append(f"- Status de saida: ainda faltam {faltam_sair} pessoa(s) sair de ferias neste mes.")

    if total_saiu > 0 and ainda_fora == 0:
        lines.append("- Status de retorno: todas as pessoas desse periodo ja voltaram de ferias.")
    elif ainda_fora > 0:
        lines.append(f"- Status de retorno: ainda tem {ainda_fora} pessoa(s) de ferias desse periodo.")
    labels = department.get("labels") or []
    values = department.get("values") or []
    if labels and values:
        lines.append("")
        lines.append("Impacto por departamento:")
        for label, value in list(zip(labels, values))[:5]:
            lines.append(f"- {label}: {value}")
    return "\n".join(lines)


def format_prever_acoes_block_answer(tool_result: dict[str, Any]) -> str:
    summary = tool_result.get("summary") or {}
    rows = tool_result.get("rows") or []
    if tool_result.get("period_type") == "month":
        title = f"Previsao do block para {tool_result.get('month'):02d}/{tool_result.get('year')}:"
    else:
        reference_date = tool_result.get("reference_date")
        label = reference_date.strftime("%d/%m/%Y") if hasattr(reference_date, "strftime") else "-"
        title = f"Previsao do block para {label}:"
    lines = [
        title,
        f"- Bloquear: {summary.get('bloquear', 0)}",
        f"- Desbloquear: {summary.get('desbloquear', 0)}",
        f"- Ignorar: {summary.get('ignorar', 0)}",
        f"- Total: {summary.get('total', 0)}",
    ]
    if rows:
        lines.append("")
        lines.append("Primeiros itens:")
        for item in rows[:15]:
            lines.append(f"- {item.get('acao_prevista')} | {item.get('colaborador')} | {item.get('motivo')}")
    return "\n".join(lines)


def format_ultima_sincronizacao_answer(tool_result: dict[str, Any]) -> str:
    sync = tool_result.get("sync")
    verification = tool_result.get("verification")
    bloqueados = tool_result.get("bloqueados") or []
    desbloqueados = tool_result.get("desbloqueados") or []
    erros = tool_result.get("erros") or []
    lines = ["Ultima sincronizacao:"]
    if sync:
        lines.append(f"- Planilha: {sync.created_at.strftime('%d/%m/%Y %H:%M')}")
        lines.append(f"- Status sync: {sync.status}")
        lines.append(f"- Resumo sync: {sync.mensagem or '-'}")
    else:
        lines.append("- Planilha: nenhuma sincronizacao encontrada")
    if verification:
        lines.append(f"- Verificacao operacional: {verification.started_at.strftime('%d/%m/%Y %H:%M')}")
        lines.append(f"- Status verificacao: {verification.status}")
        lines.append(f"- Resumo verificacao: {verification.summary_message or '-'}")
    else:
        lines.append("- Verificacao operacional: nenhuma encontrada")
    lines.append(f"- Bloqueados hoje: {len(bloqueados)}")
    lines.append(f"- Desbloqueados hoje: {len(desbloqueados)}")
    if erros:
        lines.append(f"- Erros: {len(erros)}")
        for detail in erros[:5]:
            lines.append(f"  {detail}")
    else:
        lines.append("- Erros: nenhum")
    return "\n".join(lines)


def format_fila_final_block_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("run"):
        return "Nenhuma verificacao operacional encontrada. Rode a verificacao primeiro."
    summary = tool_result.get("summary") or {}
    items = tool_result.get("lista_final") or []
    lines = [
        "Fila final do block:",
        f"- Total inicial: {summary.get('inicial_total', 0)}",
        f"- Total final: {summary.get('final_total', 0)}",
        f"- Bloquear: {summary.get('final_bloquear', 0)}",
        f"- Desbloquear: {summary.get('final_desbloquear', 0)}",
    ]
    if items:
        lines.append("")
        lines.append("Primeiros itens:")
        for item in items[:20]:
            lines.append(f"- {item.colaborador_nome} | {item.acao_final}")
    return "\n".join(lines)


def format_agenda_tasks_answer(tool_result: dict[str, Any]) -> str:
    items = tool_result.get("items") or []
    if not items:
        return "Nenhuma task agendada encontrada."
    lines = ["Agenda de tasks:"]
    for item in items[:15]:
        next_run = item.get("next_run")
        label = next_run.strftime("%d/%m/%Y %H:%M") if hasattr(next_run, "strftime") else "-"
        repeats = item.get("repeats")
        lines.append(f"- {item.get('name')} | proxima: {label} | tipo: {item.get('schedule_type')} | repeats: {repeats}")
    return "\n".join(lines)


def format_logs_block_answer(tool_result: dict[str, Any]) -> str:
    latest_run = tool_result.get("latest_run")
    items = tool_result.get("items") or []
    lines = ["Logs recentes do block:"]
    if latest_run:
        lines.append(f"- Ultima verificacao: {latest_run.started_at.strftime('%d/%m/%Y %H:%M')} | status: {latest_run.status}")
    for item in items[:10]:
        when = item.get("executado_em")
        label = when.strftime("%d/%m/%Y %H:%M") if hasattr(when, "strftime") else "-"
        lines.append(f"- {label} | {item.get('usuario_ad') or '-'} | {item.get('acao')} | {item.get('resultado')} | {item.get('mensagem') or '-'}")
    return "\n".join(lines)


def format_dashboard_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Nao consegui gerar o dashboard."
    
    mes = tool_result.get("month")
    ano = tool_result.get("year")
    if mes and ano:
        return f"✅ Dashboard estratégico de {mes:02d}/{ano} gerado com sucesso!"
    return "✅ Dashboard estratégico gerado com sucesso!"


def format_docusign_answer(tool_result: dict[str, Any]) -> str:
    if tool_result.get("needs_auth"):
        auth_url = tool_result.get("auth_url") or ""
        return "\n".join(
            [
                "⚠️ A sessao do DocuSign expirou.",
                f"Faca login neste link seguro para eu salvar a nova sessao: {auth_url}",
                "Quando terminar, responda Feito aqui no WhatsApp que eu tento de novo.",
            ]
        )
    status = tool_result.get("status") or "-"
    message = tool_result.get("message") or "-"
    downloaded_path = tool_result.get("downloaded_path") or ""
    lines = [f"DocuSign {tool_result.get('term')}: {status}", message]
    if downloaded_path:
        lines.append(f"Arquivo: {downloaded_path}")
    pending = tool_result.get("pending_signers") or []
    if pending:
        lines.append("Pendencias:")
        for item in pending:
            lines.append(f"- {item}")
    return "\n".join(lines)


def format_alertas_kanbanize_answer(tool_result: dict[str, Any]) -> str:
    items = tool_result.get("items") or []
    if not items:
        return "Nao encontrei alertas ativos no Kanbanize."
    lines = [f"Alertas ativos do Kanbanize: {len(items)}"]
    for item in items[:15]:
        lines.append(f"- Card {item.get('card_id')} | {item.get('card_title')} | {item.get('days_in_column')} dia(s)")
    return "\n".join(lines)


def format_aguardando_ativo_kanbanize_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Erro ao consultar o Kanbanize."
    items = tool_result.get("items") or []
    if not items:
        return "Nenhuma maquina aguardando ativo no desligamento no Kanbanize."
    lines = [f"Maquinas aguardando ativo no Kanbanize ({len(items)}):"]
    for item in items:
        lines.append("")
        lines.append(f"Card: {item.get('card_title')}")
        lines.append(f"De quem era: {item.get('nome_colaborador')}")
        lines.append(f"Equipamento: {item.get('modelo')} | Proc: {item.get('processador')} | Mem: {item.get('memoria')} | Tipo: {item.get('tipo')}")
        lines.append(f"Dias aguardando: {item.get('dias_aguardando')}")
    return "\n".join(lines)


def format_entrega_envio_kanbanize_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Erro ao consultar o Kanbanize."
    columns = tool_result.get("columns") or []
    if not columns:
        return "Nao encontrei cards nas colunas consultadas de Entrega / Envio."
    lines = [
        f"Entrega / Envio no Kanbanize ({tool_result.get('count', 0)} card(s)):"
    ]
    for column in columns:
        lines.append("")
        lines.append(f"{column.get('name')} [{column.get('count', 0)}]")
        items = column.get("items") or []
        if not items:
            lines.append("- sem cards")
            continue
        for item in items:
            lines.append(
                f"- {item.get('card_title')} | {item.get('nome_colaborador')} | {item.get('modelo')} | {item.get('dias_na_coluna')} dia(s)"
            )
    return "\n".join(lines)


def format_status_entrega_envio_docusign_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Erro ao consultar status no DocuSign."
    if tool_result.get("needs_auth"):
        auth_url = tool_result.get("auth_url") or "-"
        return (
            "A sessao do DocuSign expirou.\n"
            f"Faca login aqui para eu continuar a consulta em lote: {auth_url}\n"
            "Quando terminar, responda Feito."
        )
    summary = tool_result.get("summary") or {}
    columns = tool_result.get("columns") or []
    lines = [
        "Status de DocuSign para Entrega / Envio:",
        f"- Concluidos: {summary.get('completed', 0)}",
        f"- Pendentes: {summary.get('pending', 0)}",
        f"- Nao encontrados: {summary.get('not_found', 0)}",
        f"- Divergentes: {summary.get('mismatch', 0)}",
        f"- Desconhecidos: {summary.get('unknown', 0)}",
    ]
    for column in columns:
        lines.append("")
        lines.append(f"{column.get('name')} [{column.get('count', 0)}]")
        items = column.get("items") or []
        if not items:
            lines.append("- sem cards")
            continue
        for item in items:
            lines.append(
                f"- {item.get('card_title')} | {item.get('nome_colaborador')} | status: {item.get('status')} | busca: {item.get('searched_term') or '-'}"
            )
    return "\n".join(lines)


def format_action_result_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Acao nao executada."
    result = tool_result.get("result") or {}
    lines = ["Acao executada com sucesso."]
    for key, value in result.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def format_alterar_totvs_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Nao consegui alterar o TOTVS."
    colaborador = tool_result.get("colaborador") or {}
    totvs = tool_result.get("totvs") or {}
    return (
        f"Totvs - {colaborador.get('nome')}\n"
        f"STATUS: {totvs.get('status') or '-'}\n"
        f"USUARIO: {totvs.get('username') or '-'}"
    )


def format_message_only_answer(tool_result: dict[str, Any]) -> str:
    return tool_result.get("message") or ("Acao executada." if tool_result.get("success") else "Acao nao executada.")


def format_documento_answer(tool_result: dict[str, Any]) -> str:
    if not tool_result.get("success"):
        return tool_result.get("message") or "Nao consegui concluir a operacao de documento."

    tool_name = tool_result.get("tool") or ""
    if tool_name == "normalizar_ativo":
        ativo = tool_result.get("ativo") or {}
        faltando = tool_result.get("faltando") or []
        lines = ["Ativo normalizado:"]
        lines.append(f"- Modelo: {ativo.get('modelo') or '-'}")
        lines.append(f"- Hostname: {ativo.get('hostname') or '-'}")
        lines.append(f"- ST: {ativo.get('st') or '-'}")
        if ativo.get("acessorios"):
            lines.append(f"- Acessorios: {ativo.get('acessorios')}")
        if faltando:
            lines.append(f"- Faltando: {', '.join(faltando)}")
        return "\n".join(lines)

    if tool_name == "listar_templates_documento":
        lines = ["Templates de documento disponiveis:"]
        templates = tool_result.get("templates") or {}
        for item in templates.get("docx") or []:
            lines.append(f"- DOCX: {item.get('nome') or Path(item.get('caminho') or '').name}")
        for item in templates.get("pdf") or []:
            lines.append(f"- PDF: {item.get('nome') or Path(item.get('caminho') or '').name}")
        return "\n".join(lines)

    if tool_name == "validar_termo_comodato":
        if tool_result.get("valido"):
            return "Termo validado com sucesso."
        checks = tool_result.get("checks") or {}
        failed = [name for name, ok in checks.items() if not ok]
        if failed:
            return "Termo invalido. Falharam os checks: " + ", ".join(failed)
        return tool_result.get("message") or "Termo invalido."

    arquivo = tool_result.get("arquivo_saida") or ""
    if tool_name == "gerar_termo_comodato":
        nome = _extract_nome_do_comodato(arquivo)
        arquivo_nome = Path(arquivo).name if arquivo else "arquivo.pdf"
        return f"Termo {nome}\n\n{arquivo_nome}"

    if tool_name in {"criar_documento", "escrever_documento"}:
        arquivo_nome = Path(arquivo).name if arquivo else "arquivo"
        return f"Documento pronto\n\n{arquivo_nome}"

    if tool_name == "ler_documento":
        conteudo = str(tool_result.get("conteudo") or "").strip()
        return conteudo[:1500] if conteudo else "Documento lido sem conteudo retornado."

    return "Documento gerado com sucesso."


def _extract_nome_do_comodato(arquivo: str) -> str:
    nome_arquivo = Path(arquivo).stem if arquivo else ""
    prefixo = "Comodato de Equipamentos - "
    if nome_arquivo.startswith(prefixo):
        resto = nome_arquivo[len(prefixo):]
        if " - " in resto:
            return resto.rsplit(" - ", 1)[0]
        return resto
    return "gerado"
