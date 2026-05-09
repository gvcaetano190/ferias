from __future__ import annotations

import json
import re
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from django.utils.dateparse import parse_datetime

from apps.lang.embedding_service import EmbeddingService
from apps.lang.memory_service import normalize_text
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
            LangKnowledgeChunk.objects.update_or_create(
                checksum=checksum,
                defaults={
                    "source": item.get("source", ""),
                    "title": item.get("title", ""),
                    "text": item.get("text", ""),
                    "source_type": metadata.get("source_type", ""),
                    "tags_json": metadata.get("tags", []),
                    "chunk_index": int(metadata.get("chunk_index") or 0),
                    "embedding_model": self.embedding_service.model if embedding_by_checksum.get(checksum) else "",
                    "embedding_json": embedding_by_checksum.get(checksum, []),
                    "metadata_json": metadata,
                    "source_updated_at": parse_datetime(str(metadata.get("updated_at") or "")),
                    "is_active": True,
                },
            )
            created_or_updated += 1
        return created_or_updated

    def _extract_text(self, file_path: Path) -> str:
        raw = file_path.read_text(encoding="utf-8", errors="ignore")
        if file_path.suffix.lower() == ".json":
            return raw
        cleaned = TAG_RE.sub(" ", raw)
        return WS_RE.sub(" ", cleaned).strip()

    def _chunk_text(self, text: str, *, chunk_size: int = 1200, overlap: int = 200) -> list[str]:
        if len(text) <= chunk_size:
            return [text]
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunks.append(text[start:end].strip())
            if end >= len(text):
                break
            start = max(0, end - overlap)
        return chunks

    def _text_term_score(self, normalized_query: str, text: str) -> float:
        normalized_text = normalize_text(text)
        if not normalized_text:
            return 0
        terms = [term for term in normalized_query.split() if len(term) >= 3]
        if not terms:
            return 0
        score = 0.0
        for term in terms:
            if term in normalized_text:
                score += normalized_text.count(term)
        return score

    def _sparse_score(self, normalized_query: str, chunk: KnowledgeChunk) -> float:
        score = self._text_term_score(normalized_query, chunk.text)
        score += self._text_term_score(normalized_query, chunk.title) * 2
        score += self._text_term_score(normalized_query, chunk.source) * 1.5
        score += self._metadata_score(normalized_query, chunk.metadata)
        if chunk.source.endswith("_local_api_summary.md"):
            score += 12
        if chunk.source.endswith(".md"):
            score += 2
        score += self._source_bonus(normalized_query, chunk.source)
        return score

    def _dense_score(self, query_embedding: list[float], chunk: KnowledgeChunk) -> float:
        dense_score = self._embedding_score(query_embedding, chunk.metadata)
        return max(dense_score, 0.0)

    def _build_rank_map(self, items: list[dict], *, key: str) -> dict[int, int]:
        ranked = [
            item for item in sorted(items, key=lambda candidate: candidate[key], reverse=True)
            if item[key] > 0
        ]
        return {
            id(item["chunk"]): index + 1
            for index, item in enumerate(ranked)
        }

    # Reciprocal Rank Fusion keeps each ranking independent and blends them by position.
    def _rrf_score(self, *, sparse_rank: int | None, dense_rank: int | None) -> float:
        score = 0.0
        if sparse_rank:
            score += 1.0 / (self.RRF_K + sparse_rank)
        if dense_rank:
            score += 1.0 / (self.RRF_K + dense_rank)
        return score

    def _source_bonus(self, normalized_query: str, source: str) -> float:
        aliases = {
            "evolution_local_api_summary.md": ("evolution", "whatsapp", "sendtext", "sendmedia", "sendbuttons"),
            "kanbanize_local_api_summary.md": ("kanbanize", "businessmap", "card", "board", "workflow", "lane"),
            "totvs_local_api_summary.md": ("totvs", "scim", "tenantid", "user", "active"),
            "ninjaone_local_api_summary.md": ("ninja", "ninjaone", "device", "oauth", "end-users"),
            "onetimesecret_local_api_summary.md": ("onetimesecret", "secret", "metadata", "ttl"),
        }
        score = 0.0
        for filename, terms in aliases.items():
            if source.endswith(filename):
                for term in terms:
                    if normalize_text(term) in normalized_query:
                        score += 6.0
        return score

    def _metadata_score(self, normalized_query: str, metadata: dict) -> float:
        score = 0.0
        source_type = normalize_text(str(metadata.get("source_type") or ""))
        if source_type and source_type in normalized_query:
            score += 2.0
        for tag in metadata.get("tags") or []:
            normalized_tag = normalize_text(str(tag))
            if normalized_tag and normalized_tag in normalized_query:
                score += 4.0
        return score

    def _embedding_score(self, query_embedding: list[float], metadata: dict) -> float:
        chunk_embedding = metadata.get("embedding") or []
        return self.embedding_service.cosine_similarity(query_embedding, chunk_embedding)

    def _source_type(self, file_path: Path) -> str:
        if file_path.name.endswith("_local_api_summary.md"):
            return "local_summary"
        if file_path.suffix.lower() == ".html":
            return "html_doc"
        if file_path.suffix.lower() == ".json":
            return "json"
        if file_path.suffix.lower() == ".md":
            return "markdown"
        return "text"

    def _infer_tags(self, file_path: Path, text: str) -> list[str]:
        normalized = normalize_text(f"{file_path.name} {text[:1000]}")
        candidates = (
            "evolution",
            "whatsapp",
            "kanbanize",
            "businessmap",
            "totvs",
            "scim",
            "ninja",
            "ninjaone",
            "onetimesecret",
            "google sheets",
            "oauth",
            "api",
            "lmstudio",
            "huggingface",
        )
        return [tag for tag in candidates if normalize_text(tag) in normalized]
