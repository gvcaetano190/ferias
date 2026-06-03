# Arquitetura do App Lang

Este documento descreve o `apps/lang` como ele funciona hoje e qual direcao arquitetural devemos preservar:

- o `lang` orquestra
- os apps de dominio executam a regra de negocio
- ferramentas e canais externos entram por adapters
- transicoes antigas devem ser consolidadas aos poucos, nunca multiplicadas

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
    A["Entrada: terminal ou WhatsApp"] --> B["LangWhatsappService ou chamada direta"]
    B --> C["LangStudioRuntimeService: inbox/run inicial"]
    C --> D["LangGraphService.ask_with_metadata"]
    D --> E["resume_session"]
    E --> F{"Existe pendência?"}
    F -->|Sim| G["retoma confirmação ou esclarecimento"]
    F -->|Não| H["route_with_model"]
    H --> I["IntentRouter + RoutingPolicy"]
    H --> J["ModelRouter (sob demanda)"]
    I --> K["validação final"]
    J --> K
    K --> L{"route"}
    L -->|chat| M["chat_response"]
    L -->|docs| N["search_docs"]
    L -->|memory| O["retrieve_memory"]
    L -->|tool/capabilities/ferias/pessoa| P["run_domain_tool"]
    L -->|clarify| Q["clarify_user"]
    M --> R["logs + resposta"]
    N --> R
    O --> R
    P --> R
    Q --> R
    R --> S["MemoryAgent síncrono quando faz sentido"]
    R --> T["memory postprocess em background quando aplicável"]
    S --> U["LangStudioRuntimeService: steps/auditoria/finalização"]
    T --> U
    U --> V["resposta final"]
