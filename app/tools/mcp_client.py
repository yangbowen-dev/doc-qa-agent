"""Keep one explicit MCP session alive for the FastAPI lifespan."""
import sys
from contextlib import asynccontextmanager
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from app import config

@asynccontextmanager
async def mcp_tool_session():
    client = MultiServerMCPClient({"doc_tools": {
        "command": sys.executable, "args": ["-m", "app.mcp_server"],
        "cwd": str(config.BASE_DIR), "transport": "stdio",
    }})
    async with client.session("doc_tools") as session:
        yield await load_mcp_tools(session)
