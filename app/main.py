"""Local document Agent API with SSE, MCP, history, and a dependency-free UI."""
import asyncio
import json
import logging
import os
import tempfile
import uuid
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from pydantic import BaseModel, Field

from app import config, repository
from app.graph import build_graph
from app.memory.checkpointer import make_checkpointer
from app.rag.ingest import SUPPORTED_SUFFIXES, ingest_all, ingest_file
from app.rag.vectorstore import get_collection
from app.tools.mcp_client import mcp_tool_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
ThreadID = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]

class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    thread_id: ThreadID

class ResumeBody(BaseModel):
    thread_id: ThreadID
    approved: Literal["yes", "no"] = "no"

@asynccontextmanager
async def lifespan(app):
    app.state.active_threads = set()
    app.state.indexing = False
    app.state.mcp_error = None
    async with AsyncExitStack() as stack:
        await run_in_threadpool(repository.initialize)
        cp = await stack.enter_async_context(make_checkpointer())
        try:
            tools = await stack.enter_async_context(mcp_tool_session())
        except Exception:
            logger.exception("MCP startup failed")
            app.state.mcp_error = "MCP 服务未连接，知识库检索仍可使用。"
            tools = []
        app.state.mcp_tools = [t.name for t in tools]
        app.state.graph = build_graph(tools, cp)
        yield

app = FastAPI(title="知页 · 私有文档问答", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.BASE_DIR / "web"), name="static")

@app.get("/")
async def index():
    return FileResponse(config.BASE_DIR / "web" / "index.html", headers={"Cache-Control": "no-cache"})

def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"

def graph_config(thread_id):
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": config.RECURSION_LIMIT}

def pending_plan(snapshot):
    for task in snapshot.tasks:
        for interruption in getattr(task, "interrupts", ()):
            return interruption.value
    return None

def text_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return ""

def public_error(exc):
    name = type(exc).__name__
    if "Authentication" in name:
        return "模型认证失败，请检查 .env 中的 DEEPSEEK_API_KEY。"
    if "RateLimit" in name:
        return "模型服务限流或额度不足，请稍后再试并检查账户余额。"
    if "Timeout" in name or "Connection" in name:
        return "暂时无法连接模型服务，请检查网络后重试。"
    return "本次执行遇到问题，请重试。详细原因已记录在服务端日志。"

async def run_stream(graph, payload, cfg, thread_id):
    sent_text = False
    last_sources = []
    try:
        yield sse("status", {"node": "agent", "label": "正在理解问题"})
        async for mode, chunk in graph.astream(payload, cfg, stream_mode=["updates", "messages"]):
            if mode == "updates":
                for node, update in (chunk or {}).items():
                    if node == "__interrupt__":
                        continue
                    if node == "agent":
                        calls = [tc for message in update.get("messages", []) for tc in getattr(message, "tool_calls", [])]
                        if calls:
                            yield sse("status", {"node": "gate", "label": "等待确认工具计划", "tools": [tc["name"] for tc in calls]})
                    elif node == "tools":
                        yield sse("status", {"node": "tools", "label": "工具执行完成，正在整理回答"})
                        last_sources = update.get("evidence", [])
                        if last_sources:
                            yield sse("sources", {"items": last_sources})
                    elif node == "gate":
                        for message in update.get("messages", []):
                            if isinstance(message, AIMessage) and message.content:
                                yield sse("token", {"text": text_content(message.content)})
                                sent_text = True
            else:
                message, meta = chunk
                if isinstance(message, AIMessageChunk) and meta.get("langgraph_node") == "agent":
                    text = text_content(message.content)
                    if text:
                        sent_text = True
                        yield sse("token", {"text": text})
        snapshot = await graph.aget_state(cfg)
        plan = pending_plan(snapshot)
        if plan:
            yield sse("confirm", plan)
            return
        if not sent_text:
            for message in reversed(snapshot.values.get("messages", [])):
                if isinstance(message, AIMessage) and message.content and not getattr(message, "tool_calls", None):
                    yield sse("token", {"text": text_content(message.content)})
                    break
        yield sse("done", {"sources": snapshot.values.get("evidence", [])})
    except asyncio.CancelledError:
        raise
    except GraphRecursionError:
        yield sse("error", {"message": "已达到本次推理步数上限，请简化问题后重试。"})
        yield sse("done", {})
    except Exception as exc:
        logger.exception("Chat execution failed (%s)", thread_id)
        yield sse("error", {"message": public_error(exc)})
        yield sse("done", {})
    finally:
        app.state.active_threads.discard(thread_id)

