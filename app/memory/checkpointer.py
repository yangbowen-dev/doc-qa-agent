"""Async checkpoint backends for streaming, resume, and history."""
from contextlib import asynccontextmanager
from app import config

@asynccontextmanager
async def make_checkpointer():
    if config.REDIS_URL:
        from langgraph.checkpoint.redis.aio import AsyncRedisSaver
        async with AsyncRedisSaver.from_conn_string(config.REDIS_URL) as cp:
            await cp.asetup()
            yield cp
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        async with AsyncSqliteSaver.from_conn_string(config.CHECKPOINT_PATH) as cp:
            await cp.setup()
            yield cp
