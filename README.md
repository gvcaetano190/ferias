# Controle de Ferias

Sistema Django para operar o ciclo de ferias da empresa com foco em:

- sincronizar a planilha de origem
- manter uma base operacional local confiavel
- prever bloqueios e desbloqueios
- validar o estado real no AD e no TOTVS
- executar a fila final com trilha de auditoria
- expor a operacao via dashboard web, automacoes e app de linguagem natural

## Visao Rapida

```text
Google Sheets / XLSX fallback
        ↓
Sincronizacao para banco local
        ↓
Preview operacional do Block
        ↓
Check real no AD e TOTVS
        ↓
Fila final de execucao
        ↓
Writeback / notificacoes / historico
```

O projeto usa uma arquitetura modular por dominio. Nao e Clean Architecture pura, mas segue um desenho pragmatico com:

- `views` e comandos como camada de entrada
- `services` como camada de caso de uso
- `repositories` para acesso ao banco
- `integrations` para APIs e automacoes externas
- `apps/<dominio>` para agrupar regra de negocio

## Modulos Principais

- `apps/sync`: sincronizacao da planilha para o banco
- `apps/block`: preview, verificacao operacional e execucao de bloqueios
- `apps/totvs`: integracao com a API do TOTVS
- `apps/people`: modelos operacionais de colaborador, ferias e acessos
- `apps/notifications`: notificacoes e auditoria de divergencias
- `apps/dashboard`: dashboard web principal
- `apps/lang`: agente conversacional e orquestracao de tools
- `integrations/ad`: integracao com Active Directory
- `integrations/totvs`: cliente HTTP puro do TOTVS

## Como Subir

### 1. Ambiente virtual

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Variaveis de ambiente

Use `.env.example` como referencia. Os principais pontos sao:

- banco Django
- credencial Google Sheets
- URL da planilha
- credenciais auxiliares de integracoes

### 3. Rodar o sistema

Servidor web:

```bash
.venv/bin/python scripts/server/run_server.py
```

Web + scheduler:

```bash
./scripts/server/start_server.sh
```

Homolog sem tasks:

```bash
./scripts/server/start_homolog_web.sh
```

## Fluxos Operacionais

### Sincronizar planilha

```bash
.venv/bin/python manage.py run_spreadsheet_sync --force
```

Hoje a fonte principal de leitura e a Google Sheets API. Se ela falhar, o sistema ainda pode usar export `.xlsx` como fallback.

### Rodar check operacional

```bash
.venv/bin/python manage.py shell
```

No shell:

```python
from apps.block.services import BlockService
BlockService().processar_verificacao_operacional_block()
```

### Executar fila final

```python
from apps.block.services import BlockService
BlockService().processar_verificacao_block(require_operational_queue=True)
```

## Documentacao Recomendada

- [Visao de Arquitetura](/Users/gabriel.caetano/Documents/ferias/docs/ARQUITETURA_SISTEMA.md)
- [Estrutura do Projeto](/Users/gabriel.caetano/Documents/ferias/docs/ESTRUTURA_PROJETO.md)
- [Fluxo de Negocio](/Users/gabriel.caetano/Documents/ferias/docs/planning/PROCESSO_APLICACAO.md)
- [Arquitetura do App Lang](/Users/gabriel.caetano/Documents/ferias/docs/ARQUITETURA_LANG.md)

## Direcao Arquitetural Atual

As ultimas evolucoes do projeto seguem esta linha:

- mover regras pesadas para componentes pequenos e composiveis
- deixar `services` como orquestradores de caso de uso
- manter integracoes externas atras de adapters claros
- reduzir acoplamento por injecao de dependencias onde fizer sentido
- documentar o sistema para onboarding de quem nao participou da construcao

No `apps/lang`, os pacotes `graph/`, `memory/`, `rag/` e `routing/` sao a superficie oficial. Os arquivos antigos na raiz do app existem apenas por compatibilidade.

Nos fluxos criticos, a regra de negocio agora deve preferir contratos pequenos em vez de depender direto de integracoes concretas. Hoje isso ja aparece, por exemplo, em `apps/shared/contracts.py` e `apps/block/contracts.py`.

## Observacao Importante

Este repositorio contem artefatos operacionais e historicos locais em `data/`, `logs/` e algumas pastas de integracao. Para distribuicao externa, vale considerar uma futura limpeza entre codigo-fonte e dados de runtime.
