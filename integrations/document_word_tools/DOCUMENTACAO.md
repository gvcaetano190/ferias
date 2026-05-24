# Document Tools - Como Funciona Hoje

Este modulo fornece 3 tools genericas para um agente de IA trabalhar com documentos Word/PDF:

1. `ler_documento`
2. `escrever_documento`
3. `criar_documento`

O fluxo principal atual e o comodato de equipamentos em PDF. Ele usa um PDF modelo sem dados de colaborador, altera somente o bloco do ativo e salva o arquivo final com o nome do colaborador e o hostname do primeiro ativo.

Para o fluxo de negocio do comodato, existem tambem tools especificas:

```text
criar_termo_comodato
gerar_termo_comodato
validar_termo_comodato
normalizar_ativo
listar_templates
```

`criar_termo_comodato` reaproveita `criar_documento` por baixo e fica disponivel para fluxos internos ou em duas etapas.

`gerar_termo_comodato` e a tool recomendada para producao: ela cria o PDF e valida o resultado em uma unica chamada.

`validar_termo_comodato` confere o PDF gerado antes de enviar para o usuario.

`normalizar_ativo` transforma uma frase livre do usuario em campos estruturados de ativo.

`listar_templates` lista os modelos DOCX/PDF disponiveis para o agente ou backend.

## Estrutura Importante

```text
src/document_word_tools/
  assets.py          # valida e formata ativos
  audit.py           # grava logs JSONL das chamadas de tools
  asset_normalizer.py # normaliza texto livre de ativo
  comodato_validator.py # valida PDF final do comodato
  templates.py       # lista templates disponiveis
  tools.py           # registry das 3 tools
  pdf_template.py    # edita o bloco de ativo no PDF modelo
  reader.py          # leitura de DOCX/PDF
  editor.py          # substituicao simples em DOCX
  templating.py      # criacao de DOCX por template

templates_pdf/
  comodato_equipamentos_modelo.pdf

templates_docx/
  comodato_equipamentos_modelo.docx

saida/
  PDFs/DOCXs gerados

logs/
  auditoria JSONL das tools
```

## Tool 1: `ler_documento`

Le um `.docx` ou `.pdf` e retorna texto/Markdown.

### Quando Usar

Use quando a IA precisa entender, resumir, conferir ou extrair informacoes de um documento.

Exemplos:

```text
Leia esse termo e veja se fala de devolucao.
Extraia os ativos desse PDF.
Resuma esse documento.
Confira se existe clausula de ressarcimento.
```

### O Que Ela Faz Por Dentro

Para `.docx`:

- Se `modo` for `"texto"`, le paragrafos, tabelas, cabecalhos e rodapes com `python-docx`.
- Se `modo` for omitido ou `"markdown"`, tenta converter com `markitdown`.
- Se `markitdown` nao estiver disponivel, volta para leitura simples e organiza o texto.

Para `.pdf`:

- Tenta converter com `docling`, se instalado.
- Se `docling` nao estiver disponivel, extrai texto com `pypdf`.

O objetivo e entregar conteudo em texto/Markdown para o LLM analisar, sem pedir que o modelo leia o arquivo binario diretamente.

Payload:

```json
{
  "caminho": "saida/arquivo.pdf"
}
```

Opcional para DOCX:

```json
{
  "caminho": "uploads/documento.docx",
  "modo": "texto"
}
```

Retorno:

```json
{
  "status": "ok",
  "tipo": "markdown",
  "conteudo": "..."
}
```

Exemplo de chamada:

```python
resultado = executar_tool_documento("ler_documento", {
    "caminho": "saida/Comodato de Equipamentos - Gabriel - PRINTI123.pdf"
})

print(resultado["conteudo"])
```

## Tool 2: `escrever_documento`

Edita um `.docx` existente por substituicao de texto e salva outro `.docx`.

### Quando Usar

Use quando ja existe um Word e voce quer trocar campos conhecidos.

Exemplos:

```text
Troque {{ nome }} por Gabriel.
Substitua o hostname PRINTI123 por PRINTI456.
Preencha os placeholders de um modelo DOCX.
```

### O Que Ela Faz Por Dentro

- Abre o `.docx` com `python-docx`.
- Procura os textos em paragrafos, tabelas, cabecalho e rodape.
- Substitui os valores informados em `substituicoes`.
- Salva sempre em um novo arquivo.
- Bloqueia sobrescrever o arquivo original.

Ela e uma tool de escrita simples. Para documentos juridicos sensiveis em PDF, como o comodato, prefira `gerar_termo_comodato`, porque ela cria, valida e audita o PDF final alterando apenas a area permitida do modelo.

Payload:

```json
{
  "arquivo_entrada": "uploads/modelo.docx",
  "arquivo_saida": "saida/modelo_editado.docx",
  "substituicoes": {
    "{{ nome }}": "Gabriel"
  }
}
```

