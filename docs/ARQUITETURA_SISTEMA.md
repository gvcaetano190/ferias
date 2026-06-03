# Arquitetura do Sistema

Este documento explica o projeto de forma direta para quem esta chegando agora.

## Objetivo

O sistema existe para transformar uma planilha de ferias em uma operacao auditavel:

1. ler a fonte de origem
2. gravar uma fotografia operacional no banco
3. decidir quem deve ser bloqueado ou desbloqueado
4. validar essa decisao no mundo real
5. executar as acoes e registrar tudo

## Estilo Arquitetural

O projeto usa uma arquitetura modular por dominio com camadas pragmaticas.

```text
Entradas
- views Django
- comandos manage.py
- tasks
- app Lang / WhatsApp

Casos de uso
- services

Persistencia
- repositories
- models Django

Infra externa
- integrations
- adapters de Google Sheets, TOTVS, AD, notificacoes
```

Nao e Clean Architecture canonica porque a regra de negocio ainda conhece algumas implementacoes concretas. Mesmo assim, o projeto esta organizado para crescer sem virar um monolito confuso.

## Modulos

### `apps/sync`

Responsavel por importar a planilha para o banco local.

Hoje a sincronizacao foi modularizada em tres partes:

- `SpreadsheetSyncService`: orquestra o caso de uso
- `SpreadsheetParser`: entende linhas, colunas e datas
- `GoogleSheetsApiSource` / `XlsxExportSource`: adapters de leitura

Arquivos principais:

- [apps/shared/services/sync.py](/Users/gabriel.caetano/Documents/ferias/apps/shared/services/sync.py)
- [apps/shared/spreadsheet/parser.py](/Users/gabriel.caetano/Documents/ferias/apps/shared/spreadsheet/parser.py)
- [apps/shared/spreadsheet/sources.py](/Users/gabriel.caetano/Documents/ferias/apps/shared/spreadsheet/sources.py)

### `apps/block`

Responsavel pelo ciclo operacional de bloqueio:

- preview
- verificacao operacional
- execucao final
- historico

Arquivos principais:

- [apps/block/preview_service.py](/Users/gabriel.caetano/Documents/ferias/apps/block/preview_service.py)
- [apps/block/business_service.py](/Users/gabriel.caetano/Documents/ferias/apps/block/business_service.py)
- [apps/block/repositories.py](/Users/gabriel.caetano/Documents/ferias/apps/block/repositories.py)

### `apps/totvs`

Responsavel por credenciais, configuracao e casos de uso do TOTVS.

O cliente HTTP puro fica separado em:

- [integrations/totvs/client.py](/Users/gabriel.caetano/Documents/ferias/integrations/totvs/client.py)

O service de aplicacao fica em:

- [apps/totvs/services.py](/Users/gabriel.caetano/Documents/ferias/apps/totvs/services.py)

### `apps/lang`

Responsavel por linguagem natural, roteamento de tools e operacao conversacional.

Ele deve orquestrar os dominios, nao substituir a regra de negocio deles.

### `apps/notifications`

Responsavel por enviar notificacoes e guardar auditoria de divergencias.

## Fronteiras de Dependencia

As dependencias esperadas devem seguir esta direcao:

```text
views / tasks / commands
        ↓
services
        ↓
repositories + integrations
```

Boas praticas do projeto:

- client HTTP sem regra de negocio em `integrations/`
- regras operacionais em `services`
- leitura e escrita de banco centralizadas em `repositories` quando viavel
- contratos compartilhados pequenos em `apps/shared/contracts.py`
- contratos especificos de dominio perto do dominio, como `apps/block/contracts.py`

## Onde o Projeto Ainda Pode Evoluir

Os proximos passos arquiteturais mais importantes sao:

1. terminar a remocao dos ultimos wrappers legados do `apps/lang`
2. extrair mais portas/interfaces para dependencias criticas
3. quebrar services muito grandes em casos de uso menores
4. limitar melhor o papel de `apps/shared`

## Regra de Ouro

Sempre que um modulo novo nascer, a pergunta deve ser:

`isso e dominio, caso de uso, persistencia ou integracao externa?`

Se essa resposta estiver clara, o projeto continua escalavel.
