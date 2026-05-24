# Como plugar no projeto `ferias`

Como a branch remota `feature/lang-whatsapp-fix` nao ficou acessivel por credencial local, este modulo foi criado de forma independente. Para integrar:

## Opcao 1: copiar o pacote

Copie para o projeto:

```text
src/document_word_tools/
prompts/document_agent_system.txt
templates_docx/comodato_equipamentos.docx
templates_pdf/comodato_equipamentos_modelo.pdf
requirements.txt
```

Depois instale as dependencias no ambiente do backend:

```bash
pip install python-docx docxtpl markitdown pypdf pymupdf
```

O comodato final em PDF e gerado com `pymupdf`, editando somente o bloco de ativos no PDF modelo. LibreOffice fica apenas para fluxos antigos de conversao DOCX -> PDF.

## Opcao 2: instalar como pacote local

Dentro deste projeto:

```bash
pip install -e .
```

No projeto `ferias`, aponte para este diretorio como dependencia local ou copie a pasta `src/document_word_tools`.

## Contrato de chamada

Quando o LLM decidir chamar uma tool, ele deve retornar JSON:

```json
{
  "tool": "gerar_termo_comodato",
  "args": {
    "nome_colaborador": "Joao Victor Fonseca Rocha Santos",
    "ativos": [
      {
        "modelo": "Notebook Vostro 14-3468",
        "hostname": "PRINTI758",
        "st": "ST123456"
      }
    ]
  }
}
```

O backend executa:

```python
from document_word_tools import executar_tool_documento

resultado = executar_tool_documento(payload["tool"], payload["args"])
```

`gerar_termo_comodato` ja cria e valida o PDF. Antes de enviar, confira:

```python
if not resultado["valido"]:
    raise RuntimeError(resultado["validacao"])
```

## Quando o usuario mandar o ativo em texto livre

Se a mensagem vier assim:

```text
Crie o termo do Gabriel Vinicius Caetano para Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado
```

voce pode chamar primeiro `normalizar_ativo`:

```python
normalizado = executar_tool_documento("normalizar_ativo", {
    "texto": "Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado"
})

if normalizado["faltando"]:
    # pergunte somente os campos que faltaram
    print(normalizado["faltando"])
else:
    resultado = executar_tool_documento("gerar_termo_comodato", {
        "nome_colaborador": "Gabriel Vinicius Caetano",
        "ativos": [normalizado["ativo"]],
    })
```

## Listar modelos disponiveis

Para descobrir os templates disponiveis no backend:

```python
templates = executar_tool_documento("listar_templates", {})
```

Essa tool retorna os arquivos encontrados em `templates_pdf/` e `templates_docx/`.

## Endpoint sugerido

```python
from document_word_tools import executar_tool_documento


def executar_document_tool(payload: dict) -> dict:
    tool = payload["tool"]
    args = payload.get("args", {})
    return executar_tool_documento(tool, args)
```

## Chamada para IA local sem thinking

Para LM Studio/Qwen, use temperatura baixa, JSON puro e desligue o thinking no payload. Tambem vale anexar `/no_think` na mensagem do usuario.

```python
payload = {
    "model": "qwen/qwen3.5-9b",
    "temperature": 0,
    "max_tokens": 500,
    "enable_thinking": False,
    "chat_template_kwargs": {
        "enable_thinking": False
    },
    "reasoning": {
        "effort": "none"
    },
    "messages": [
        {
            "role": "system",
            "content": open("prompts/document_agent_system.txt", encoding="utf-8").read()
        },
        {
            "role": "user",
            "content": "Crie o termo do Gabriel para Notebook Dell G15 PRINTI123 ST1213GG com Carregador /no_think"
        }
    ]
}
```

Exemplo pronto neste projeto:

```bash
PYTHONPATH=src python examples/testar_ia_local.py
```

## Pastas esperadas

Crie estas pastas na raiz do backend:

```text
uploads/
saida/
templates_docx/
templates_pdf/
logs/
```

Por seguranca, as tools recusam arquivos fora dessas pastas.

## Logs e auditoria

Toda tool retorna metadados de execucao:

```json
{
  "request_id": "...",
  "tool": "gerar_termo_comodato",
  "duration_ms": 56.28,
  "audit_log": "logs/document_tools-2026-05-16.jsonl"
}
```

Cada chamada tambem grava uma linha JSONL no arquivo de auditoria em `logs/`, com argumentos resumidos, resultado resumido, status e erro quando houver falha.

## Dados do template de comodato

Campos aceitos por `templates_docx/comodato_equipamentos.docx`:

```text
comodante_nome
comodante_endereco
comodante_cnpj
comodatario_nome
comodatario_rg
comodatario_cpf
comodatario_endereco
bloco_ativos
cidade
dia
mes
ano
```

Na pratica, voce nao precisa enviar `bloco_ativos`. A tool `criar_documento` com `tipo: "comodato_equipamentos"` monta esse campo a partir de `ativos`.

Formato de `ativos`:

```json
[
  {
    "modelo": "Notebook Vostro 14-3468",
    "hostname": "PRINTI758",
    "st": "ST123456",
    "acessorios": "Cabo de Energia AC + Cabo HDMI"
  }
]
```

`acessorios` e opcional. O nome final fica:

```text
Comodato de Equipamentos - {nome_colaborador_arquivo} - {hostname do primeiro ativo}.pdf
```

Veja um payload completo em `examples/comodato_sidnaldo_args.json`.