Observacao: esta tool nao sobrescreve o arquivo original.

Retorno:

```json
{
  "status": "ok",
  "arquivo_saida": "saida/modelo_editado.docx"
}
```

## Tool 3: `criar_documento`

Cria documentos. Hoje suporta:

- `tipo: "comodato_equipamentos"`: gera PDF final do comodato.
- `tipo: "word_template"`: gera DOCX a partir de template Word.

### Quando Usar

Use quando a IA precisa gerar um documento novo a partir de um modelo.

Exemplos:

```text
Crie um comodato de equipamentos.
Gere um DOCX a partir desse template.
Crie um documento padronizado com esses dados.
```

### O Que Ela Faz Por Dentro

Quando `tipo` e `"comodato_equipamentos"`:

- Valida `nome_colaborador_arquivo`.
- Valida a lista de ativos.
- Monta o bloco no formato juridico esperado:

```text
Ativo: {modelo} - {hostname} - Service Tag: {st} + {acessorios}
```

- Abre `templates_pdf/comodato_equipamentos_modelo.pdf`.
- Localiza automaticamente o bloco antigo que comeca por `Ativo:`.
- Apaga somente esse bloco.
- Escreve o novo bloco na mesma regiao.
- Remove paginas em branco.
- Salva o PDF final em `saida/`.

Quando `tipo` e `"word_template"`:

- Abre um `.docx` template.
- Renderiza os dados com `docxtpl`.
- Salva um novo `.docx`.

### Criar Comodato De Equipamentos

Payload:

```json
{
  "tipo": "comodato_equipamentos",
  "dados": {
    "nome_colaborador_arquivo": "Joao Victor Fonseca Rocha Santos"
  },
  "ativos": [
    {
      "modelo": "Notebook Vostro 14-3468",
      "hostname": "PRINTI500",
      "st": "JKN39T2",
      "acessorios": "Carregador"
    }
  ]
}
```

O bloco gerado fica assim:

```text
Ativo: Notebook Vostro 14-3468 - PRINTI500 - Service Tag: JKN39T2 + Carregador
```

O arquivo final fica assim:

```text
saida/Comodato de Equipamentos - Joao Victor Fonseca Rocha Santos - PRINTI500.pdf
```

### Regras Do Comodato

- O formato final e sempre PDF.
- O PDF modelo usado e `templates_pdf/comodato_equipamentos_modelo.pdf`.
- O modelo nao tem nome, RG, CPF nem endereco do colaborador preenchidos.
- A tool altera somente o bloco do ativo.
- A tool remove paginas em branco ao salvar.
- O nome do colaborador e usado somente no nome do arquivo.
- O nome do arquivo usa o hostname do primeiro ativo.

### Mais De Um Ativo

Payload:

```json
{
  "tipo": "comodato_equipamentos",
  "dados": {
    "nome_colaborador_arquivo": "Gabriel Vinicius Caetano"
  },
  "ativos": [
    {
      "modelo": "Notebook Dell G15",
      "hostname": "PRINTI123",
      "st": "ST1213GG",
      "acessorios": "Kit Mouse e Teclado"
    },
    {
      "modelo": "Monitor Dell 24",
      "hostname": "PRINTI124",
      "st": "MON123456",
      "acessorios": "Cabo HDMI"
    }
  ]
}
```

O bloco usa `+` entre ativos.

## Como Rodar Interativo

```bash
cd "/Users/gabriel/Documents/New project"
source .venv/bin/activate
python examples/comodato_interativo.py
```

O terminal pergunta:

```text
Nome do colaborador para o nome do arquivo
Modelo do ativo
Hostname do ativo
Qual e o ST / Service Tag
Acessorios, se tiver
Tem mais algum ativo?
```

## Como Chamar Pelo Backend

Instale no ambiente do outro projeto:

```bash
pip install -e "/Users/gabriel/Documents/New project"
```

Ou copie a pasta `src/document_word_tools` para o backend.

Codigo:

```python
from document_word_tools import executar_tool_documento

payload = {
    "tipo": "comodato_equipamentos",
    "dados": {
        "nome_colaborador_arquivo": "Joao Victor Fonseca Rocha Santos"
    },
    "ativos": [
        {
            "modelo": "Notebook Vostro 14-3468",
            "hostname": "PRINTI500",
            "st": "JKN39T2",
            "acessorios": "Carregador"
        }
    ]
}

resultado = executar_tool_documento("criar_documento", payload)
print(resultado["arquivo_saida"])
```

## Tool De Negocio Recomendada: `gerar_termo_comodato`

Use esta tool em producao quando o usuario pedir um termo/comodato de equipamentos.

Ela cria o PDF e valida o arquivo final na mesma chamada. Assim a IA toma menos decisoes e o backend recebe um retorno pronto para enviar ou bloquear.

