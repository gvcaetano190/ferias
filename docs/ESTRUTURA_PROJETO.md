# Estrutura do Projeto

Este projeto foi organizado para crescer por dominio e nao por tipo de arquivo solto.

## Leitura Rapida da Raiz

- `manage.py`: entrada padrao do Django
- `README.md`: onboarding curto
- `requirements.txt`: dependencias de runtime
- `requirements-langgraph-dev.txt`: extras para desenvolvimento do app Lang
- `langgraph.json`: configuracao do Studio/CLI do LangGraph
- `.env.example`: configuracao de referencia
- `docs/`: documentacao tecnica e operacional
- `data/`: banco local, cache, downloads e logs de runtime

## Pastas Principais

### `apps/`

Contem os modulos de dominio e aplicacao.

Exemplos:

- `apps/sync`
- `apps/block`
- `apps/totvs`
- `apps/people`
- `apps/notifications`
- `apps/lang`

### `apps/shared/`

Contem componentes compartilhados entre dominios quando eles nao pertencem claramente a um app especifico.

Hoje abriga principalmente:

- repositories compartilhados
- services compartilhados
- componentes de planilha reutilizaveis

Regra pratica:

`shared` so deve receber algo que realmente seja transversal. Se a regra pertence a um dominio, ela deve voltar para o app do dominio.

### `integrations/`

Contem adapters e clientes de infraestrutura externa.

Exemplos:

- `integrations/totvs/client.py`
- `integrations/ad/executor.py`
- `integrations/lmstudio/client.py`

Esses arquivos devem ter pouca ou nenhuma regra de negocio.

### `scripts/`

Automacao operacional fora do ciclo normal do Django web:

- `scripts/server/`: subir web, homolog e utilitarios de servidor
- `scripts/windows/`: painel desktop e suporte local no Windows
- `scripts/manual/`: comandos pontuais de manutencao

### `docs/`

Documentacao estavel do sistema.

Arquivos mais importantes:

- `docs/ARQUITETURA_SISTEMA.md`
- `docs/ARQUITETURA_LANG.md`
- `docs/ESTRUTURA_PROJETO.md`
- `docs/planning/PROCESSO_APLICACAO.md`

## Convencoes Arquiteturais

### Dentro de um app

O desenho esperado e:

```text
views / urls / admin / commands / tasks
        ↓
services
        ↓
repositories
        ↓
models
```

### Integracoes externas

Sempre que possivel:

```text
service do dominio
        ↓
adapter ou client em integrations/
```

### Novos modulos

- dominio novo: `apps/<dominio>/`
- integracao nova: `integrations/<servico>/`
- parser/adapter compartilhado: `apps/shared/`
- script operacional: `scripts/server/` ou `scripts/manual/`

## Direcao Atual do Projeto

As ultimas mudancas importantes caminham para:

- services menores e mais composiveis
- components reutilizaveis para planilha
- injecao de dependencias em servicos criticos
- documentacao clara para onboarding
