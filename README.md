# Integracao Kanbanize (Businessmap)

Este projeto possui um app Django integrado (`apps.kanbanize`) para comunicacao direta com a API V2 do Kanbanize/Businessmap.

## Configuracao

A configuracao das credenciais do Kanbanize nao e feita por `.env` ou chaves expostas no codigo, mas sim utilizando a tabela `OperationalSettings` pelo painel de Admin do Django.

1. Acesse o painel Admin em `/admin`
2. Va em **Core > Configuracoes operacionais**
3. Preencha os campos:
   - **Kanbanize base url**: `https://SUA_EMPRESA.kanbanize.com`
   - **Kanbanize api key**: `sua_chave_de_api_aqui`
   - **Kanbanize board id**: `75`

O campo `Kanbanize board id` define qual board os scripts podem consultar e movimentar. Para trocar a area de trabalho atendida pela integracao, basta alterar esse valor no Admin.

Quando a estrutura do board e sincronizada, os nomes e IDs de workflows, colunas e lanes ficam salvos no banco. Isso permite que o sistema resolva nomes como `Desligamento` e `Done` usando o cache local antes de falar com a API.

## Scripts Utilitarios

Dois scripts de conveniencia foram disponibilizados na pasta `scripts/`. Eles devem ser rodados no ambiente virtual ativado e usam sempre o board configurado no Admin.

### Descobrir Estrutura do Board Configurado

Usado para ver a lista de IDs de Workflows, Colunas e Lanes do board configurado.
Esse comando tambem sincroniza a estrutura no banco.

```bash
python scripts/descobrir_estrutura_board.py
```

### Mover Card

Script focado em movimentar cards dentro do board configurado. Aceita `--card-id` exato ou `--search` para pesquisar no titulo.
Ao mover um card, o script primeiro tenta resolver `workflow`, `column` e `lane` pelo que esta salvo no banco. Se nao encontrar, ele sincroniza a estrutura do board e tenta novamente.

```bash
# Mover passando ID exato do card
python scripts/mover_card_desligamento.py \
  --card-id 73931 \
  --workflow "Desligamento" \
  --column "Done" \
  --yes

# Mover passando termo de busca
python scripts/mover_card_desligamento.py \
  --search "PRINT715" \
  --workflow "Desligamento" \
  --column "Done"
```

## Testes Unitarios

Para garantir a qualidade, os testes unitarios do client (`KanbanizeAPI`) nao batem na API real.
Execute os testes usando pytest:

```bash
pytest apps/kanbanize/tests/
```

## Lang local com LM Studio

Foi adicionada uma base inicial para o app Lang em `apps.lang`, com cliente HTTP em `integrations/lmstudio`.

### Variaveis de ambiente

Configure no `.env`:

```bash
LMSTUDIO_BASE_URL=http://127.0.0.1:1234/v1
LMSTUDIO_MODEL=qwen/qwen3.5-9b
LMSTUDIO_API_KEY=lm-studio
LMSTUDIO_TIMEOUT_SECONDS=120
```

### Teste rapido no terminal

Com o LM Studio rodando localmente:

```bash
python manage.py lang_prompt "me responda com um teste rapido"
```

Perfis disponiveis:

```bash
python manage.py lang_prompt "me responda com um teste rapido" --profile normal
python manage.py lang_prompt "me responda com um teste rapido" --profile fast
python manage.py lang_prompt "analise este problema com mais cuidado" --profile thinking
```

O atalho `--fast` continua disponivel e equivale a um perfil rapido com resposta curta.

### Base local de conhecimento das APIs

Para baixar documentacao oficial/publica das APIs usadas no projeto e reconstruir o indice local de conhecimento:

```bash
python manage.py lang_sync_knowledge
```

Os arquivos sao salvos em `data/lang_knowledge/` e o indice final vai para `data/lang_knowledge/index.json`.

### Subir homolog sem tasks

O script `scripts/server/start_server.sh` sobe web + `qcluster`.
Para homologacao sem executar tasks agendadas, use:

```bash
./scripts/server/start_homolog_web.sh
```

Ou rode diretamente:

```bash
python scripts/server/run_server.py
```

### Fallback de credenciais sem keyring

Em ambientes de homologacao onde a biblioteca `keyring` nao estiver instalada, as integracoes podem usar variaveis de ambiente:

```bash
TOTVS_USERNAME=usuario_tecnico
TOTVS_PASSWORD=senha_tecnica
NINJAONE_CLIENT_ID=seu_client_id
NINJAONE_CLIENT_SECRET=seu_client_secret
```

Se essas variaveis estiverem presentes, elas tem prioridade como fallback de leitura de credenciais.

## LangGraph Studio

Foi adicionada uma base inicial do fluxo principal do Lang em LangGraph.

- grafo principal: `apps/lang/langgraph_app.py`
- estado: `apps/lang/langgraph_state.py`
- nos: `apps/lang/langgraph_nodes.py`
- configuracao do Studio: `langgraph.json`

### Ver o Mermaid do fluxo

```bash
python manage.py langgraph_mermaid
```

### Instalar dependencias

```bash
pip install -r requirements.txt
```

Para usar o Studio local, instale as dependencias extras:

```bash
pip install -r requirements-langgraph-dev.txt
```

### Atualizar base do Lang apos deploy

Depois de `git pull` em producao, rode migrations e reindexe a base local:

```bash
python manage.py migrate
python manage.py lang_sync_knowledge
```

O `lang_sync_knowledge` preenche a tabela `LangKnowledgeChunk`. Se o LM Studio expuser `/embeddings`, tambem grava vetores; se nao, a busca continua funcionando por texto/metadados.

### Abrir no Studio

```bash
langgraph dev
```

O comando deve expor algo como:

- `API: http://localhost:2024`
- `Docs: http://localhost:2024/docs`
- `LangSmith Studio Web UI: https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`

Se quiser evitar tracing externo no desenvolvimento local:

```bash
LANGSMITH_TRACING=false
```
