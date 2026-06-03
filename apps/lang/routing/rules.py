from __future__ import annotations

from typing import Callable
from apps.lang.routing.intent import RouteDecision
from apps.docusign.services import DocuSignTermRouter

def check_docs(normalized: str, alnum_terms: list[str], knowledge_base_checker: Callable[[str], bool]) -> RouteDecision | None:
    operational_verbs = ("bloquear", "desbloquear", "desbloquar", "sincronizar", "executar", "rodar", "aplicar")
    if knowledge_base_checker(normalized) and not any(verb in normalized for verb in operational_verbs):
        return RouteDecision(
            route="docs",
            should_use_tool=True,
            tool_name="search_docs",
            tool_arguments={"query": normalized, "top_k": 3},
            reason="Pergunta parece relacionada a documentacao, API ou integracao.",
            confidence=0.92,
        )
    return None

def check_capabilities(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    capabilities_terms = {"ajuda", "help", "menu", "comandos", "opcoes", "opções"}
    capability_phrases = (
        "o que voce faz",
        "o que você faz",
        "o que posso fazer",
        "quais sao minhas opcoes",
        "quais são minhas opções",
        "quais sao suas opcoes",
        "quais são suas opções",
        "quais as capacidades",
        "quais suas capacidades",
    )
    if (
        any(term in alnum_terms for term in capabilities_terms)
        or any(phrase in normalized for phrase in capability_phrases)
    ):
        return RouteDecision(
            route="capabilities",
            should_use_tool=True,
            tool_name="listar_capacidades",
            reason="Usuario quer saber as capacidades do agente.",
            confidence=0.97,
        )
    return None

def check_ferias(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    month_terms = ("janeiro", "jan", "fevereiro", "fev", "marco", "mar", "abril", "abr", "maio", "mai", "junho", "jun", "julho", "jul", "agosto", "ago", "setembro", "set", "outubro", "out", "novembro", "nov", "dezembro", "dez")
    has_ferias_context = any(term in alnum_terms for term in ("ferias", "férias", "hoje", "amanha", "amanhã", "semana", "mes", "mês")) or any(term in alnum_terms for term in month_terms)
    has_saida_terms = any(term in alnum_terms for term in ("sai", "saiu", "saida", "saidas", "saindo"))
    has_retorno_terms = any(term in alnum_terms for term in ("volta", "retorno", "retornos", "voltando", "retorna"))
    list_saida_phrases = (
        "quem sai",
        "quem vai sair",
        "vai sair de",
        "vai tirar ferias",
        "vai tirar férias",
        "saindo de ferias",
        "saindo de férias",
        "quem ainda vai sair",
        "quem vai sair esse mes",
        "quem vai sair esse mês",
        "quem sai essa semana",
        "quem sai mes que vem",
        "quem sai mês que vem",
    )
    list_retorno_phrases = (
        "quem volta",
        "quem retorna",
        "quem vai voltar",
        "voltando de ferias",
        "voltando de férias",
        "retornando de ferias",
        "quem falta voltar",
        "quem ainda volta",
        "quem volta essa semana",
        "quem volta mes que vem",
        "quem volta mês que vem",
        "quem so volta",
        "quem só volta",
    )
    if "quando" in alnum_terms and any(term in alnum_terms for term in ("ferias", "férias")) and any(
        term in alnum_terms for term in ("sai", "saiu", "saida", "volta", "retorna", "retorno")
    ):
        direction = "retorno" if any(term in alnum_terms for term in ("volta", "retorna", "retorno")) else "saida"
        return RouteDecision(
            route="ferias",
            should_use_tool=True,
            tool_name="consultar_ferias_colaborador",
            tool_arguments={"query": normalized, "direction": direction},
            reason="Pergunta sobre data de saida/retorno de ferias de um colaborador.",
            confidence=0.94,
        )

    if has_retorno_terms and has_ferias_context:
        return RouteDecision(route="ferias", should_use_tool=True, tool_name="listar_retornos_ferias", reason="Pergunta sobre retornos de ferias.", confidence=0.95)

    if any(p in normalized for p in list_retorno_phrases):
        return RouteDecision(route="ferias", should_use_tool=True, tool_name="listar_retornos_ferias", reason="Variacao semantica de retorno de ferias.", confidence=0.85)

    if has_saida_terms and has_ferias_context:
        return RouteDecision(route="ferias", should_use_tool=True, tool_name="listar_saidas_ferias", reason="Pergunta sobre saidas de ferias.", confidence=0.95)

    if any(p in normalized for p in list_saida_phrases):
        return RouteDecision(route="ferias", should_use_tool=True, tool_name="listar_saidas_ferias", reason="Variacao semantica de saida de ferias.", confidence=0.85)

    if "ausente" in alnum_terms or "ausentes" in alnum_terms or "licenca" in alnum_terms or "licença" in alnum_terms or "ferias agora" in normalized or "férias agora" in normalized or "esta de ferias" in normalized or "está de férias" in normalized or any(p in normalized for p in ("quem esta", "quem está", "quem tá")) and any(t in normalized for t in ("ferias", "férias", "ausente", "licenca", "licença")):
        return RouteDecision(route="ferias", should_use_tool=True, tool_name="listar_ausentes_ferias", reason="Pergunta sobre colaboradores ausentes em ferias.", confidence=0.90)

    if any(term in normalized for term in ("ja voltaram", "já voltaram", "ainda de ferias", "ainda de férias", "ja sairam", "já saíram", "faltam sair", "todas as pessoas")) and any(
        term in normalized for term in ("mes", "mês", "ferias", "férias")
    ):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="resumir_ferias_periodo", reason="Pergunta pede status consolidado das ferias no periodo.", confidence=0.91)

    if "resumo" in alnum_terms and any(term in normalized for term in ("ferias", "férias", "mes", "mês")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="resumir_ferias_periodo", reason="Pergunta pede resumo de ferias por periodo.", confidence=0.88)
        
    return None

def check_operacao(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    if any(term in normalized for term in ("previsao", "previsão")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="prever_acoes_block", reason="Pergunta pede previsao de acoes do block.", confidence=0.90)

    if any(term in normalized for term in ("ultima sincronizacao", "última sincronização", "ultimo sync", "último sync", "ultima sync")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="consultar_ultima_sincronizacao", reason="Pergunta pede status do ultimo sync e do block.", confidence=0.94)

    if any(term in normalized for term in ("lista final", "fila final")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="listar_fila_final_block", reason="Pergunta pede a fila final do block.", confidence=0.92)

    if any(term in alnum_terms for term in ("agenda", "tasks", "agendamento")) or "proxima execucao" in normalized or "proximas execucoes" in normalized:
        return RouteDecision(route="tool", should_use_tool=True, tool_name="listar_agenda_tasks", reason="Pergunta pede a agenda de tasks.", confidence=0.90)

    if any(term in normalized for term in ("erro do block", "erros do block", "log do block", "logs do block", "falhou hoje")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="consultar_logs_block", reason="Pergunta pede logs recentes do block.", confidence=0.90)

    if any(term in normalized for term in ("sincronizar", "sincroniza", "atualiza a planilha", "roda sync")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="sincronizar_planilha", reason="Pedido para executar sincronizacao da planilha.", confidence=0.95)

    if any(term in normalized for term in ("verificacao operacional", "verificacao", "preflight")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="executar_verificacao_operacional", reason="Pedido para executar verificacao operacional.", confidence=0.94)

    if any(term in normalized for term in ("executar block", "aplicar fila final", "rodar bloqueios", "rodar desbloqueios", "executar fila final")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="executar_fila_final_block", reason="Pedido para executar a fila final do block.", confidence=0.95)

    return None

def check_relatorios(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    if "dashboard" in alnum_terms or "relatorio" in normalized or "relatório" in normalized or "print do relatorio" in normalized:
        return RouteDecision(route="tool", should_use_tool=True, tool_name="gerar_dashboard_ferias", reason="Pedido de dashboard ou print do relatorio.", confidence=0.88)
    return None

def check_integracoes(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    if (
        "termo" in alnum_terms
        and any(term in alnum_terms for term in ("crie", "criar", "gere", "gerar", "faca", "faça", "emitir", "emita"))
        and (
            "printi" in normalized
            or "st" in alnum_terms
            or "service tag" in normalized
            or any(term in alnum_terms for term in ("maquina", "máquina", "notebook", "monitor", "equipamento"))
        )
    ):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="gerar_termo_comodato",
            tool_arguments={"query": normalized},
            reason="Pedido para gerar termo com dados de ativo.",
            confidence=0.94,
        )

    if any(term in normalized for term in ("comodato", "termo de comodato")):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="gerar_termo_comodato",
            tool_arguments={"query": normalized},
            reason="Pedido para gerar termo de comodato.",
            confidence=0.93,
        )

    if "normalizar ativo" in normalized:
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="normalizar_ativo",
            tool_arguments={"query": normalized.replace("normalizar ativo", "").strip()},
            reason="Pedido para estruturar descricao de ativo.",
            confidence=0.92,
        )

    if "template" in normalized and any(term in normalized for term in ("documento", "comodato", "docx", "pdf")):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="listar_templates_documento",
            tool_arguments={},
            reason="Pedido para listar templates de documento.",
            confidence=0.90,
        )

    docusign_name_phrases = (
        " tem termo",
        " possui termo",
        " tem docusign",
        " possui docusign",
        " assinou termo",
        " termo assinado",
    )
    if DocuSignTermRouter.extract_term(normalized) or any(phrase in normalized for phrase in docusign_name_phrases):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="consultar_docusign_termo",
            tool_arguments={"query": normalized},
            reason="Consulta de termo do DocuSign.",
            confidence=0.96,
        )

    bulk_docusign_terms = (
        "status dos cards",
        "status desses cards",
        "todos os status",
        "status dos termos",
        "consultar todos os status",
        "verificar todos os termos",
    )
    entrega_context_terms = (
        "entrega / envio",
        "entrega envio",
        "na logistica",
        "na logística",
        "aguardando retirar",
        "aguardando presencial",
        "recebido pelo colaborador",
        "3 colunas",
    )
    if any(term in normalized for term in bulk_docusign_terms) and any(term in normalized for term in entrega_context_terms):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="consultar_status_entrega_envio_docusign",
            tool_arguments={"query": normalized},
            reason="Consulta em lote do status de DocuSign para cards de Entrega / Envio.",
            confidence=0.95,
        )

    if normalized.startswith("chegou "):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="registrar_chegada_kanbanize", reason="Comando operacional do Kanbanize para chegada de ativo.", confidence=0.94)

    if normalized.startswith("prazo "):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="adiar_alerta_kanbanize", reason="Comando operacional do Kanbanize para adiar alerta.", confidence=0.94)

    if any(term in normalized for term in ("devolucao atrasada", "devolução atrasada", "alertas de retorno", "pendencias kanbanize", "pendências kanbanize")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="consultar_alertas_kanbanize", reason="Pergunta pede alertas ativos do Kanbanize.", confidence=0.90)

    if any(term in normalized for term in ("aguardando ativo", "estao voltando", "estão voltando", "desligamento")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="consultar_aguardando_ativo_kanbanize", reason="Consulta de maquinas voltando de desligamento.", confidence=0.92)

    entrega_envio_terms = (
        "entrega / envio",
        "entrega envio",
        "na logistica",
        "na logística",
        "aguardando retirar",
        "aguardando presencial",
        "recebido pelo colaborador",
    )
    if any(term in normalized for term in entrega_envio_terms):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="consultar_entrega_envio_kanbanize",
            tool_arguments={"query": normalized},
            reason="Consulta de cards nas colunas de Entrega / Envio do Kanbanize.",
            confidence=0.93,
        )

    if "totvs" in alnum_terms and any(term in normalized for term in ("bloquear", "desbloquear", "desbloquar")):
        return RouteDecision(route="tool", should_use_tool=True, tool_name="alterar_status_totvs", reason="Pedido para alterar status de usuario no TOTVS.", confidence=0.95)

    if "totvs" in alnum_terms:
        return RouteDecision(route="totvs", should_use_tool=True, tool_name="consultar_totvs", reason="Pergunta parece consulta operacional de status TOTVS.", confidence=0.88)

    ninja_terms = ("ativo", "ativos", "device", "devices", "equipamento", "equipamentos", "notebook", "notebooks")
    if any(term in alnum_terms for term in ninja_terms):
        return RouteDecision(route="ativos_ninja", should_use_tool=True, tool_name="consultar_ativos_ninja", reason="Pergunta parece consulta de ativos ou devices no Ninja.")
        
    return None