Payload:

```json
{
  "nome_colaborador": "Gabriel",
  "ativos": [
    {
      "modelo": "Notebook Dell G15",
      "hostname": "PRINTI123",
      "st": "ST1213GG",
      "acessorios": "Carregador + Kit Mouse e Teclado"
    }
  ]
}
```

Retorno:

```json
{
  "status": "ok",
  "arquivo_saida": "saida/Comodato de Equipamentos - Gabriel - PRINTI123.pdf",
  "formato": "pdf",
  "valido": true,
  "validacao": {
    "status": "ok",
    "valido": true
  },
  "request_id": "...",
  "tool": "gerar_termo_comodato",
  "duration_ms": 56.28,
  "audit_log": "logs/document_tools-2026-05-16.jsonl"
}
```

## Tool De Negocio: `criar_termo_comodato`

Use esta tool quando voce precisar apenas criar o PDF sem fazer a validacao embutida. Para producao com IA, prefira `gerar_termo_comodato`.

### Quando Usar

Esta e a camada de criacao usada internamente pelo fluxo de comodato. A tool recomendada para o agente de IA e `gerar_termo_comodato`.

```text
Crie o termo do Gabriel Vinicius Caetano.
Gere um comodato para o notebook do Joao.
Faz o termo de equipamento para a Maria.
```

### O Que Ela Faz Por Dentro

Ela e uma camada de negocio em cima de `criar_documento`.

Em vez de obrigar o agente a montar:

```json
{
  "tipo": "comodato_equipamentos",
  "dados": {
    "nome_colaborador_arquivo": "..."
  }
}
```

o agente chama direto:

```json
{
  "nome_colaborador": "...",
  "ativos": []
}
```

Por baixo, ela chama a mesma logica de `criar_documento` com `tipo: "comodato_equipamentos"`.

### Dados Obrigatorios

Antes de chamar a tool, o agente deve coletar:

- nome do colaborador;
- modelo do ativo;
- hostname do ativo;
- ST / Service Tag.

Opcional:

- acessorios.

Payload:

```json
{
  "nome_colaborador": "Joao Victor Fonseca Rocha Santos",
  "ativos": [
    {
      "modelo": "Notebook Vostro 14-3468",
      "hostname": "PRINTI500",
      "st": "JKN39T2",
      "acessorios": "Carregador"
    }
  ]
}
```

Chamada:

```python
resultado = executar_tool_documento("criar_termo_comodato", payload)
```

Essa tool gera o mesmo PDF do `criar_documento` com `tipo: "comodato_equipamentos"`, mas evita que o agente precise conhecer detalhes internos como `tipo` e `dados.nome_colaborador_arquivo`.

## Tool De Negocio: `validar_termo_comodato`

Use esta tool depois de gerar um termo de comodato e antes de enviar o PDF ao usuario.

### Quando Usar

Quando voce usar `criar_termo_comodato` separadamente ou quiser validar novamente um PDF ja gerado.

Exemplo de fluxo recomendado:

```text
1. Usuario pede o termo.
2. IA coleta dados faltantes.
3. Backend chama validar_termo_comodato.
4. Se valido=true, envia o arquivo.
5. Se valido=false, trata o erro antes de enviar.
```

### O Que Ela Faz Por Dentro

- Abre o PDF com `pymupdf`.
- Confere se o PDF tem 2 paginas.
- Confere se nao existe pagina em branco.
- Confere se os campos do colaborador seguem em branco.
- Confere se existe bloco de ativo com `Ativo:` e `Service Tag:`.
- Se receber a lista de ativos, monta o bloco esperado e verifica se ele aparece no PDF.

Payload:

```json
{
  "arquivo": "saida/Comodato de Equipamentos - Gabriel Vinicius Caetano - PRINTI123.pdf",
  "ativos": [
    {
      "modelo": "Notebook Dell G15",
      "hostname": "PRINTI123",
      "st": "ST1213GG",
      "acessorios": "Kit Mouse e Teclado"
    }
  ]
}
```

Retorno:

```json
{
  "status": "ok",
  "valido": true,
  "paginas": 2,
  "paginas_em_branco": [],
  "checks": {
    "pdf_tem_2_paginas": true,
    "sem_paginas_em_branco": true,
    "campos_colaborador_em_branco": true,
    "possui_bloco_ativo": true,
    "bloco_ativo_esperado": true
  }
}
```

Chamada:

```python
resultado = executar_tool_documento("validar_termo_comodato", payload)
```

## Tool Auxiliar: `normalizar_ativo`

Use esta tool quando o usuario informar o ativo em texto livre, em vez de responder campo por campo.

### Quando Usar

Exemplos de mensagens que combinam com essa tool:

