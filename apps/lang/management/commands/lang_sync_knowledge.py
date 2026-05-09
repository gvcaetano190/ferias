from __future__ import annotations

from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.lang.knowledge_base import KnowledgeBase


SOURCES = [
    {
        "name": "google_sheets_values",
        "url": "https://developers.google.com/sheets/api/guides/values",
    },
    {
        "name": "google_sheets_values_get",
        "url": "https://developers.google.com/sheets/api/reference/rest/v4/spreadsheets.values/get",
    },
    {
        "name": "onetimesecret_rest_api",
        "url": "https://docs.onetimesecret.com/en/rest-api/",
    },
    {
        "name": "onetimesecret_official_api",
        "url": "https://api.onetimesecret.com/",
    },
    {
        "name": "evolution_available_resources",
        "url": "https://doc.evolution-api.com/v1/en/configuration/available-resources",
    },
    {
        "name": "ninjaone_public_api",
        "url": "https://www.ninjaone.com/docs/application-programming-interface-api/public-api-operations/",
    },
    {
        "name": "businessmap_api",
        "url": "https://businessmap.io/api/",
    },
    {
        "name": "lmstudio_glm_4_6v_flash",
        "url": "https://lmstudio.ai/models/zai-org/glm-4.6v-flash",
    },
    {
        "name": "huggingface_qwen3_8b",
        "url": "https://huggingface.co/Qwen/Qwen3-8B",
    },
]

LOCAL_SUMMARIES = [
    {
        "filename": "totvs_local_api_summary.md",
        "content": """# TOTVS local integration summary

Baseado no cliente local `integrations/totvs/client.py`.

## Endpoints usados

- `GET /rest/api/framework/v1/users/{identifier}`
- `PUT /rest/api/framework/v1/users/{user_id}`

## Headers usados

- `TenantId`
- `Accept: application/json`
- `Content-Type: application/json` para escrita

## Auth

- Basic Auth com usuario e senha

## Observacoes

- O payload de update segue esquema SCIM-like com `schemas`, `id`, `userName`, `name`, `emails`, `active`.
""",
    },
    {
        "filename": "kanbanize_local_api_summary.md",
        "content": """# Businessmap Kanbanize local integration summary

Baseado no cliente local `apps/kanbanize/client.py`.

## Endpoints usados

- `GET /api/v2/boards`
- `GET /api/v2/boards/{board_id}/workflows`
- `GET /api/v2/boards/{board_id}/columns`
- `GET /api/v2/boards/{board_id}/lanes`
- `GET /api/v2/cards`
- `GET /api/v2/cards/{card_id}`
- `GET /api/v2/cards/{card_id}/history`
- `POST /api/v2/cards`
- `PATCH /api/v2/cards/{card_id}`
- `DELETE /api/v2/cards/{card_id}`

## Auth

- Header `apikey`
""",
    },
    {
        "filename": "evolution_local_api_summary.md",
        "content": """# Evolution API local integration summary

Baseado no provider `apps/notifications/providers/evolution.py`.

## Endpoints usados

- `POST /message/sendText/{instance}`
- `POST /message/sendMedia/{instance}`
- `POST /message/sendButtons/{instance}`

## Auth

- Header `apikey` quando configurado
""",
    },
    {
        "filename": "ninjaone_local_api_summary.md",
        "content": """# NinjaOne local integration summary

Baseado no service `apps/core/ninja_service.py`.

## Endpoints usados

- `POST /oauth/token`
- `GET /api/v2/devices/search`
- `GET /api/v2/user/end-users`
- `GET /api/v2/device/{device_id}`
- `GET /api/v2/device/{device_id}/custom-fields`

## Auth

- OAuth client credentials
- Bearer token nas chamadas seguintes
""",
    },
    {
        "filename": "onetimesecret_local_api_summary.md",
        "content": """# OneTimeSecret local integration summary

Baseado no client `apps/passwords/services.py`.

## Endpoints usados

- `POST /api/v1/share`
- `GET /api/v2/private/{metadata_key}`

## Auth

- HTTP Basic Auth com email e api key
""",
    },
]


class Command(BaseCommand):
    help = "Baixa documentacao das APIs usadas no projeto e reconstrói o índice local de conhecimento."

    def handle(self, *args, **options) -> None:
        knowledge_dir = settings.LANG_KNOWLEDGE_DIR
        knowledge_dir.mkdir(parents=True, exist_ok=True)

        downloaded = 0
        failed = 0
        session = requests.Session()
        headers = {"User-Agent": "ferias-lang-knowledge-sync/1.0"}

        for source in SOURCES:
            target = knowledge_dir / f"{source['name']}.html"
            try:
                response = session.get(source["url"], headers=headers, timeout=60)
                response.raise_for_status()
                target.write_text(response.text, encoding="utf-8")
                downloaded += 1
                self.stdout.write(f"Baixado: {source['url']}")
            except requests.RequestException as exc:
                failed += 1
                self.stdout.write(self.style.WARNING(f"Falha ao baixar {source['url']}: {exc}"))

        for summary in LOCAL_SUMMARIES:
            target = knowledge_dir / summary["filename"]
            target.write_text(summary["content"], encoding="utf-8")

        result = KnowledgeBase().rebuild_index()
        self.stdout.write(
            self.style.SUCCESS(
                f"Sync concluido. Downloads ok: {downloaded} | Falhas: {failed} | Chunks: {result['chunk_count']}"
                f" | Persistidos: {result.get('persisted_count', 0)}"
            )
        )
