import hashlib

from langchain_text_splitters import RecursiveCharacterTextSplitter


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def split_documents(docs: list[dict], chunk_size: int, chunk_overlap: int) -> list[dict]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n## ", "\n### ", "\n", ".", "。", "，", ""],
    )

    chunks = []
    for doc in docs:
        texts = splitter.split_text(doc["content"])
        for idx, text in enumerate(texts):
            chunk_id = f"{doc['doc_id']}-{idx:04d}"
            chunks.append({
                "chunk_id": chunk_id,
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "category": doc["category"],
                "chunk_index": idx,
                "source_path": doc["source_path"],
                "content_hash": _content_hash(text),
                "content": text,
            })
    return chunks
