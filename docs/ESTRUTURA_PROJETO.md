# Estrutura do Projeto

Este projeto é organizado para crescer por módulos de domínio. A raiz deve ficar pequena e previsível; scripts operacionais, notas de planejamento e credenciais locais ficam em pastas próprias.

## Raiz

- `manage.py`: entrada padrão do Django.
- `README.md`: instruções rápidas e comandos principais.
- `requirements.txt`: dependências de runtime.
- `requirements-langgraph-dev.txt`: dependências extras para LangGraph Studio/dev.
- `langgraph.json`: configuração esperada pelo LangGraph CLI/Studio.
- `conftest.py`: bootstrap do Django para pytest.
- `.env.example`: exemplo de configuração.

## Pastas Principais

- `apps/`: apps Django de domínio.
- `apps/lang/`: orquestração de linguagem natural com LangGraph.
- `integrations/`: clientes de APIs externas.
- `scripts/server/`: scripts para subir servidor local/homolog.
- `scripts/windows/`: painel desktop, build e automação Windows.
- `scripts/manual/`: utilitários manuais pontuais.
- `docs/`: documentação técnica.
- `docs/planning/`: planos, resumos e notas históricas.
- `config/credentials/`: credenciais locais ignoradas pelo Git.
- `data/`: banco local, downloads, logs e base de conhecimento gerada.

## Convenções

- Novo módulo de negócio deve nascer em `apps/<dominio>/`.
- Nova integração HTTP deve ficar em `integrations/<servico>/`.
- Script de operação recorrente deve ficar em `scripts/server` ou `scripts/windows`.
- Script pontual de consulta/manutenção deve ficar em `scripts/manual`.
- Documento estável vai em `docs/`; plano ou rascunho vai em `docs/planning/`.
- Credencial local nunca deve ficar versionada; use `config/credentials/` e variáveis no `.env`.

## Comandos Atualizados

```bash
python scripts/server/run_server.py
./scripts/server/start_server.sh
./scripts/server/start_homolog_web.sh
scripts\windows\setup_windows.bat
scripts\windows\start_server.bat
scripts\windows\start_control_panel.bat
scripts\windows\build_control_panel.bat
```
