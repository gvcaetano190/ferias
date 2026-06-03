import os
import uuid
from typing import List, Dict, Any

from django.conf import settings
import chromadb
from chromadb.config import Settings
from apps.lang.rag.knowledge_base import KnowledgeBase


class RAGService:
    """
    Serviço responsável pela ingestão de documentos e busca semântica
    utilizando ChromaDB como motor vetorial local.
    """
    
    def __init__(self):
        # O banco será salvo localmente dentro da pasta do projeto
        db_path = os.path.join(settings.BASE_DIR, "chroma_db")
        os.makedirs(db_path, exist_ok=True)
        
        self.client = chromadb.PersistentClient(
            path=db_path,
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Cria ou recupera a collection padrão
        self.collection = self.client.get_or_create_collection(
            name="knowledge_base",
            metadata={"hnsw:space": "cosine"}
        )
        self.knowledge_base = KnowledgeBase()

    def ingest_text(self, text: str, source: str, metadata: Dict[str, Any] = None):
        """
        Divide um texto longo em chunks e insere no banco vetorial.
        """
        metadata = metadata or {}
        metadata["source"] = source
        
        chunks = self._chunk_text(text)
        
        ids = []
        documents = []
        metadatas = []
        
        for i, chunk in enumerate(chunks):
            doc_id = f"{source}_{i}_{uuid.uuid4().hex[:8]}"
            ids.append(doc_id)
            documents.append(chunk)
            
            chunk_metadata = metadata.copy()
            chunk_metadata["chunk_index"] = i
            metadatas.append(chunk_metadata)
            
        if documents:
            self.collection.add(
                documents=documents,
                metadatas=metadatas,
                ids=ids
            )
            
        return len(documents)

    def search(self, query: str, n_results: int = 3, distance_threshold: float = 0.65) -> List[Dict[str, Any]]:
        """
        Busca os documentos mais relevantes para a query.
        Filtra resultados com distância acima de distance_threshold (0=idêntico, 2=oposto).
        """
        hybrid_items = self.knowledge_base.search(query, top_k=n_results)
        if hybrid_items:
            formatted = []
            for item in hybrid_items:
                metadata = item.get("metadata") or {}
                formatted.append(
                    {
                        "text": item.get("text", ""),
                        "metadata": {
                            **metadata,
                            "source": item.get("source", metadata.get("source", "knowledge_base")),
                            "title": item.get("title", ""),
                            "rrf_score": item.get("rrf_score"),
                            "dense_score": item.get("dense_score"),
                            "sparse_score": item.get("sparse_score"),
                        },
                        "distance": 1 - float(item.get("dense_score") or 0.0) if item.get("dense_score") is not None else None,
                    }
                )
            return formatted

        if self.collection.count() == 0:
            return []
            
        results = self.collection.query(
            query_texts=[query],
            n_results=min(n_results, self.collection.count())
        )
        
        formatted_results = []
        if results and results.get("documents") and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                distance = results["distances"][0][i] if "distances" in results else None
                # Filtra resultados com baixa relevância
                if distance is not None and distance > distance_threshold:
                    continue
                meta = results["metadatas"][0][i]
                formatted_results.append({
                    "text": doc,
                    "metadata": meta,
                    "distance": distance
                })
                
        return formatted_results

    def delete_source(self, source: str) -> None:
        if not source:
            return
        try:
            self.collection.delete(where={"source": source})
        except Exception:
            # Mantém tolerância para ambientes onde a collection ainda não suporta delete por filtro.
            pass

    def _chunk_text(self, text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
        """
        Divide o texto em pedaços menores (chunks) mantendo um overlap de contexto.
        """
        words = text.split()
        chunks = []
        i = 0
        while i < len(words):
            chunk = " ".join(words[i:i + chunk_size])
            chunks.append(chunk)
            i += chunk_size - overlap
        return chunks
