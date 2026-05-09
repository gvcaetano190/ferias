# Arquitetura do App Lang

Este documento descreve o estado atual do `apps/lang`, a ideia original do projeto, o que já foi implantado e como continuar crescendo sem espalhar lógica de IA pelo sistema.

## Objetivo do projeto

O `apps/lang` é o app principal de linguagem natural. Ele recebe uma mensagem, entende a intenção, decide se deve conversar, buscar contexto, consultar uma tool ou executar uma ação com confirmação, e devolve uma resposta auditável.

Ele não substitui os apps de domínio. O papel dele é orquestrar:

- `people`
- `block`
- `sync`
- `totvs`
- `kanbanize`
- `reports`
- `notifications`

A regra de negócio continua nesses módulos; o `lang` entende, roteia, consulta, confirma, responde e registra.

## Ideia inicial

A ideia inicial do projeto foi sair de comandos fixos e menus rígidos para um agente conversacional local, mas sem deixar a arquitetura virar uma mistura de IA com regra de negócio.

As decisões de base foram:

- usar `LangGraph` como orquestrador explícito
- manter serviços de domínio fora do `lang`
- usar `LM Studio` como backend local/OpenAI-compatible
- separar memória curta, memória persistente e RAG
- registrar logs de execução e conversa
- preparar o sistema para crescer lateralmente por tools

## Fluxo principal hoje

```mermaid
flowchart TD
    A["Entrada: terminal hoje / WhatsApp depois"] --> B["LangGraphService.ask_with_metadata"]
    B --> C["resume_session"]
    C --> D{"Existe pendência?"}
    D -->|Sim| E["retoma confirmação ou esclarecimento"]
    D -->|Não| F["route_with_model"]
    F --> G["IntentRouter"]
    F --> H["ModelRouter"]
    G --> I["validação final"]
    H --> I
    I --> J{"route"}
    J -->|chat| K["chat_response"]
    J -->|docs| L["search_docs"]
    J -->|memory| M["retrieve_memory"]
    J -->|tool/capabilities/ferias/pessoa| N["run_domain_tool"]
    J -->|clarify| O["clarify_user"]
    K --> P["MemoryAgent"]
    L --> P
    M --> P
    N --> P
    O --> P
    P --> Q["logs + memória persistente quando relevante"]
    Q --> R["resposta final"]
```

## Estrutura atual do app

Hoje o `apps/lang` já tem uma estrutura nova em paralelo com alguns módulos legados/compatíveis.

### Fachadas e fluxo

- `langgraph_service.py`: entrada principal usada pelo app Lang.
- `langgraph_app.py`: monta o grafo principal.
- `langgraph_nodes.py`: nós executáveis do fluxo.
- `langgraph_state.py`: estado compartilhado do grafo.
- `services.py`: formatação de respostas, retomada de sessão, logs e utilidades.
- `studio_service.py`: monta a visão operacional inicial do `Agent Control Studio`.
- `views.py` + `urls.py`: expõem a interface web inicial em `/lang/studio/`.

### Pacotes novos já criados

- `graph/`
  - `app.py`
  - `nodes.py`
  - `state.py`
- `memory/`
  - `agent.py`
  - `extractor.py`
  - `policy.py`
  - `service.py`
- `rag/`
  - `agent.py`
  - `knowledge_base.py`
- `routing/`
  - `intent.py`
  - `model.py`
- `tools/`
  - `base.py`
  - `docs.py`
  - `people.py`
  - `vacations.py`
  - `operations.py`

### Observação importante

Ainda existem módulos equivalentes na raiz do app, como:

- `memory_agent.py`
- `memory_extractor.py`
- `memory_policy.py`
- `memory_service.py`
- `rag_agent.py`
- `knowledge_base.py`
- `intent_router.py`
- `model_router.py`

Hoje isso funciona como uma fase de transição/compatibilidade. O projeto já está melhor organizado, mas a migração para usar só os pacotes novos ainda não foi finalizada.

## Ferramentas já implantadas

O `ToolRegistry` hoje registra estas tools:

### Conhecimento e memória

- `search_docs`
- `retrieve_memory`

