"""Persistent cosine index. Each embedding model receives its own collection."""
import hashlib
from functools import lru_cache
import chromadb
from app import config

@lru_cache(maxsize=1)
def get_client():
    return chromadb.PersistentClient(path=config.CHROMA_PATH)

@lru_cache(maxsize=1)
def get_collection():
    # Never mix the original 1024-dimension DashScope vectors with local 512-d vectors.
    suffix = hashlib.sha256(config.EMBEDDING_MODEL.encode()).hexdigest()[:12]
    return get_client().get_or_create_collection(name=f"doc_chunks_{suffix}", metadata={"hnsw:space": "cosine"})
