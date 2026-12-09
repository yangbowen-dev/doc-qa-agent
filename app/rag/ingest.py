"""PDF / Markdown / text ingestion with stable IDs and stale-vector cleanup."""
import hashlib
import re
import threading
from pathlib import Path
from pypdf import PdfReader
from app import config, repository
from app.llm import get_embeddings
from app.rag.vectorstore import get_collection

CHUNK_SIZE = 500
OVERLAP = 50
INGEST_LOCK = threading.Lock()
SUPPORTED_SUFFIXES = {".pdf", ".md", ".txt"}

def split_with_overlap(text):
    return [text[i:i + CHUNK_SIZE].strip() for i in range(0, len(text), CHUNK_SIZE - OVERLAP) if text[i:i + CHUNK_SIZE].strip()]

def parse_pdf(path):
    return [{"text": part, "locator": f"page={number}"}
        for number, page in enumerate(PdfReader(path).pages, 1)
        for part in split_with_overlap(page.extract_text() or "")]

def parse_markdown(path):
    chunks, buf, headings = [], [], []
    in_fence = False
    def flush():
        for part in split_with_overlap("\n".join(buf)):
            chunks.append({"text": part, "locator": "heading=" + (" / ".join(headings) or "文档开头")})
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        match = re.match(r"^(#{1,6})\s+(.+)$", line) if not in_fence else None
        if match:
            flush()
            buf = []
            level = len(match.group(1))
            headings = headings[:level - 1] + [match.group(2).strip().rstrip("#").strip()]
            buf.append(line)  # Keep the heading in the embedded content.
        else:
            buf.append(line)
    flush()
    return chunks

def parse_document(path):
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        return parse_pdf(path)
    if path.suffix.lower() == ".md":
        return parse_markdown(path)
    if path.suffix.lower() == ".txt":
        return [{"text": p, "locator": "section=正文"} for p in split_with_overlap(path.read_text(encoding="utf-8-sig"))]
    raise ValueError("只支持 PDF、Markdown 和 TXT 文档。")

def ingest_file(path, title=None):
    path = Path(path)
    title = title or path.name
    parts = parse_document(path)
    if not parts:
        raise ValueError("没有提取到文字。扫描 PDF 请先做 OCR。")
    doc_id = hashlib.md5(title.encode("utf-8")).hexdigest()[:8]
    # Finish the external request before touching existing data.
    vectors = get_embeddings().embed_documents([p["text"] for p in parts])
    with INGEST_LOCK:
        coll = get_collection()
        old_ids = set(coll.get(where={"doc_id": doc_id}, include=[])["ids"])
        new_ids = [f"{doc_id}-{i}" for i in range(len(parts))]
        coll.upsert(ids=new_ids, embeddings=vectors, documents=[p["text"] for p in parts],
            metadatas=[{"doc_id": doc_id, "doc_title": title, "locator": p["locator"]} for p in parts])
        stale = old_ids - set(new_ids)
        if stale:
            coll.delete(ids=sorted(stale))
        # The two stores are not one transaction. A failed metadata write is surfaced to the caller.
        repository.save_document(doc_id, title, config.DOCS_DIR, parts)
    return {"doc_id": doc_id, "title": title, "chunks": len(parts)}

def ingest_all():
    files = sorted(p for p in config.DOCS_DIR.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES)
    return [ingest_file(p) for p in files]

if __name__ == "__main__":
    for result in ingest_all():
        print(f"Indexed {result['title']}: {result['chunks']} chunks ({result['doc_id']})")
