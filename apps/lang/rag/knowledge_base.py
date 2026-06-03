from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from django.utils.dateparse import parse_datetime

from apps.lang.embedding_service import EmbeddingService
from apps.lang.memory.service import normalize_text
from apps.lang.models import LangKnowledgeChunk


TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


@dataclass
class KnowledgeChunk:
    source: str
    title: str
    text: str
    metadata: dict
    score: float = 0.0


class KnowledgeBase:
    RRF_K = 60

    def __init__(self, *, embedding_service: EmbeddingService | None = None) -> None:
        self.root_dir = settings.LANG_KNOWLEDGE_DIR
        self.index_file = self.root_dir / "index.json"
        self.embedding_service = embedding_service or EmbeddingService()

    def load_chunks(self) -> list[KnowledgeChunk]:
        if not self.index_file.exists():
            return []
        payload = json.loads(self.index_file.read_text(encoding="utf-8"))
        chunks = []
        for item in payload.get("chunks", []):
            chunks.append(
                KnowledgeChunk(
                    source=item["source"],
                    title=item["title"],
                    text=item["text"],
                    metadata=item.get("metadata", {}),
                )
            )
        return chunks

    def search(self, query: str, *, top_k: int = 5) -> list[dict]:
        normalized_query = normalize_text(query)
        if not normalized_query:
            return []

        chunks = self.load_persisted_chunks()
        if not chunks:
            chunks = self.load_chunks()
        query_embedding = self.embedding_service.embed_text(normalized_query)
        candidate_scores: list[dict] = []
        for chunk in chunks:
            sparse_score = self._sparse_score(normalized_query, chunk)
            dense_score = self._dense_score(query_embedding, chunk)
            if sparse_score <= 0 and dense_score <= 0:
                continue
            candidate_scores.append(
                {
                    "chunk": chunk,
                    "sparse_score": sparse_score,
                    "dense_score": dense_score,
                }
            )

        if not candidate_scores:
            return []

        sparse_rank_map = self._build_rank_map(candidate_scores, key="sparse_score")
        dense_rank_map = self._build_rank_map(candidate_scores, key="dense_score")
        scored: list[dict] = []
        for item in candidate_scores:
            chunk = item["chunk"]
            sparse_rank = sparse_rank_map.get(id(chunk))
            dense_rank = dense_rank_map.get(id(chunk))
            rrf_score = self._rrf_score(sparse_rank=sparse_rank, dense_rank=dense_rank)
            if rrf_score <= 0:
                continue
            chunk.score = rrf_score
            scored.append(
                {
                    "chunk": chunk,
                    "score": rrf_score,
                    "sparse_score": item["sparse_score"],
                    "dense_score": item["dense_score"],
                    "sparse_rank": sparse_rank,
                    "dense_rank": dense_rank,
                }
            )

        scored.sort(
            key=lambda item: (
                item["score"],
                item["dense_score"],
                item["sparse_score"],
            ),
            reverse=True,
        )
        return [
            {
                "source": item["chunk"].source,
                "title": item["chunk"].title,
                "text": item["chunk"].text,
                "metadata": item["chunk"].metadata,
                "score": round(item["score"], 6),
                "rrf_score": round(item["score"], 6),
                "sparse_score": round(item["sparse_score"], 6),
                "dense_score": round(item["dense_score"], 6),
                "sparse_rank": item["sparse_rank"],
                "dense_rank": item["dense_rank"],
            }
            for item in scored[:top_k]
        ]

    def is_docs_query(self, query: str) -> bool:
        normalized = normalize_text(query)
        terms = set(normalized.split())
        phrase_indicators = (
            "google sheets",
            "como enviar",
            "como consultar",
            "como usar",
        )
        term_indicators = (
            "api",
            "endpoint",
            "integracao",
            "integração",
            "documentacao",
            "documentação",
            "docs",
            "totvs",
            "kanbanize",
            "businessmap",
            "evolution",
            "ninja",
            "ninjaone",
            "onetimesecret",
            "header",
            "auth",
            "oauth",
            "payload",
        )
        if any(phrase in normalized for phrase in phrase_indicators):
            return True
        return any(term in terms for term in term_indicators)

    def rebuild_index(self) -> dict:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        chunks = []
        for file_path in sorted(self.root_dir.rglob("*")):
            if file_path.name == "index.json" or not file_path.is_file():
                continue
            if file_path.suffix.lower() not in {".md", ".txt", ".html", ".json"}:
                continue
            text = self._extract_text(file_path)
            if not text:
                continue
            title = file_path.stem.replace("_", " ")
            source_type = self._source_type(file_path)
            tags = self._infer_tags(file_path, text)
            updated_at = datetime.fromtimestamp(
                file_path.stat().st_mtime,
                tz=timezone.utc,
            ).isoformat()
            for idx, chunk in enumerate(self._chunk_text(text)):
                chunks.append(
                    {
                        "source": str(file_path.relative_to(self.root_dir)),
                        "title": title,
                        "text": chunk,
                        "metadata": {
                            "chunk_index": idx,
                            "source_type": source_type,
                            "tags": tags,
                            "updated_at": updated_at,
                            "checksum": hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
                        },
                    }
                )
        payload = {"chunks": chunks}
        self.index_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        persisted = self.persist_chunks(chunks)
        return {
            "chunk_count": len(chunks),
            "persisted_count": persisted,
            "index_file": str(self.index_file),
        }

    def load_persisted_chunks(self) -> list[KnowledgeChunk]:
        try:
            rows = list(LangKnowledgeChunk.objects.filter(is_active=True)[:5000])
        except (OperationalError, ProgrammingError):
            return []
        return [
            KnowledgeChunk(
                source=row.source,
                title=row.title,
                text=row.text,
                metadata={
                    **(row.metadata_json or {}),
                    "source_type": row.source_type,
                    "tags": row.tags_json or [],
                    "checksum": row.checksum,
                    "chunk_index": row.chunk_index,
                    "embedding": row.embedding_json or [],
                    "embedding_model": row.embedding_model,
                    "updated_at": row.source_updated_at.isoformat() if row.source_updated_at else "",
                },
            )
            for row in rows
        ]

    def persist_chunks(self, chunks: list[dict]) -> int:
        try:
            existing_checksums = set(
                LangKnowledgeChunk.objects.filter(is_active=True).values_list("checksum", flat=True)
            )
        except (OperationalError, ProgrammingError):
            return 0

        incoming_checksums = {item["metadata"]["checksum"] for item in chunks}
        LangKnowledgeChunk.objects.exclude(checksum__in=incoming_checksums).update(is_active=False)

        created_or_updated = 0
        embedding_inputs = []
        embedding_items = []
        for item in chunks:
            metadata = item.get("metadata", {})
            checksum = metadata.get("checksum", "")
            if not checksum:
                continue
            if checksum not in existing_checksums:
                embedding_inputs.append(f"{item.get('title', '')}\n{item.get('text', '')[:1200]}")
                embedding_items.append(item)

        embeddings = self.embedding_service.embed_texts(embedding_inputs) if embedding_inputs else []
        embedding_by_checksum = {
            item["metadata"]["checksum"]: embedding
            for item, embedding in zip(embedding_items, embeddings)
        }

        for item in chunks:
            metadata = item.get("metadata", {})
            checksum = metadata.get("checksum", "")
            if not checksum:
                continue
            updated_at = parse_datetime(metadata.get("updated_at") or "") if metadata.get("updated_at") else None
            defaults = {
                "source": item.get("source", ""),
                "title": item.get("title", ""),
                "text": item.get("text", ""),
                "chunk_index": int(metadata.get("chunk_index") or 0),
                "source_type": metadata.get("source_type", "document"),
                "tags_json": metadata.get("tags") or [],
                "metadata_json": metadata,
                "embedding_json": embedding_by_checksum.get(checksum) or metadata.get("embedding") or [],
                "embedding_model": self.embedding_service.model_name,
                "source_updated_at": updated_at,
                "is_active": True,
            }
            _, created = LangKnowledgeChunk.objects.update_or_create(
                checksum=checksum,
                defaults=defaults,
            )
            created_or_updated += 1 if created else 0
        return created_or_updated

    def _extract_text(self, file_path: Path) -> str:
        raw = file_path.read_text(encoding="utf-8", errors="ignore")
        if file_path.suffix.lower() == ".html":
            raw = TAG_RE.sub(" ", raw)
        return WS_RE.sub(" ", raw).strip()

    def _source_type(self, file_path: Path) -> str:
        parts = {part.lower() for part in file_path.parts}
        if "integrations" in parts:
            return "integration"
        if "planning" in parts:
            return "planning"
        if "docs" in parts:
            return "documentation"
        return "document"

    def _infer_tags(self, file_path: Path, text: str) -> list[str]:
        tags = {file_path.suffix.lower().lstrip(".")}
        lowered = f"{file_path.as_posix().lower()} {text.lower()[:2000]}"
        for keyword in (
            "totvs",
            "kanbanize",
            "evolution",
            "ninja",
            "docusign",
            "google sheets",
            "api",
            "block",
            "ferias",
            "férias",
        ):
            if keyword in lowered:
                tags.add(keyword.replace(" ", "_"))
        return sorted(tag for tag in tags if tag)

    def _chunk_text(self, text: str, *, chunk_size: int = 1200, overlap: int = 120) -> list[str]:
        if len(text) <= chunk_size:
            return [text]
        chunks = []
        start = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            chunks.append(text[start:end].strip())
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
        return [chunk for chunk in chunks if chunk]

    def _sparse_score(self, normalized_query: str, chunk: KnowledgeChunk) -> float:
        chunk_terms = normalize_text(chunk.text).split()
        query_terms = normalized_query.split()
        if not chunk_terms or not query_terms:
            return 0.0
        overlap = 0
        chunk_set = set(chunk_terms)
        for term in query_terms:
            if term in chunk_set:
                overlap += 1
        return overlap / max(len(set(query_terms)), 1)

    def _dense_score(self, query_embedding: list[float], chunk: KnowledgeChunk) -> float:
        embedding = (chunk.metadata or {}).get("embedding") or []
        if not query_embedding or not embedding or len(query_embedding) != len(embedding):
            return 0.0
        numerator = sum(a * b for a, b in zip(query_embedding, embedding))
        query_norm = sum(a * a for a in query_embedding) ** 0.5
        embedding_norm = sum(b * b for b in embedding) ** 0.5
        if not query_norm or not embedding_norm:
            return 0.0
        return numerator / (query_norm * embedding_norm)

    def _build_rank_map(self, items: list[dict], *, key: str) -> dict[int, int]:
        ranked = sorted(items, key=lambda item: item.get(key, 0.0), reverse=True)
        rank_map: dict[int, int] = {}
        for index, item in enumerate(ranked, start=1):
            rank_map[id(item["chunk"])] = index
        return rank_map

    def _rrf_score(self, *, sparse_rank: int | None, dense_rank: int | None) -> float:
        score = 0.0
        if sparse_rank is not None:
            score += 1.0 / (self.RRF_K + sparse_rank)
        if dense_rank is not None:
            score += 1.0 / (self.RRF_K + dense_rank)
        return score


__all__ = ["EmbeddingService", "KnowledgeBase", "KnowledgeChunk"]