```

## Estrutura atual do app

Hoje o `apps/lang` já tem uma estrutura nova em paralelo com alguns módulos legados/compatíveis.

### Fachadas e fluxo

- `graph/service.py`: entrada principal usada pelo app Lang.
- `graph/app.py`: monta o grafo principal.
- `graph/nodes.py`: nós executáveis do fluxo.
- `graph/state.py`: estado compartilhado do grafo.
- `services.py`: coordenação conversacional, sessão, logs e utilidades.
- `studio_service.py`: monta a visão operacional inicial do `Agent Control Studio`.
- `studio_runtime.py`: persiste inbox, run, step, auditoria e eventos auxiliares.
- `views.py` + `urls.py`: expõem a interface web inicial em `/lang/studio/`.
- `whatsapp_service.py`: adaptador de canal para Evolution API e grupo homologado.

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
  - `router.py`
- `tools/`
  - `base.py`
  - `docs.py`
  - `people.py`
  - `vacations.py`
  - `operations.py`

### Observacao importante

Os pacotes abaixo sao a superficie oficial para novas importacoes:

- `apps.lang.graph.*`
- `apps.lang.memory.*`
- `apps.lang.rag.*`
- `apps.lang.routing.*`

Ainda existem módulos equivalentes na raiz do app, como:

- `memory_agent.py`
- `memory_extractor.py`
- `memory_policy.py`
- `memory_service.py`
- `rag_agent.py`
- `knowledge_base.py`
- `intent_router.py`
- `model_router.py`

Hoje isso funciona como uma fase de transicao/compatibilidade. O objetivo atual nao e apagar tudo de uma vez, e sim manter a raiz antiga somente como compatibilidade enquanto os pontos internos passam a importar os pacotes novos.

Direcao recomendada:

1. parar de criar novas dependencias na raiz antiga
2. concentrar evolucoes nos pacotes `graph/`, `memory/`, `rag/` e `routing/`
3. manter wrappers de compatibilidade somente enquanto houver imports antigos externos
4. eliminar duplicacao restante quando o comportamento estiver estabilizado

Regra pratica para o time:

- se for escrever codigo novo, importe dos pacotes
- se encontrar import da raiz antiga, trate como compatibilidade
- se precisar mover implementacao, faca sem mudar a API publica dos pacotes

Wrappers legados permitidos hoje:

- `apps.lang.intent_router`
- `apps.lang.knowledge_base`
- `apps.lang.memory_agent`
- `apps.lang.memory_extractor`
- `apps.lang.memory_policy`
- `apps.lang.memory_service`
- `apps.lang.model_router`
- `apps.lang.rag_agent`
- `apps.lang.langgraph_app`
- `apps.lang.langgraph_nodes`
- `apps.lang.langgraph_service`
- `apps.lang.langgraph_state`

Esses arquivos devem continuar pequenos e sem regra propria. Se crescerem de novo, a arquitetura voltou a andar para tras.

## Camada operacional nova

O projeto já tem uma camada operacional própria para observabilidade e fila lógica:

- `LangInboundMessage`
- `LangExecutionRun`
- `LangExecutionStep`
- `LangToolAudit`

Isso permite separar:

- mensagem recebida
- execução do agente
- passos internos relevantes
- auditoria de tool crítica

O Studio já consome essa camada e atualiza a visão via HTMX sem precisar `F5`.

No canal WhatsApp, o `LangWhatsappService` usa uma fila sequencial simples por `session_key`:

- mensagem entra como `PENDING`
- o processador pega sempre a mais antiga primeiro
- durante a execução ela vira `PROCESSING`
- ao concluir, vira `DONE`, `FAILED` ou `WAITING_CONFIRMATION`

Esse desenho foi escolhido porque o ambiente atual usa um único grupo de homologação/produção. Ele garante ordem sem trazer uma infraestrutura maior do que o problema pede.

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

### Política atual do WhatsApp para memória

Hoje o canal do WhatsApp já usa duas estratégias:

- memória síncrona só quando o tipo de pergunta justifica
- pós-processamento em background para não travar respostas simples/operacionais

Esse pós-processamento é disparado por `apps/lang/tasks.py`.

## RAG e base de conhecimento

O sistema já possui um RAG híbrido funcional.

### Estado atual

- fontes em `data/lang_knowledge/`
- chunks persistidos em `LangKnowledgeChunk`
- documentos persistidos em `LangKnowledgeDocument`
- sync por `python manage.py lang_sync_knowledge`
- embeddings locais quando o endpoint estiver disponível
- fallback lexical quando embeddings não existirem
- `RAGService` como fachada principal de busca/ingestão

### Pipeline oficial de ingestão documental

Agora já existe um fluxo oficial para documentos novos:

- upload pelo Studio
- registro em `LangKnowledgeDocument`
- armazenamento bruto
- normalização para `.txt`
- ingestão via `DocumentIngestionService`
- indexação no RAG
- reindexação da base híbrida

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
- `LangKnowledgeDocument`
- `LangInboundMessage`
- `LangExecutionRun`
- `LangExecutionStep`
- `LangToolAudit`

Esses modelos já cobrem:

- histórico conversacional
- tools chamadas
- resultado final
- pendências de sessão
- memória durável
- chunks de conhecimento

Ou seja: a camada operacional separada já existe. O que continua evoluindo é a riqueza da timeline e das ações do painel.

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
- health cards de integração
- auditoria por tool no detalhe da mensagem
- retry básico por mensagem
- cancelamento de mensagens ativas
- filtros de inbox por status, rota, tool e texto
- classificação visual de erro
- retry automático para erro transitório com limite de tentativas
- timeline agrupada por fase
- detecção do step mais lento por run
- pipeline oficial de ingestão documental
- reprocessamento de documento pelo Studio
- atualização automática da tela via HTMX

Ele já ganhou a base persistente própria com `LangStudioRuntimeService` integrada ao fluxo do WhatsApp/homologação.

Então o estado atual é:

- o front do Studio já existe
- a espinha dorsal de fila/execução já existe
- a fila sequencial por sessão já existe no WhatsApp
- auto refresh já existe
- retry básico já existe
- o que ainda falta é aprofundar a timeline, filtros e cancelamento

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

- timeline mais rica e cancelamento no `Agent Control Studio`

### Depois disso

- mais granularidade de timeline no Studio
- consolidação final dos módulos novos vs legados
- expansão de testes fim a fim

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

Hoje o `lang` já entende e responde boa parte das intenções que antes dependiam de menu fixo, e o webhook do WhatsApp chama o fluxo principal do `LangGraphService`.

Então o cenário real é:

- o agente `lang` já está funcional como app principal no ambiente de homologação
- o webhook usa `LangWhatsappService` como canal único de entrada
- o grupo de homologação pode ser isolado por `BOT_ALLOWED_GROUP`, por exemplo `120363387414003541@g.us`

Na prática:

- `BOT_ALLOWED_GROUP=<jid-do-grupo>`: limita o processamento ao grupo autorizado
- `LANG_WHATSAPP_USE_MODEL_ROUTER=true|false`: controla se o WhatsApp usa o roteamento por LLM
- `LANG_WHATSAPP_USE_MEMORY_AGENT=true|false`: controla se o WhatsApp salva memória no fluxo síncrono
- `LANG_WHATSAPP_SEND_PRESENCE=true|false`: envia indicador de digitação no WhatsApp antes da resposta
- `LANG_WHATSAPP_PRESENCE_DELAY_MS`: ajusta a latência do indicador de digitação

### Política atual do canal WhatsApp

Hoje o canal já tem algumas decisões de produção embutidas:

- saudações simples como `oi`, `olá`, `bom dia`, `boa tarde` e `boa noite` respondem direto, sem tool e sem LLM
- pedidos explícitos de ajuda/menu/capacidades entram em fast-path
- o cache do WhatsApp não é mais genérico por texto:
  - respostas operacionais vivas não entram em cache
  - apenas capacidades/menu usam cache seguro
- o `MemoryAgent` síncrono foi reduzido para não pesar em intents rápidas e consultas operacionais óbvias
- memória pesada pode seguir em pós-processamento

### Política atual de confiança do roteamento

O sistema agora também já tem uma política formal de confiança:

- `high`: não chama `model_router`
- `medium` e `low`: podem chamar `model_router`

Isso foi centralizado em:

- `apps/lang/routing_policy.py`

E o `route_reason` já registra o nível de confiança observado.

Essa separação foi intencional para primeiro estabilizar tools, memória, RAG e confirmação antes de trocar o canal de entrada de produção.
