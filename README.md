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
