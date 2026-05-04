# Integração Kanbanize (Businessmap)

Este projeto possui um app Django integrado (`apps.kanbanize`) para comunicação direta com a API V2 do Kanbanize/Businessmap.

## Configuração

A configuração das credenciais do Kanbanize não é feita por `.env` ou chaves expostas no código, mas sim utilizando a tabela `OperationalSettings` (Configurações Operacionais) pelo painel de Admin do Django.

1. Acesse o painel Admin em `/admin`
2. Vá em **Core > Configurações operacionais**
3. Preencha os campos:
   - **Kanbanize base url**: `https://SUA_EMPRESA.kanbanize.com`
   - **Kanbanize api key**: `sua_chave_de_api_aqui`

## Scripts Utilitários

Dois scripts de conveniência foram disponibilizados na pasta `scripts/`. Eles devem ser rodados no ambiente virtual ativado:

### Descobrir Estrutura de um Board

Usado para ver a lista de IDs de Workflows, Colunas e Lanes de um determinado Board.

```bash
python scripts/descobrir_estrutura_board.py --board-id 123
```

### Mover Card

Script focado em movimentar cards dentro de um board. Aceita `--card-id` exato ou `--search` para pesquisar no título.

```bash
# Mover passando ID exato do card
python scripts/mover_card_desligamento.py \
  --board-id 123 \
  --card-id 73931 \
  --workflow "Desligamento" \
  --column "Done" \
  --yes

# Mover passando termo de busca (ele procura no título)
python scripts/mover_card_desligamento.py \
  --board-id 123 \
  --search "PRINT715" \
  --workflow "Desligamento" \
  --column "Done"
```

## Testes Unitários

Para garantir a qualidade, os testes unitários do client (`KanbanizeAPI`) não batem na API real.
Execute os testes usando pytest:

```bash
pytest apps/kanbanize/tests/
```
