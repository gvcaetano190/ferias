# O Que Ainda Falta Arrumar

Este arquivo registra os pontos que ainda precisam ser resolvidos no projeto.

A ideia aqui nao e listar sonhos ou ideias futuras. E deixar claro o que ainda esta pendente de ajuste para o sistema ficar mais consistente, mais modular e mais facil de manter.

## 1. Regras antigas do `apps/block` ainda precisam ser fechadas

Hoje a arquitetura do `block` esta melhor desacoplada, mas ainda existem cenarios antigos de regra de negocio que precisam ser estabilizados.

Pontos que ainda merecem ajuste:

- sincronizacao de status `NP` e `NB` entre planilha, banco local e check operacional
- consistencia da pre-lista depois que o check operacional ja sincronizou o status real
- comportamento de VPN quando o usuario esta ou nao esta no grupo real
- regra de notificacao de divergencia versus notificacao de status final
- consolidacao do comportamento esperado entre `preview`, `check operacional` e `execucao final`

Sinais concretos:

- alguns testes antigos de [apps/block/tests/test_block_business_rules.py](/Users/gabriel.caetano/Documents/ferias/apps/block/tests/test_block_business_rules.py) ainda falham nesse grupo de cenarios
- isso nao indica quebra da nova arquitetura; indica regra de negocio antiga ainda sensivel

## 2. O `apps/lang` ainda tem wrappers legados na raiz

O modulo `lang` ja foi reorganizado e hoje os pacotes oficiais sao:

- `apps.lang.graph`
- `apps.lang.memory`
- `apps.lang.rag`
- `apps.lang.routing`

Mas ainda existem wrappers na raiz por compatibilidade:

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

O que falta:

- remover aos poucos dependencias externas nesses wrappers
- manter esses arquivos pequenos e sem regra propria
- no momento certo, eliminar os wrappers que nao forem mais usados

## 3. Ainda faltam portas/interfaces em outras integracoes

Ja foi iniciado o desacoplamento em pontos importantes, especialmente no `block`.

Ainda falta levar essa mesma ideia para outras partes:

- notificacoes em fluxos fora do `block` e `sync`
- writeback e leitura de planilha em pontos laterais
- TOTVS em fluxos secundarios
- AD em outros casos de uso operacionais

Objetivo:

- fazer a regra de negocio depender de contratos pequenos
- deixar adapters concretos responsaveis pela implementacao externa

## 4. Alguns services continuam grandes demais

Mesmo depois da melhora estrutural, ainda existem services que concentram responsabilidades demais.

Principais candidatos:

- [apps/block/business_service.py](/Users/gabriel.caetano/Documents/ferias/apps/block/business_service.py)
- [apps/shared/services/sync.py](/Users/gabriel.caetano/Documents/ferias/apps/shared/services/sync.py)
- partes de [apps/lang/services.py](/Users/gabriel.caetano/Documents/ferias/apps/lang/services.py)

O que falta:

- quebrar por caso de uso
- separar melhor orquestracao, decisao e adaptacao externa
- deixar testes mais focados por fluxo

## 5. O `apps/shared` ainda precisa de fronteira melhor

Hoje o `shared` esta util, mas ainda corre o risco de virar uma pasta onde tudo cabe.

O que falta:

- separar melhor contratos, utilitarios, integracoes compartilhadas e casos de uso transversais
- evitar colocar regra de dominio ali so porque ela serve para mais de um app

## 6. A documentacao ainda precisa acompanhar as regras finais do `block`

A documentacao estrutural ja melhorou bastante, mas a parte operacional do `block` ainda precisa refletir melhor o comportamento final esperado.

Principalmente:

- quando o sistema deve sincronizar status sem executar fila final
- quando deve ignorar
- quando deve notificar
- como `NP`, `NB`, `LIBERADO` e `BLOQUEADO` devem se comportar em cada etapa

## 7. Falta fechar uma bateria de validacao final mais ampla

Hoje temos boa validacao localizada, mas ainda falta uma rodada de garantia mais ampla para deixar o projeto realmente redondo.

O ideal e fechar:

- testes do `block` 100% verdes
- testes de sync com API e fallback legado
- testes de integracao de notificacao
- testes de boundary arquitetural em outros modulos alem do `lang`

## Prioridade recomendada

Se eu fosse seguir daqui, eu faria nesta ordem:

1. fechar as regras antigas do `apps/block`
2. estabilizar `NP/NB/VPN/notificacoes` no fluxo operacional
3. extrair mais portas/interfaces nas integracoes restantes
4. quebrar services grandes em casos de uso menores
5. reduzir wrappers finais do `apps/lang`

## Resumo curto

Hoje o projeto ja esta bem melhor estruturado do que antes.

O que falta agora nao e mais “organizar pasta”.

O que falta e:

- fechar regras antigas sensiveis
- terminar o desacoplamento das integracoes
- reduzir complexidade dos services grandes
- deixar a documentacao espelhando exatamente o comportamento real