def check_db_management(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    create_triggers = (
        "pessoa nova",
        "colaborador novo",
        "novo colaborador",
        "entrou uma pessoa",
        "entrou um funcionario",
        "entrou um funcionário",
        "cadastra ",
        "cadastrar ",
        "cria colaborador",
        "criar colaborador",
    )
    if any(trigger in normalized for trigger in create_triggers):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="criar_colaborador",
            tool_arguments={"query": normalized},
            reason="Pedido de criacao de colaborador no banco.",
            confidence=0.90,
        )

    update_triggers = (
        "trocou de gestor",
        "muda o departamento",
        "mudar o departamento",
        "altera o departamento",
        "alterar o departamento",
        "muda a area",
        "muda a área",
        "altera a area",
        "altera a área",
        "login de ad",
        "login ad",
        "login totvs",
    )
    if any(trigger in normalized for trigger in update_triggers) and any(
        verb in normalized for verb in ("muda", "mudar", "altera", "alterar", "trocou", "correto", "errado")
    ):
        return RouteDecision(
            route="tool",
            should_use_tool=True,
            tool_name="alterar_colaborador",
            tool_arguments={"query": normalized},
            reason="Pedido de alteracao de dados cadastrais de colaborador.",
            confidence=0.90,
        )

    return None

def check_colaborador(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    if "gestor" in alnum_terms:
        return RouteDecision(route="gestor", should_use_tool=True, tool_name="consultar_gestor", reason="Pergunta parece consulta de gestor.", confidence=0.82)

    collaborator_terms = {"colaborador", "email", "login", "departamento", "ferias", "férias", "vpn", "ad"}
    if "buscar" in alnum_terms or any(term in alnum_terms for term in collaborator_terms):
        return RouteDecision(route="colaborador", should_use_tool=True, tool_name="consultar_colaborador", reason="Pergunta parece consulta de dados do colaborador.")
        
    return None

def check_memory(normalized: str, alnum_terms: list[str]) -> RouteDecision | None:
    memory_triggers = ("lembra", "qual modelo", "qual decisão", "decidimos", "preferencia", "preferência", "contexto do projeto", "o que usamos", "nosso projeto")
    if any(trigger in normalized for trigger in memory_triggers):
        return RouteDecision(route="memory", should_use_tool=True, tool_name="retrieve_memory", reason="Pergunta parece depender de memoria persistente do projeto ou usuario.")
    return None

RULES = [
    check_docs,
    check_capabilities,
    check_ferias,
    check_operacao,
    check_relatorios,
    check_integracoes,
    check_db_management,
    check_colaborador,
    check_memory,
]
