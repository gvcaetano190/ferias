# Document Word Tools

Projeto modular para plugar tools de leitura, criacao e edicao de documentos Word em um backend com agente de IA.

Foi pensado para o projeto `ferias`, mas fica isolado em `src/document_word_tools` para voce copiar como modulo, instalar como pacote local ou importar direto pelo backend.

## O que vem pronto

- Leitura de `.docx` como texto simples.
- Conversao de `.docx` e `.pdf` para Markdown/texto para uso por LLM.
- Edicao de `.docx` por substituicao de textos/placeholders.
- Geracao de `.docx` a partir de template com `docxtpl`, com fallback por substituicao simples.
- Geracao de comodato em `.pdf` preservando o PDF original e alterando somente o bloco de ativos.
- Criacao e validacao de termo em uma unica tool com `gerar_termo_comodato`.
- Normalizacao de ativo informado em texto livre para campos estruturados.
- Listagem dos templates DOCX/PDF disponiveis.
- Logs/auditoria JSONL com `request_id`, status e tempo de execucao.
- Registro unico de tools para o agente chamar por JSON.
- Template Word de comodato de equipamentos baseado no PDF de modelo.
- Validacao de caminhos para restringir arquivos a pastas seguras.

## Estrutura

```text
.
├── src/document_word_tools/
│   ├── config.py
│   ├── converter.py
│   ├── editor.py
│   ├── audit.py
│   ├── asset_normalizer.py
│   ├── comodato_validator.py
│   ├── reader.py
│   ├── schemas.py
│   ├── templates.py
│   ├── templating.py
│   ├── tools.py
│   └── validators.py
├── prompts/document_agent_system.txt
├── templates_pdf/comodato_equipamentos_modelo.pdf
├── examples/run_document_tool.py
├── tests/
├── uploads/
├── saida/
├── logs/
├── pyproject.toml
└── requirements.txt
```

## Instalacao

```bash
pip install -e .
pip install -r requirements.txt
```

Dependencias leves:

```bash
pip install python-docx docxtpl markitdown pypdf pymupdf
```

`docling` e `mammoth` sao opcionais para pipelines mais avancados.

O fluxo principal de comodato usa `pymupdf` para editar somente o bloco de ativos diretamente no PDF original.

LibreOffice so e necessario para fluxos antigos que convertam DOCX em PDF:

```bash
# macOS
brew install --cask libreoffice

# Ubuntu/Debian
sudo apt-get install libreoffice
```

## Exemplo rapido

```python
from document_word_tools import executar_tool_documento

resultado = executar_tool_documento(
    "gerar_termo_comodato",
    {
        "nome_colaborador": "Sidnaldo Bandeira Corte",
        "ativos": [
            {
                "modelo": "Notebook Vostro 14-3468",
                "hostname": "PRINTI500",
                "st": "JKN39T2",
                "acessorios": "Cabo de Energia AC + Cabo HDMI"
            }
        ],
    },
)

print(resultado)
```

## Integracao com o agente

Use o prompt em `prompts/document_agent_system.txt` para orientar o modelo a devolver JSON no formato:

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

No backend, valide o JSON e execute:

```python
from document_word_tools import executar_tool_documento

resposta = executar_tool_documento(payload["tool"], payload["args"])
```

## Tools disponiveis

Tools genericas:

- `ler_documento`
- `escrever_documento`
- `criar_documento`

Tool de negocio:

- `criar_termo_comodato`
- `gerar_termo_comodato`
- `validar_termo_comodato`

Tools auxiliares:

- `normalizar_ativo`
- `listar_templates`

## Como executar

Rodar os testes:

```bash
pip install -e ".[dev]"
pytest -q
```

Listar as tools:

```bash
PYTHONPATH=src python examples/run_document_tool.py --list
```

Listar templates:

```bash
PYTHONPATH=src python examples/run_document_tool.py listar_templates '{}'
```

Normalizar um ativo em texto livre:

```bash
PYTHONPATH=src python examples/run_document_tool.py normalizar_ativo '{"texto":"Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado"}'
```

Rodar o modo interativo, com perguntas no terminal:

```bash
PYTHONPATH=src python examples/comodato_interativo.py
```

Criar documento com IA local do LM Studio em modo rapido, sem thinking:

```bash
PYTHONPATH=src python examples/testar_ia_local.py
```

Ou passando uma mensagem:

```bash
PYTHONPATH=src python examples/testar_ia_local.py "Crie o termo do Gabriel para Notebook Dell G15 PRINTI123 ST1213GG com Carregador"
```

Esse comando interpreta a mensagem com a IA, chama as tools, gera o PDF em `saida/` e valida o documento antes de finalizar.

No final, ele tambem mostra:

- documento criado;
- status da validacao;
- sequencia de tools chamadas;
- tempo de resposta da IA;
- tokens por segundo da resposta;
- tokens por segundo total.

## Logs e auditoria

Toda chamada de tool gera um registro JSONL em:

```text
logs/document_tools-YYYY-MM-DD.jsonl
```

Cada linha inclui:

- `request_id`
- `tool`
- `status`
- `duration_ms`
- argumentos resumidos
- resultado resumido
- erro, quando falhar

Para o fluxo de mercado, prefira a tool:

```text
gerar_termo_comodato
```

Ela cria o PDF e ja valida em uma unica chamada.

Gerar comodato em PDF diretamente pela tool principal:

```bash
PYTHONPATH=src python examples/run_document_tool.py gerar_termo_comodato '{"nome_colaborador":"Joao Victor Fonseca Rocha Santos","ativos":[{"modelo":"Notebook Vostro 14-3468","hostname":"PRINTI758","st":"ST123456","acessorios":"Carregador"}]}'
```

O arquivo final sera salvo como:

```text
saida/Comodato de Equipamentos - Joao Victor Fonseca Rocha Santos - PRINTI758.pdf
```

Esse fluxo usa `templates_pdf/comodato_equipamentos_modelo.pdf` e preserva o restante do PDF.

Veja a documentacao completa em `DOCUMENTACAO.md`.

## Seguranca

Por padrao, os caminhos aceitos ficam restritos a:

- `uploads/`
- `saida/`
- `templates_docx/`
- `templates_pdf/`

Edicoes sempre devem salvar em novo arquivo. O modulo rejeita sobrescrita do arquivo de entrada na tool de substituicao.
