import os

import chromadb
from langchain_chroma import Chroma

from app.config import settings
from app.rag.embeddings import get_embedding_function


class VectorStoreManager:
    def __init__(self):
        os.makedirs(settings.chroma_persist_dir, exist_ok=True)
        self._client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        self._collection_name = "govknowledge"
        self._embedding_fn = get_embedding_function()
        self._vector_store = Chroma(
            client=self._client,
            collection_name=self._collection_name,
            embedding_function=self._embedding_fn,
        )

    def add_chunks(self, chunks: list[dict]) -> dict:
        existing = self._client.get_collection(self._collection_name)
        existing_hashes = set()
        if existing.count() > 0:
            existing_hashes = set(existing.get(include=[])["ids"])

        new_chunks = []
        for c in chunks:
            if c["content_hash"] not in existing_hashes:
                new_chunks.append(c)

        if not new_chunks:
            return {"added": 0, "skipped": len(chunks)}

        texts = [c["content"] for c in new_chunks]
        metadatas = [
            {
                "chunk_id": c["chunk_id"],
                "doc_id": c["doc_id"],
                "title": c["title"],
                "category": c["category"],
                "chunk_index": c["chunk_index"],
                "source_path": c["source_path"],
            }
            for c in new_chunks
        ]
        ids = [c["content_hash"] for c in new_chunks]

        self._vector_store.add_texts(texts=texts, metadatas=metadatas, ids=ids)
        return {"added": len(new_chunks), "skipped": len(chunks) - len(new_chunks)}

    def search(self, query: str, k: int = None, category: str = None) -> list[dict]:
        k = k or settings.top_k
        filter_dict = {"category": category} if category else None
        results = self._vector_store.similarity_search_with_score(
            query, k=k, filter=filter_dict
        )
        return [
            {
                "chunk_id": r[0].metadata["chunk_id"],
                "doc_id": r[0].metadata["doc_id"],
                "title": r[0].metadata["title"],
                "category": r[0].metadata["category"],
                # Chroma returns a distance (smaller is better). Expose a
                # relevance score so downstream evidence grading can use the
                # documented "larger is better" threshold consistently.
                "distance": float(r[1]),
                "score": max(0.0, 1.0 - float(r[1])),
                # Generation and safety review need the complete indexed chunk.
                # Truncating here made long list-style answers systematically
                # incomplete even when retrieval and citation were correct.
                "content": r[0].page_content,
            }
            for r in results
        ]

    def get_chunk(self, chunk_id: str) -> dict | None:
        results = self._vector_store.get(where={"chunk_id": chunk_id})
        if results and results["documents"]:
            idx = 0
            return {
                "chunk_id": chunk_id,
                "doc_id": results["metadatas"][idx].get("doc_id", ""),
                "title": results["metadatas"][idx].get("title", ""),
                "content": results["documents"][idx],
            }
        return None

    def get_stats(self) -> dict:
        collection = self._client.get_collection(self._collection_name)
        count = collection.count()
        return {"total_chunks": count}

    def clear(self):
        self._client.delete_collection(self._collection_name)
        self._vector_store = Chroma(
            client=self._client,
            collection_name=self._collection_name,
            embedding_function=self._embedding_fn,
        )
