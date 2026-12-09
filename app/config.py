"""Application settings. All paths are resolved against the project directory."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)

def project_path(name, default):
    value = Path(os.getenv(name, default))
    return value if value.is_absolute() else BASE_DIR / value

DATA_DIR = project_path("DATA_DIR", "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL_NAME = os.getenv("MODEL_NAME", "deepseek-chat")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
EMBEDDING_CACHE = project_path("EMBEDDING_CACHE", "data/models")
REDIS_URL = os.getenv("REDIS_URL", "").strip()
MYSQL_URL = os.getenv("MYSQL_URL", "").strip()
DATABASE_URL = os.getenv("LIBRARY_DATABASE_URL", "").strip() or MYSQL_URL or f"sqlite:///{(DATA_DIR / 'library.db').as_posix()}"
CHROMA_PATH = str(project_path("CHROMA_PATH", "chroma_db"))
DOCS_DIR = project_path("DOCS_DIR", "docs")
DOCS_DIR.mkdir(parents=True, exist_ok=True)
CHECKPOINT_PATH = str(BASE_DIR / "checkpoints.db")
RECURSION_LIMIT = 40
MAX_TOOL_ROUNDS = 4
KB_TOP_K = 4
KB_SCORE_THRESHOLD = float(os.getenv("KB_SCORE_THRESHOLD", "0.62"))
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

def model_configured():
    return bool(DEEPSEEK_API_KEY and "xxxx" not in DEEPSEEK_API_KEY)
