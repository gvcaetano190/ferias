from __future__ import annotations

from dataclasses import dataclass
import re

from apps.lang.knowledge_base import KnowledgeBase
from apps.docusign.services import DocuSignTermRouter


@dataclass
class RouteDecision:
    route: str
    should_use_tool: bool
    tool_name: str = ""
    tool_arguments: dict | None = None
    reason: str = ""


class IntentRouter:
    def __init__(self, knowledge_base: KnowledgeBase | None = None) -> None:
        self.knowledge_base = knowledge_base or KnowledgeBase()

    def decide(self, text: str) -> RouteDecision:
        normalized = " ".join((text or "").strip().lower().split())
        alnum_terms = re.findall(r"[a-zA-ZÀ-ÿ0-9_]+", normalized)
        if not normalized:
            return RouteDecision(
                route="chat",
                should_use_tool=False,
                reason="Mensagem vazia.",
            )

        operational_verbs = ("bloquear", "desbloquear", "desbloquar", "sincronizar", "executar", "rodar", "aplicar")
        if self.knowledge_base.is_docs_query(normalized) and not any(verb in normalized for verb in operational_verbs):
            return RouteDecision(
                route="docs",
                should_use_tool=True,
                tool_name="search_docs",
                tool_arguments={"query": text, "top_k": 3},
                reason="Pergunta parece relacionada a documentacao, API ou integracao.",
            )

        capabilities_terms = {"ajuda", "help", "menu", "comandos", "opcoes", "opções", "oi", "ola", "olá"}
        greeting_phrases = ("bom dia", "boa tarde", "boa noite")
        if (
            any(term in alnum_terms for term in capabilities_terms)
            or any(phrase in normalized for phrase in greeting_phrases)
            or "o que voce faz" in normalized
            or "o que você faz" in normalized
        ):
            return RouteDecision(
                route="capabilities",
                should_use_tool=True,
                tool_name="listar_capacidades",
                tool_arguments={"query": text},
                reason="Usuario quer saber as capacidades do agente.",
            )

        month_terms = tuple(name for name in ("janeiro", "jan", "fevereiro", "fev", "marco", "mar", "abril", "abr", "maio", "mai", "junho", "jun", "julho", "jul", "agosto", "ago", "setembro", "set", "outubro", "out", "novembro", "nov", "dezembro", "dez"))
        if any(term in alnum_terms for term in ("sai", "saida", "saidas", "saindo")) and (
            any(term in alnum_terms for term in ("ferias", "férias", "hoje", "amanha", "amanhã"))
            or any(term in alnum_terms for term in month_terms)
        ):
            return RouteDecision(
                route="ferias",
                should_use_tool=True,
                tool_name="listar_saidas_ferias",
                tool_arguments={"query": text},
                reason="Pergunta sobre saidas de ferias.",
            )

        if any(term in alnum_terms for term in ("volta", "retorno", "retornos", "voltando")) and (
            any(term in alnum_terms for term in ("ferias", "férias", "hoje", "amanha", "amanhã"))
            or any(term in alnum_terms for term in month_terms)
        ):
            return RouteDecision(
                route="ferias",
                should_use_tool=True,
                tool_name="listar_retornos_ferias",
                tool_arguments={"query": text},
                reason="Pergunta sobre retornos de ferias.",
            )

        if "ausente" in alnum_terms or "ausentes" in alnum_terms or "ferias agora" in normalized or "férias agora" in normalized or "esta de ferias" in normalized or "está de férias" in normalized:
            return RouteDecision(
                route="ferias",
                should_use_tool=True,
                tool_name="listar_ausentes_ferias",
                tool_arguments={"query": text},
                reason="Pergunta sobre colaboradores ausentes em ferias.",
            )

        if "resumo" in alnum_terms and any(term in normalized for term in ("ferias", "férias", "mes", "mês")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="resumir_ferias_periodo",
                tool_arguments={"query": text},
                reason="Pergunta pede resumo de ferias por periodo.",
            )

        if any(term in normalized for term in ("previsao", "previsão")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="prever_acoes_block",
                tool_arguments={"query": text},
                reason="Pergunta pede previsao de acoes do block.",
            )

        if any(term in normalized for term in ("ultima sincronizacao", "última sincronização", "ultimo sync", "último sync", "ultima sync")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="consultar_ultima_sincronizacao",
                tool_arguments={"query": text},
                reason="Pergunta pede status do ultimo sync e do block.",
            )

        if any(term in normalized for term in ("lista final", "fila final")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="listar_fila_final_block",
                tool_arguments={"query": text},
                reason="Pergunta pede a fila final do block.",
            )

        if any(term in alnum_terms for term in ("agenda", "tasks", "agendamento")) or "proxima execucao" in normalized or "proximas execucoes" in normalized:
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="listar_agenda_tasks",
                tool_arguments={"query": text},
                reason="Pergunta pede a agenda de tasks.",
            )

        if any(term in normalized for term in ("erro do block", "erros do block", "log do block", "logs do block", "falhou hoje")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="consultar_logs_block",
                tool_arguments={"query": text},
                reason="Pergunta pede logs recentes do block.",
            )

        if "dashboard" in alnum_terms or "relatorio" in normalized or "print do relatorio" in normalized:
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="gerar_dashboard_ferias",
                tool_arguments={"query": text},
                reason="Pedido de dashboard ou print do relatorio.",
            )

        if DocuSignTermRouter.extract_term(text):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="consultar_docusign_termo",
                tool_arguments={"query": text},
                reason="Consulta de termo do DocuSign.",
            )

        if normalized.startswith("chegou "):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="registrar_chegada_kanbanize",
                tool_arguments={"query": text},
                reason="Comando operacional do Kanbanize para chegada de ativo.",
            )

        if normalized.startswith("prazo "):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="adiar_alerta_kanbanize",
                tool_arguments={"query": text},
                reason="Comando operacional do Kanbanize para adiar alerta.",
            )

        if any(term in normalized for term in ("devolucao atrasada", "devolução atrasada", "alertas de retorno", "pendencias kanbanize", "pendências kanbanize")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="consultar_alertas_kanbanize",
                tool_arguments={"query": text},
                reason="Pergunta pede alertas ativos do Kanbanize.",
            )

        if any(term in normalized for term in ("sincronizar", "sincroniza", "atualiza a planilha", "roda sync")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="sincronizar_planilha",
                tool_arguments={"query": text},
                reason="Pedido para executar sincronizacao da planilha.",
            )

        if any(term in normalized for term in ("verificacao operacional", "verificacao", "preflight")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="executar_verificacao_operacional",
                tool_arguments={"query": text},
                reason="Pedido para executar verificacao operacional.",
            )

        if any(term in normalized for term in ("executar block", "aplicar fila final", "rodar bloqueios", "rodar desbloqueios", "executar fila final")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="executar_fila_final_block",
                tool_arguments={"query": text},
                reason="Pedido para executar a fila final do block.",
            )

        if "totvs" in alnum_terms and any(term in normalized for term in ("bloquear", "desbloquear", "desbloquar")):
            return RouteDecision(
                route="tool",
                should_use_tool=True,
                tool_name="alterar_status_totvs",
                tool_arguments={"query": text},
                reason="Pedido para alterar status de usuario no TOTVS.",
            )

        if "totvs" in alnum_terms:
            return RouteDecision(
                route="totvs",
                should_use_tool=True,
                tool_name="consultar_totvs",
                tool_arguments={"term": text},
                reason="Pergunta parece consulta operacional de status TOTVS.",
            )

        if "gestor" in alnum_terms:
            return RouteDecision(
                route="gestor",
                should_use_tool=True,
                tool_name="consultar_gestor",
                tool_arguments={"term": text},
                reason="Pergunta parece consulta de gestor.",
            )

        ninja_terms = ("ativo", "ativos", "device", "devices", "equipamento", "equipamentos", "notebook", "notebooks")
        if any(term in alnum_terms for term in ninja_terms):
            return RouteDecision(
                route="ativos_ninja",
                should_use_tool=True,
                tool_name="consultar_ativos_ninja",
                tool_arguments={"term": text},
                reason="Pergunta parece consulta de ativos ou devices no Ninja.",
            )

        collaborator_terms = ("colaborador", "email", "login", "departamento", "ferias", "férias", "vpn", "ad")
        if "buscar" in alnum_terms or any(term in normalized for term in collaborator_terms):
            return RouteDecision(
                route="colaborador",
                should_use_tool=True,
                tool_name="consultar_colaborador",
                tool_arguments={"term": text},
                reason="Pergunta parece consulta de dados do colaborador.",
            )

        memory_triggers = (
            "lembra",
            "qual modelo",
            "qual decisão",
            "decidimos",
            "preferencia",
            "preferência",
            "contexto do projeto",
            "o que usamos",
            "nosso projeto",
        )
        if any(trigger in normalized for trigger in memory_triggers):
            return RouteDecision(
                route="memory",
                should_use_tool=True,
                tool_name="retrieve_memory",
                tool_arguments={"query": text, "top_k": 3},
                reason="Pergunta parece depender de memoria persistente do projeto ou usuario.",
            )

        return RouteDecision(
            route="chat",
            should_use_tool=False,
            reason="Pergunta segue fluxo normal de conversa.",
        )
