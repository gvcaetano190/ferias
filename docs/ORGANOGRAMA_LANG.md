# Organograma do Lang

Este documento mostra quantos agentes existem no app `apps/lang` e como eles se relacionam no fluxo.

## Quantos Agentes Existem?

Hoje existem **3 agentes/subagentes conceituais**:

1. `LangGraph` / `LangGraphService`: agente orquestrador principal.
2. `RagAgent`: subagente de contexto, documentação e conhecimento.
3. `MemoryAgent`: subagente de memória persistente.

Além deles, existem **6 tools de domínio**. Elas executam consultas reais, mas não são agentes:

- `search_docs`
- `retrieve_memory`
- `consultar_totvs`
- `consultar_colaborador`
- `consultar_gestor`
- `consultar_ativos_ninja`

Também existem serviços auxiliares, como `MemoryExtractor`, `MemoryPolicy`, `MemoryService`, `KnowledgeBase` e `EmbeddingService`.

## Organograma

```mermaid
flowchart TD
    U["Usuario / Bot / CLI"] --> LS["LangService"]
    LS --> LGS["LangGraphService"]
    LGS --> LG["LangGraph Orchestrator"]

    LG --> RS["resume_session"]
    RS --> RWM["route_with_model"]

    RWM --> IR["IntentRouter\nheuristica local"]
    RWM --> MR["ModelRouter\nLLM decide JSON"]
    IR --> VD["validacao de seguranca"]
    MR --> VD

    VD --> ROUTE{"Rota escolhida"}

    ROUTE -->|chat| CHAT["chat_response"]
    ROUTE -->|docs| DOCS["search_docs_node"]
    ROUTE -->|memory| MEMRET["retrieve_memory_node"]
    ROUTE -->|tool| TOOLNODE["run_domain_tool_node"]
    ROUTE -->|clarify| CLARIFY["clarify_user"]

    CHAT --> RAG["RagAgent"]
    DOCS --> RAG
    RAG --> KB["KnowledgeBase"]
    RAG --> MSR["MemoryService.retrieve"]
    KB --> KCHUNK["LangKnowledgeChunk\nchunks + metadata + embeddings"]
    KB --> IDX["data/lang_knowledge/index.json\nfallback portatil"]
    KB --> EMB["EmbeddingService\nLM Studio /embeddings"]

    TOOLNODE --> REG["ToolRegistry"]
    REG --> T1["search_docs"]
    REG --> T2["retrieve_memory"]
    REG --> T3["consultar_totvs"]
    REG --> T4["consultar_colaborador"]
    REG --> T5["consultar_gestor"]
    REG --> T6["consultar_ativos_ninja"]

    T3 --> DOMAIN["Apps de dominio\npeople / totvs / ninja / bot"]
    T4 --> DOMAIN
    T5 --> DOMAIN
    T6 --> DOMAIN

    CHAT --> OUT["Resposta final"]
    DOCS --> OUT
    MEMRET --> OUT
    TOOLNODE --> OUT
    CLARIFY --> OUT

    OUT --> MA["MemoryAgent"]
    MA --> MX["MemoryExtractor\nLLM + heuristica"]
    MA --> MP["MemoryPolicy\nseguranca + qualidade"]
    MA --> MSP["MemoryService.register"]
    MSP --> LM["LangMemory\nsemantic / episodic / procedural / preference"]

    OUT --> LOG["LangConversationLog\nauditoria"]
    CLARIFY --> STATE["LangSessionState\npendencias funcionais"]
    LG --> CP["Checkpointer LangGraph\nthread_id = session_key/user_key"]
```

## Papel de Cada Agente

### 1. LangGraph Orchestrator

É o agente principal. Ele decide o caminho da conversa:

- retomar pendências;
- rotear intenção;
- chamar docs, memória, chat ou tools;
- enviar a interação para o `MemoryAgent`;
- finalizar resposta.

Arquivos principais:

- `apps/lang/graph/app.py`
- `apps/lang/graph/nodes.py`
- `apps/lang/graph/service.py`

### 2. RagAgent

É o subagente de contexto. Ele recupera:

- memórias persistentes relevantes;
- chunks de documentação;
- metadados de fonte/tags;
- embeddings quando disponíveis.

Arquivos principais:

- `apps/lang/rag/agent.py`
- `apps/lang/rag/knowledge_base.py`
- `apps/lang/embedding_service.py`

### 3. MemoryAgent

É o subagente de memória. Ele roda depois da resposta e decide se algo deve ser guardado para o futuro.

Ele usa:

- `MemoryExtractor`: extrai candidato com LLM ou heurística.
- `MemoryPolicy`: bloqueia dados sensíveis e normaliza tipo/categoria.
- `MemoryService`: salva/busca no banco.

Tipos de memória:

- `semantic`: fatos estáveis.
- `episodic`: decisões ou acontecimentos.
- `procedural`: como operar/fazer.
- `preference`: preferências do usuário.

Arquivos principais:

- `apps/lang/memory/agent.py`
- `apps/lang/memory/extractor.py`
- `apps/lang/memory/policy.py`
- `apps/lang/memory/service.py`

Observacao:

Os arquivos da raiz do app ainda existem por compatibilidade, mas novos imports devem usar os pacotes `graph/`, `memory/`, `rag/` e `routing/`.

## Fluxo Resumido

```text
Entrada
  -> LangGraph
  -> roteamento
  -> RAG/tools/chat
  -> resposta
  -> MemoryAgent
  -> logs + memória persistente quando relevante
```

## Como Crescer

Para adicionar um novo agente ou subagente:

1. Defina se ele decide, recupera contexto, executa ação ou aprende.
2. Se ele só consulta um serviço, provavelmente é uma tool, não um agente.
3. Se ele tem política própria e usa IA para decidir algo, pode ser subagente.
4. Conecte o novo subagente no LangGraph como nó explícito.
5. Registre logs e resultados para auditoria.

Regra prática:

- `Agent`: decide ou interpreta com autonomia.
- `Tool`: executa uma ação bem definida.
- `Service`: encapsula persistência, integração ou regra reutilizável.
