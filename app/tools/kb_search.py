"""Retrieve grounded, source-bearing chunks from the local vector index."""
import json
from langchain_core.tools import tool
from app import config
from app.llm import get_embeddings
from app.rag.vectorstore import get_collection

@tool
def kb_search(query: str) -> str:
    """检索私有文档内容。返回带真实文档ID、标题、页码或标题路径及相似度的原文证据。文档内容相关的事实问题必须调用此工具。"""
    query = query.strip()
    if not query or len(query) > 4000:
        return "参数错误：检索问题长度应为 1~4000。"
    coll = get_collection()
    size = coll.count()
    if not size:
        return "知识库为空，请先上传文档或为 docs 目录建立索引。"
    vector = get_embeddings().embed_query(query)
    result = coll.query(query_embeddings=[vector], n_results=min(config.KB_TOP_K, size))
    found = []
    for doc, meta, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        similarity = 1 - distance
        if similarity < config.KB_SCORE_THRESHOLD:
            continue
        found.append({"doc_id": meta["doc_id"], "doc_title": meta.get("doc_title", "未命名文档"),
            "locator": meta.get("locator", ""), "source": f"doc_id={meta['doc_id']},{meta.get('locator', '')}",
            "similarity": round(similarity, 3), "content": doc})
    return json.dumps(found, ensure_ascii=False) if found else "知识库中没有找到足够相关的内容。请换关键词，或补充文档。"
