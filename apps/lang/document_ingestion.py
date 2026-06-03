from __future__ import annotations

import hashlib
from pathlib import Path
from typing import BinaryIO

from django.conf import settings
from django.utils import timezone
from django.utils.text import slugify

from apps.lang.rag.knowledge_base import KnowledgeBase
from apps.lang.models import LangKnowledgeDocument
from apps.lang.rag_service import RAGService


class DocumentIngestionService:
    def __init__(self) -> None:
        self.raw_dir = settings.DATA_DIR / "lang_documents" / "raw"
        self.normalized_dir = settings.LANG_KNOWLEDGE_DIR / "uploaded"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.normalized_dir.mkdir(parents=True, exist_ok=True)
        self.rag = RAGService()
        self.knowledge_base = KnowledgeBase()

    def create_from_upload(
        self,
        *,
        file_obj: BinaryIO,
        original_name: str,
        source_name: str = "",
        uploaded_by: str = "",
    ) -> LangKnowledgeDocument:
        content = file_obj.read()
        title = source_name.strip() or Path(original_name).stem
        checksum = hashlib.sha256(content).hexdigest()
        extension = Path(original_name).suffix.lower() or ".txt"
        safe_name = f"{timezone.now().strftime('%Y%m%d%H%M%S')}_{slugify(title) or 'documento'}{extension}"
        raw_path = self.raw_dir / safe_name
        raw_path.write_bytes(content)

        document = LangKnowledgeDocument.objects.create(
            title=title,
            source_name=original_name,
            raw_file_path=str(raw_path),
            source_type=extension.lstrip("."),
            uploaded_by=uploaded_by,
            checksum=checksum,
            status=LangKnowledgeDocument.STATUS_PENDING,
        )
        return self.process_document(document)

    def create_from_text(
        self,
        *,
        raw_text: str,
        source_name: str,
        uploaded_by: str = "",
    ) -> LangKnowledgeDocument:
        text = (raw_text or "").strip()
        if not text:
            raise ValueError("Nenhum texto informado para ingestão.")

        title = source_name.strip() or "manual_text"
        checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
        safe_name = f"{timezone.now().strftime('%Y%m%d%H%M%S')}_{slugify(title) or 'manual_text'}.txt"
        raw_path = self.raw_dir / safe_name
        raw_path.write_text(text, encoding="utf-8")

        document = LangKnowledgeDocument.objects.create(
            title=title,
            source_name=title,
            raw_file_path=str(raw_path),
            source_type="txt",
            uploaded_by=uploaded_by,
            checksum=checksum,
            status=LangKnowledgeDocument.STATUS_PENDING,
        )
        return self.process_document(document)

    def process_document(self, document: LangKnowledgeDocument) -> LangKnowledgeDocument:
        document.status = LangKnowledgeDocument.STATUS_PROCESSING
        document.error_message = ""
        document.save(update_fields=["status", "error_message", "updated_at"])
        try:
            raw_path = Path(document.raw_file_path)
            text = self._extract_text(raw_path)
            normalized_path = self._normalized_path(document)
            normalized_path.parent.mkdir(parents=True, exist_ok=True)
            normalized_path.write_text(text, encoding="utf-8")

            self.rag.delete_source(normalized_path.name)
            chunk_count = self.rag.ingest_text(
                text=text,
                source=normalized_path.name,
                metadata={
                    "document_id": document.id,
                    "title": document.title,
                    "source_type": document.source_type,
                },
            )
            self.knowledge_base.rebuild_index()

            document.normalized_source_path = str(normalized_path)
            document.chunk_count = chunk_count
            document.status = LangKnowledgeDocument.STATUS_READY
            document.processed_at = timezone.now()
            document.metadata_json = {
                "normalized_source": normalized_path.name,
                "ingested_at": document.processed_at.isoformat(),
            }
            document.save(
                update_fields=[
                    "normalized_source_path",
                    "chunk_count",
                    "status",
                    "processed_at",
                    "metadata_json",
                    "updated_at",
                ]
            )
            return document
        except Exception as exc:
            document.status = LangKnowledgeDocument.STATUS_FAILED
            document.error_message = str(exc)
            document.processed_at = timezone.now()
            document.save(update_fields=["status", "error_message", "processed_at", "updated_at"])
            raise

    def reprocess_document(self, document: LangKnowledgeDocument) -> LangKnowledgeDocument:
        return self.process_document(document)

    def _normalized_path(self, document: LangKnowledgeDocument) -> Path:
        safe_title = slugify(document.title) or f"documento-{document.id}"
        return self.normalized_dir / f"{document.id}_{safe_title}.txt"

    def _extract_text(self, raw_path: Path) -> str:
        suffix = raw_path.suffix.lower()
        if suffix in {".txt", ".md", ".json", ".html"}:
            return raw_path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".pdf":
            import pypdf

            with raw_path.open("rb") as file_handle:
                reader = pypdf.PdfReader(file_handle)
                return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
        if suffix == ".docx":
            try:
                from docx import Document
            except Exception as exc:  # pragma: no cover
                raise RuntimeError("python-docx não disponível para processar .docx.") from exc
            doc = Document(str(raw_path))
            return "\n".join(paragraph.text for paragraph in doc.paragraphs).strip()
        raise ValueError(f"Tipo de arquivo não suportado para ingestão: {suffix or 'desconhecido'}")