### Pessoas e acessos

- `consultar_totvs`
- `consultar_colaborador`
- `consultar_gestor`
- `consultar_ativos_ninja`

### Férias

- `listar_capacidades`
- `listar_saidas_ferias`
- `listar_retornos_ferias`
- `listar_ausentes_ferias`
- `resumir_ferias_periodo`

### Operação

- `prever_acoes_block`
- `consultar_ultima_sincronizacao`
- `listar_fila_final_block`
- `listar_agenda_tasks`
- `consultar_logs_block`
- `gerar_dashboard_ferias`
- `consultar_docusign_termo`
- `consultar_alertas_kanbanize`

### Ações com confirmação

- `sincronizar_planilha`
- `executar_verificacao_operacional`
- `executar_fila_final_block`
- `alterar_status_totvs`
- `registrar_chegada_kanbanize`
- `adiar_alerta_kanbanize`

## Como o agente escolhe a tool

O fluxo atual combina duas camadas:

### 1. `IntentRouter`

Roteamento determinístico por palavras-chave e contexto local.

Ele já reconhece, por exemplo:

- ajuda/menu/capacidades
- férias, saídas, retornos, ausentes
- TOTVS, gestor, colaborador, ativos
- docs/API/documentação
- memória/contexto anterior
- ações operacionais como sync, verificação e block

### 2. `ModelRouter`

Quando a heurística não basta, o modelo responde em JSON com:

- rota
- tool
- argumentos
- razão

Depois disso, o `services.py` ainda faz validação final para evitar rota errada em mensagens ambíguas ou perigosas.

## Sessão, confirmação e segurança

O projeto já tem uma base boa de controle conversacional:

- `LangSessionState` guarda pendências por `user_key` + `session_key`
- confirmações de action ficam vinculadas à sessão
- o agente não executa tool crítica em um `sim` solto
- ambiguidade de colaborador gera desambiguação antes da ação

Hoje já existe confirmação por sessão para:

- sincronização
- verificação operacional
- fila final de block
- alteração de status no TOTVS
- chegada/adiamento no Kanbanize

## Memória

O Lang já separa memória curta e memória durável.

### Memória curta

- vem do checkpointer do LangGraph
- reutiliza estado da thread por `thread_id`
- guarda contexto curto de execução

### Memória persistente

Passa por:

- `MemoryAgent`
- `MemoryExtractor`
- `MemoryPolicy`
- `MemoryService`

Tipos formais usados:

- `semantic`
- `episodic`
- `procedural`
- `preference`

A persistência automática tenta salvar apenas fatos úteis para contexto futuro, não qualquer resposta operacional temporária.

## RAG e base de conhecimento

O sistema já possui um RAG híbrido funcional.

### Estado atual

- fontes em `data/lang_knowledge/`
- chunks persistidos em `LangKnowledgeChunk`
- sync por `python manage.py lang_sync_knowledge`
- embeddings locais quando o endpoint estiver disponível
- fallback lexical quando embeddings não existirem

### Busca híbrida atual

O ranking combina:

- vetor denso
- vetor esparso
- fusão por `RRF (Reciprocal Rank Fusion)`

Isso já deixa a busca mais estável para crescer sem depender só de score textual.

## Rotas já reconhecidas pelo grafo

Hoje o estado do Lang reconhece estas rotas:

- `chat`
- `clarify`
- `docs`
- `memory`
- `tool`
- `capabilities`
- `ferias`
- `colaborador`
- `gestor`
- `totvs`
- `ativos_ninja`

## Logs e auditoria já existentes

Hoje já existem:

- `LangConversationLog`
- `LangSessionState`
- `LangMemory`
- `LangKnowledgeChunk`

Esses modelos já cobrem:

- histórico conversacional
- tools chamadas
- resultado final
- pendências de sessão
- memória durável
- chunks de conhecimento

O que ainda não existe é uma camada operacional separada para fila, timeline e auditoria de execução crítica. Isso é exatamente o próximo passo com o `Agent Control Studio`.

## Agent Control Studio

O Studio começou a ser implantado no front do sistema com uma página real em:

- `/lang/studio/`

Essa primeira versão já mostra:

- mensagens recentes processadas pelo Lang
- confirmações pendentes por sessão
- uso de rotas e tools
- memórias ativas
- volume de chunks de conhecimento
- status planejado x ativo das partes do agente

Ele já ganhou a base persistente própria com:

- `LangInboundMessage`
- `LangExecutionRun`
- `LangExecutionStep`
- `LangToolAudit`
- `LangStudioRuntimeService`

Então o estado atual é:

- o front do Studio já existe
- a espinha dorsal de fila/execução já existe
- o que ainda falta é integrar essa camada automaticamente ao fluxo do `LangGraphService` e enriquecer a timeline em tempo real

## O que já melhorou estruturalmente

Estas melhorias já foram implantadas:

- `apps/lang/tools.py` foi quebrado em `apps/lang/tools/`
- `listar_capacidades` agora usa metadados reais do registry
- tools de férias ganharam filtros por data, mês, intervalo, departamento e gestor
- confirmação de actions foi centralizada por sessão
- o RAG deixou de ser só lexical e passou a usar híbrido com `RRF`
- documentação de arquitetura, organograma e backlog foi criada em `docs/`

## O que ainda falta no Lang

### Próxima grande entrega

- `Agent Control Studio`

### Depois disso

- `tool_policy.py`
- `tool_health_service.py`
- pipeline de ingestão documental
- adaptação do WhatsApp para chamar o `lang` como fluxo principal

## Como crescer lateralmente

A direção correta para crescer este projeto continua sendo:

1. criar serviço real no app de domínio
2. expor uma tool fina no `lang`
3. registrar no `ToolRegistry`
4. ensinar `IntentRouter` e `ModelRouter`
5. adicionar testes
6. documentar no `ARQUITETURA_LANG.md` e no backlog

O `lang` deve continuar sendo o maestro, não o dono da regra de negócio.

## Comandos úteis

```bash
python manage.py lang_prompt "quem sai de ferias hoje?"
python manage.py lang_doc_qa "como consultar status TOTVS?"
python manage.py lang_search_knowledge "kanbanize retorno"
python manage.py lang_sync_knowledge
python manage.py langgraph_mermaid
```

## Operação e deploy

Depois de atualizar em produção:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py check
python manage.py lang_sync_knowledge
```

Se quiser recursos extras de Studio/checkpointer SQLite:

```bash
pip install -r requirements-langgraph-dev.txt
```

Variáveis importantes:

```bash
LMSTUDIO_BASE_URL=http://127.0.0.1:1234/v1
LMSTUDIO_MODEL=seu-modelo-chat
LMSTUDIO_EMBEDDING_MODEL=seu-modelo-embedding
LMSTUDIO_API_KEY=lm-studio
```

## Status do WhatsApp hoje

Hoje o `lang` já entende e responde boa parte das intenções que antes dependiam de menu fixo, e o webhook do WhatsApp já ganhou um adaptador opcional para chamar o `LangGraphService`.

Então o cenário real é:

- o agente `lang` já está funcional como app principal
- o webhook ainda pode operar em modo legado ou modo `lang`, controlado por `LANG_WHATSAPP_ENABLED`
- o grupo de homologação pode ser isolado por `BOT_ALLOWED_GROUP`, por exemplo `120363387414003541@g.us`

Na prática:

- `LANG_WHATSAPP_ENABLED=false`: continua usando `BotService`
- `LANG_WHATSAPP_ENABLED=true`: usa `LangWhatsappService`
- `BOT_ALLOWED_GROUP=<jid-do-grupo>`: limita o processamento ao grupo autorizado
- `LANG_WHATSAPP_USE_MODEL_ROUTER=true|false`: controla se o WhatsApp usa o roteamento por LLM
- `LANG_WHATSAPP_USE_MEMORY_AGENT=true|false`: controla se o WhatsApp salva memória no fluxo síncrono
- `LANG_WHATSAPP_SEND_PRESENCE=true|false`: envia indicador de digitação no WhatsApp antes da resposta

Essa separação foi intencional para primeiro estabilizar tools, memória, RAG e confirmação antes de trocar o canal de entrada de produção.