```text
Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado
Monitor Acer PRINTI999 ST: ABC12345 + Cabo HDMI
Ativo Notebook Vostro 14-3468 PRINTI500 Service Tag JKN39T2 com Carregador
```

### O Que Ela Faz Por Dentro

- Procura hostname no padrao `PRINTI...`.
- Procura ST/Service Tag por rotulos como `ST`, `Service Tag` ou `Tag`.
- Separa acessorios quando encontra marcadores como `com`, `c/` ou `+`.
- Remove palavras de controle como `ativo`, `modelo`, `hostname`, `st` e `service tag`.
- Retorna quais campos ainda faltam, se nao conseguir identificar tudo.

Payload:

```json
{
  "texto": "Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado"
}
```

Retorno:

```json
{
  "status": "ok",
  "ativo": {
    "modelo": "Notebook Dell G15",
    "hostname": "PRINTI123",
    "st": "ST1213GG",
    "acessorios": "Kit Mouse e Teclado"
  },
  "faltando": [],
  "texto_original": "Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado"
}
```

Se faltar algo:

```json
{
  "status": "incompleto",
  "ativo": {
    "modelo": "Notebook Dell G15",
    "hostname": "PRINTI123",
    "st": "",
    "acessorios": ""
  },
  "faltando": ["st"]
}
```

Fluxo recomendado para IA:

```text
1. Usuario informa ativo em uma frase.
2. IA chama normalizar_ativo.
3. IA pergunta somente os campos listados em faltando.
4. IA junta os dados finais e chama gerar_termo_comodato.
```

Chamada:

```python
resultado = executar_tool_documento("normalizar_ativo", {
    "texto": "Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado"
})
```

## Tool Auxiliar: `listar_templates`

Use esta tool quando a IA ou o backend precisa saber quais modelos existem no projeto antes de criar um documento.

### Quando Usar

Exemplos:

```text
Quais modelos de documento existem?
Qual template posso usar para comodato?
Liste os modelos disponiveis antes de criar o documento.
```

### O Que Ela Faz Por Dentro

- Lista arquivos `.pdf` em `templates_pdf/`.
- Lista arquivos `.docx` em `templates_docx/`.
- Retorna nome, caminho absoluto e tipo de cada template.

Payload:

```json
{}
```

Retorno:

```json
{
  "status": "ok",
  "templates": {
    "pdf": [
      {
        "nome": "comodato_equipamentos_modelo.pdf",
        "caminho": "/Users/gabriel/Documents/New project/templates_pdf/comodato_equipamentos_modelo.pdf",
        "tipo": "pdf"
      }
    ],
    "docx": [
      {
        "nome": "comodato_equipamentos_modelo.docx",
        "caminho": "/Users/gabriel/Documents/New project/templates_docx/comodato_equipamentos_modelo.docx",
        "tipo": "docx"
      }
    ]
  },
  "total": 2
}
```

Chamada:

```python
resultado = executar_tool_documento("listar_templates", {})
```

## Dependencias

```bash
pip install python-docx docxtpl markitdown pypdf pymupdf
```

`pymupdf` e a dependencia usada para editar o PDF mantendo o restante do documento intacto.

## Pastas Permitidas

Por seguranca, os arquivos devem ficar dentro de:

```text
uploads/
saida/
templates_docx/
templates_pdf/
```

## Prompt Do Agente

Use o arquivo:

```text
prompts/document_agent_system.txt
```

Ele orienta o LLM a preferir `gerar_termo_comodato` para criar e validar termos em uma unica chamada, usando `normalizar_ativo` apenas quando a frase estiver ambigua ou incompleta.

## Logs E Auditoria

Toda chamada feita por `executar_tool_documento` gera um log JSONL em:

```text
logs/document_tools-YYYY-MM-DD.jsonl
```

Cada evento registra:

- `event_id`
- `timestamp`
- `request_id`
- `tool`
- `status`
- `duration_ms`
- argumentos resumidos
- resultado resumido
- erro, quando ocorrer

O retorno da tool tambem inclui:

```json
{
  "request_id": "...",
  "tool": "gerar_termo_comodato",
  "duration_ms": 56.28,
  "audit_log": "logs/document_tools-2026-05-16.jsonl"
}
```

Isso ajuda em suporte, rastreabilidade e auditoria de documentos gerados.

## Teste Com IA Local Sem Thinking

Para testar com LM Studio em `http://127.0.0.1:1234`, use:

```bash
PYTHONPATH=src python examples/testar_ia_local.py
```

O script usa:

- `temperature: 0`
- `max_tokens: 500`
- `enable_thinking: false`
- `chat_template_kwargs.enable_thinking: false`
- `reasoning.effort: none`
- `/no_think` no final das mensagens do usuario

Isso deixa o Qwen mais direto e evita respostas longas com raciocinio visivel.
