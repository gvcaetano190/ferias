# Falta para o agente substituir o menu fixo do WhatsApp

Este arquivo agora lista apenas o que realmente continua pendente no `apps/lang`. As tools principais, o roteamento inicial, a memória, o RAG híbrido e a base de confirmação por sessão já foram implantados.

## O que já está pronto

- `ToolRegistry` com tools reais organizadas em `apps/lang/tools/`.
- `listar_capacidades` usando metadados reais e agrupamento dinâmico.
- tools de férias:
  - `listar_saidas_ferias`
  - `listar_retornos_ferias`
  - `listar_ausentes_ferias`
  - `resumir_ferias_periodo`
- tools operacionais e de consulta:
  - `prever_acoes_block`
  - `consultar_ultima_sincronizacao`
  - `listar_fila_final_block`
  - `listar_agenda_tasks`
  - `consultar_logs_block`
  - `gerar_dashboard_ferias`
  - `consultar_docusign_termo`
  - `consultar_alertas_kanbanize`
- tools de ação com confirmação por sessão:
  - `sincronizar_planilha`
  - `executar_verificacao_operacional`
  - `executar_fila_final_block`
  - `alterar_status_totvs`
  - `registrar_chegada_kanbanize`
  - `adiar_alerta_kanbanize`
- `IntentRouter`, `ModelRouter` e LangGraph roteando para `capabilities`, `ferias`, `docs`, `memory`, `tool`, `chat` e rotas de pessoa.
- `MemoryAgent`, `MemoryExtractor`, `MemoryPolicy` e persistência de memória.
- RAG híbrido com vetor denso, vetor esparso e `RRF`.
- testes automatizados cobrindo capacidades, filtros de férias e confirmação por sessão.

## Agent Control Studio

Objetivo:

- transformar o agente em uma operação visível, observável e auditável
- controlar fila para um grupo único sem concorrência confusa
- enxergar cada mensagem, cada execução, cada erro e cada confirmação pendente

Componentes recomendados:

| Componente | Função |
| --- | --- |
| `LangInboundMessage` | Fila de entrada com status `PENDING`, `PROCESSING`, `WAITING_CONFIRMATION`, `DONE`, `FAILED`, `IGNORED`. Implantado. |
| `LangExecutionRun` | Uma execução do agente por mensagem, com duração, rota, tool e resultado final. Implantado. |
| `LangExecutionStep` | Timeline do fluxo: retomada, roteamento, tool, memória, resposta, erro. Implantado na base persistente. |
| `LangToolAudit` | Auditoria dedicada para ações críticas. Implantado. |
| `LangStudioService` | Fachada para inbox, métricas, retry, cancelamento e observabilidade. |
| `LangStudioRuntimeService` | Fachada operacional para enfileirar mensagem, abrir run, registrar steps e concluir/falhar. Implantado. |

Painel inicial:

- inbox com mensagens pendentes, em processamento, concluídas e com falha
- contador de fila e throughput
- última resposta gerada por mensagem
- rota e tool usadas
- duração total
- confirmação pendente por sessão
- falha técnica resumida
- saúde das integrações principais

O que já existe hoje:

- rota web `/lang/studio/`
- navegação no layout principal
- página inicial do Studio
- métricas sobre logs, memória, chunks, confirmações e fila
- models persistentes da fila e execução
- admin para inspeção operacional

O que ainda falta nesta frente:

- ligar o `LangGraphService` de forma automática ao `LangStudioRuntimeService`
- popular `LangExecutionStep` em tempo real durante o fluxo do agente
- criar retry/cancelamento no painel
- mostrar detalhes de cada run e audit trail no front

## Pendências estruturais depois do Studio

### Política e segurança

- criar `tool_policy.py` para centralizar:
  - permissão por canal/remetente
  - risco por tool
  - confirmação obrigatória
  - regras de execução
- criar auditoria operacional separada de `LangConversationLog`
- impedir execução de tools críticas fora de sessões/autores permitidos

### Observabilidade e robustez

- criar `tool_health_service.py` para validar TOTVS, DocuSign, LM Studio, dashboard local e Kanbanize antes da execução
- criar `response_artifacts.py` para padronizar retorno de texto, imagem, arquivo e confirmação
- criar `tool_timeout_guard` e fallbacks mais consistentes

### Crescimento do RAG

- criar pipeline oficial de ingestão documental
- permitir upload de documentação no sistema
- persistir documento bruto, chunks e reprocessamento de forma rastreável
- preparar base para embeddings locais mais fortes ou backend vetorial futuro

### WhatsApp por último

- criar `LangWhatsappService`
- plugar `apps/bot/views.py` no `LangGraphService`
- remover `MENSAGEM_AJUDA` fixa
- reduzir ou aposentar o `BotService` antigo

## Ordem recomendada

1. Implementar `Agent Control Studio`.
2. Criar `tool_policy.py` e auditoria operacional.
3. Criar `tool_health_service.py` e padronização de artifacts.
4. Implantar pipeline de ingestão documental para o RAG.
5. Plugar WhatsApp no `lang`.

## Definição de pronto para substituir o menu fixo

O WhatsApp pode abandonar o menu fixo quando:

- o webhook chamar o `lang` como app principal
- as actions críticas respeitarem política, permissão e auditoria
- o `Agent Control Studio` permitir acompanhar fila e execuções
- o fallback de ajuda vier de `listar_capacidades`, não de texto fixo
