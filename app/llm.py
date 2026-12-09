"""DeepSeek chat + a local Chinese ONNX embedding model (no embedding API bill)."""
from functools import lru_cache
import threading
from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI
from app import config

@lru_cache(maxsize=1)
def get_llm():
    return ChatOpenAI(model=config.MODEL_NAME, base_url=config.DEEPSEEK_BASE_URL,
        api_key=config.DEEPSEEK_API_KEY or "not-configured", temperature=0,
        streaming=True, timeout=90, max_retries=1)

class LocalChineseEmbeddings(Embeddings):
    def __init__(self):
        from fastembed import TextEmbedding
        self.model = TextEmbedding(model_name=config.EMBEDDING_MODEL,
            cache_dir=str(config.EMBEDDING_CACHE), threads=4)
        self.lock = threading.Lock()

    def embed_documents(self, texts):
        with self.lock:
            return [vector.tolist() for vector in self.model.passage_embed(texts, batch_size=32)]

    def embed_query(self, text):
        with self.lock:
            return next(self.model.query_embed(text)).tolist()

@lru_cache(maxsize=1)
def get_embeddings():
    return LocalChineseEmbeddings()