async def prepare_stream(thread_id, payload, title=None, resume=False):
    if not config.model_configured():
        raise HTTPException(503, "请先在项目 .env 中配置 DEEPSEEK_API_KEY，再重启服务。")
    if thread_id in app.state.active_threads:
        raise HTTPException(409, "这个会话仍在执行，请等待完成。")
    app.state.active_threads.add(thread_id)
    cfg = graph_config(thread_id)
    try:
        snapshot = await app.state.graph.aget_state(cfg)
        waiting = bool(pending_plan(snapshot))
        if resume and not waiting:
            raise HTTPException(409, "当前会话没有待确认的工具计划。")
        if not resume and waiting:
            raise HTTPException(409, "请先确认或取消当前工具计划。")
        await run_in_threadpool(repository.touch_session, thread_id, title)
    except BaseException:
        app.state.active_threads.discard(thread_id)
        raise
    return StreamingResponse(run_stream(app.state.graph, payload, cfg, thread_id), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@app.post("/chat")
async def chat(body: ChatBody):
    message = body.message.strip()
    if not message:
        raise HTTPException(422, "问题不能为空。")
    return await prepare_stream(body.thread_id,
        {"messages": [HumanMessage(content=message)], "evidence": [], "plan": None, "approved": None, "tool_rounds": 0}, message)

@app.post("/chat/resume")
async def resume(body: ResumeBody):
    return await prepare_stream(body.thread_id, Command(resume=body.approved), resume=True)

@app.get("/api/health")
async def health():
    docs = await run_in_threadpool(repository.list_documents)
    count = await run_in_threadpool(lambda: get_collection().count())
    return {"status": "ok", "model": config.MODEL_NAME, "model_configured": config.model_configured(),
        "embedding_model": config.EMBEDDING_MODEL, "embedding_provider": "本地 ONNX", "checkpoint": "Redis" if config.REDIS_URL else "SQLite",
        "database": "SQLite" if config.DATABASE_URL.startswith("sqlite") else "MySQL",
        "mcp_tools": app.state.mcp_tools, "mcp_error": app.state.mcp_error,
        "documents": len(docs), "chunks": count, "indexing": app.state.indexing}

@app.get("/api/sessions")
async def sessions():
    return {"items": await run_in_threadpool(repository.list_sessions)}

@app.post("/api/sessions")
async def create_session():
    thread_id = "t-" + uuid.uuid4().hex
    await run_in_threadpool(repository.touch_session, thread_id)
    return {"thread_id": thread_id, "title": "新的对话"}

@app.get("/api/sessions/{thread_id}")
async def session_detail(thread_id: str):
    snapshot = await app.state.graph.aget_state(graph_config(thread_id))
    messages = []
    for message in snapshot.values.get("messages", []):
        if isinstance(message, HumanMessage):
            messages.append({"role": "user", "text": text_content(message.content)})
        elif isinstance(message, AIMessage) and message.content:
            messages.append({"role": "assistant", "text": text_content(message.content)})
    # Sources belong to the latest turn only; never attach them to older answers.
    return {"thread_id": thread_id, "messages": messages, "sources": snapshot.values.get("evidence", []),
        "pending_plan": pending_plan(snapshot), "busy": thread_id in app.state.active_threads}

@app.get("/history/{thread_id}")
async def history(thread_id: str):
    steps = []
    async for snapshot in app.state.graph.aget_state_history(graph_config(thread_id), limit=60):
        steps.append({"checkpoint_id": snapshot.config["configurable"].get("checkpoint_id"),
            "next": list(snapshot.next), "created_at": snapshot.created_at,
            "messages": len(snapshot.values.get("messages", [])), "evidence": len(snapshot.values.get("evidence", []))})
    return {"thread_id": thread_id, "steps": steps}

@app.get("/api/documents")
async def documents():
    return {"items": await run_in_threadpool(repository.list_documents)}

@app.post("/api/knowledge/reindex")
async def reindex():
    if app.state.indexing:
        raise HTTPException(409, "文档正在建立索引，请稍候。")
    app.state.indexing = True
    try:
        return {"items": await run_in_threadpool(ingest_all)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Indexing failed")
        raise HTTPException(502, public_error(exc)) from exc
    finally:
        app.state.indexing = False

@app.post("/api/documents")
async def upload_document(file: UploadFile):
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or len(name) > 180 or Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(400, "请选择 PDF、Markdown 或 TXT 文件，文件名不超过 180 字符。")
    if app.state.indexing:
        raise HTTPException(409, "文档正在建立索引，请稍候。")
    app.state.indexing = True
    temporary = None
    try:
        raw = await file.read(config.MAX_UPLOAD_BYTES + 1)
        if len(raw) > config.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "文件不能超过 20 MB。")
        target = (config.DOCS_DIR / name).resolve()
        if target.parent != config.DOCS_DIR.resolve():
            raise HTTPException(400, "文件名无效。")
        with tempfile.NamedTemporaryFile(dir=config.DATA_DIR, suffix=Path(name).suffix, delete=False) as handle:
            handle.write(raw)
            temporary = Path(handle.name)
        result = await run_in_threadpool(ingest_file, temporary, name)
        await run_in_threadpool(os.replace, temporary, target)
        return result
    except HTTPException:
        raise
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Document upload failed")
        raise HTTPException(502, public_error(exc)) from exc
    finally:
        app.state.indexing = False
        await file.close()
        if temporary and temporary.exists():
            temporary.unlink()
