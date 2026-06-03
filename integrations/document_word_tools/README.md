# Document Word Tools

Modulo internalizado no projeto `ferias` para leitura, criacao, edicao e validacao de documentos Word/PDF.

## Onde ficou

O codigo do pacote foi acomodado em:

- `integrations/document_word_tools/`
- templates em `integrations/document_word_tools/templates_docx/`
- modelos PDF em `integrations/document_word_tools/templates_pdf/`
- prompt de apoio em `integrations/document_word_tools/prompts/`

Pastas operacionais do proprio modulo:

- `integrations/document_word_tools/uploads/`
- `integrations/document_word_tools/saida/`
- `integrations/document_word_tools/logs/`

## Integracao com o agente

O app `lang` expõe estas tools do modulo:

- `gerar_termo_comodato`
- `normalizar_ativo`
- `listar_templates_documento`
- `validar_termo_comodato`

Registro e roteamento:

- `apps/lang/tool_registry.py`
- `apps/lang/tools/documents.py`
- `apps/lang/routing/rules.py`
- `apps/lang/responders.py`

## Dependencias

Dependencias adicionadas ao projeto:

- `python-docx`
- `docxtpl`
- `markitdown`
- `pypdf`
- `pymupdf`

## Exemplo de uso

Payload estruturado:

```python
{
    "nome_colaborador": "Gabriel Vinicius Caetano",
    "ativos": [
        {
            "modelo": "Notebook Dell G15",
            "hostname": "PRINTI123",
            "st": "ST1213GG",
            "acessorios": "Carregador",
        }
    ],
}
```

Frase livre aceita pelo roteador:

```text
gere o termo de comodato do Gabriel Vinicius Caetano para Notebook Dell G15 PRINTI123 ST1213GG com Carregador
```

## Observacoes

- O modulo foi trazido para dentro do sistema de forma isolada, sem sobrescrever o restante do projeto.
- A pasta importada original `ferias-codex-document-word-tools-comodato` foi removida depois da migracao.
