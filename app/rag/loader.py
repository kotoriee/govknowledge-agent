import os
import re
from pathlib import Path


def _parse_frontmatter(content: str) -> tuple[dict, str]:
    meta = {}
    body = content
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            body = parts[2].strip()
    return meta, body


def _make_doc_id(filename: str) -> str:
    return Path(filename).stem


def load_documents(docs_dir: str) -> list[dict]:
    docs = []
    for f in sorted(Path(docs_dir).glob("*.md"), key=lambda p: p.name):
        content = f.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(content)
        doc_id = _make_doc_id(f.name)
        title = meta.get("title", doc_id)
        category = meta.get("category", "general")
        updated_at = meta.get("updated_at", "2025-01-01")
        docs.append({
            "doc_id": doc_id,
            "title": title,
            "category": category,
            "updated_at": updated_at,
            "source_path": str(f.relative_to(docs_dir)) if docs_dir else f.name,
            "content": body,
        })
    return docs
