"""Document metadata and session catalog. SQLite by default; MySQL is optional."""
from datetime import datetime, timezone
import threading
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, create_engine, delete, func, insert, select, update
from app import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True,
    **({"connect_args": {"check_same_thread": False, "timeout": 30}} if config.DATABASE_URL.startswith("sqlite") else {}))
metadata = MetaData()
documents = Table("documents", metadata,
    Column("doc_id", String(16), primary_key=True), Column("title", String(200), nullable=False),
    Column("author", String(50), default="本地文档"), Column("directory", String(500)),
    Column("updated_at", DateTime, default=lambda: datetime.now(timezone.utc)))
chunks = Table("doc_chunks", metadata, Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc_id", String(16), index=True), Column("locator", String(500)), Column("content", Text))
sessions = Table("chat_sessions", metadata, Column("thread_id", String(80), primary_key=True),
    Column("title", String(100)), Column("updated_at", DateTime), Column("created_at", DateTime))
_init_lock = threading.Lock()
_initialized = False

def initialize():
    global _initialized
    with _init_lock:
        if not _initialized:
            metadata.create_all(engine)
            _initialized = True

def save_document(doc_id, title, directory, parts):
    initialize()
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        values = dict(title=title, directory=str(directory), updated_at=now)
        if conn.execute(select(documents.c.doc_id).where(documents.c.doc_id == doc_id)).first():
            conn.execute(update(documents).where(documents.c.doc_id == doc_id).values(**values))
        else:
            conn.execute(insert(documents).values(doc_id=doc_id, author="本地文档", **values))
        conn.execute(delete(chunks).where(chunks.c.doc_id == doc_id))
        if parts:
            conn.execute(insert(chunks), [dict(doc_id=doc_id, locator=p["locator"], content=p["text"]) for p in parts])

def list_documents():
    initialize()
    with engine.connect() as conn:
        rows = conn.execute(select(documents, func.count(chunks.c.id).label("chunks"))
            .outerjoin(chunks, documents.c.doc_id == chunks.c.doc_id)
            .group_by(*documents.c).order_by(documents.c.updated_at.desc())).mappings().all()
        return [dict(row) for row in rows]

def document_meta(doc_id):
    initialize()
    with engine.connect() as conn:
        row = conn.execute(select(documents).where(documents.c.doc_id == doc_id)).mappings().first()
        return dict(row) if row else None

def keyword_counts(keyword):
    initialize()
    with engine.connect() as conn:
        # autoescape treats % and _ as literal characters instead of LIKE wildcards.
        rows = conn.execute(select(chunks.c.doc_id, documents.c.title, func.count().label("hits"))
            .outerjoin(documents, chunks.c.doc_id == documents.c.doc_id)
            .where(chunks.c.content.contains(keyword, autoescape=True))
            .group_by(chunks.c.doc_id, documents.c.title).order_by(func.count().desc()).limit(5)).mappings().all()
        return [dict(row) for row in rows]

def touch_session(thread_id, title=None):
    initialize()
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        row = conn.execute(select(sessions).where(sessions.c.thread_id == thread_id)).mappings().first()
        if row:
            values = {"updated_at": now}
            if title and row["title"] == "新的对话":
                values["title"] = title[:60]
            conn.execute(update(sessions).where(sessions.c.thread_id == thread_id).values(**values))
        else:
            conn.execute(insert(sessions).values(thread_id=thread_id, title=(title or "新的对话")[:60], created_at=now, updated_at=now))

def list_sessions():
    initialize()
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(select(sessions).order_by(sessions.c.updated_at.desc()).limit(100)).mappings()]
