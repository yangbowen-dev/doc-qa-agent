"""Read-only document tools exposed through MCP stdio."""
import json
from mcp.server.fastmcp import FastMCP
from app import repository

mcp = FastMCP("doc-tools")

@mcp.tool()
def query_doc_meta(doc_id: str) -> str:
    """按文档ID查询标题、作者、目录和更新时间。doc_id 从检索结果或 list_documents 中获取，禁止猜测。"""
    doc_id = (doc_id or "").strip()
    if not doc_id or len(doc_id) > 16:
        return "参数错误：doc_id 长度必须为 1~16。"
    row = repository.document_meta(doc_id)
    return json.dumps(row, ensure_ascii=False, default=str) if row else "没有找到该文档。"

@mcp.tool()
def count_keyword(keyword: str) -> str:
    """统计哪些文档包含关键词，返回每篇文档命中的片段数（不是关键词出现次数）。"""
    keyword = (keyword or "").strip()
    if not 1 <= len(keyword) <= 30:
        return "参数错误：keyword 长度必须为 1~30。"
    return json.dumps(repository.keyword_counts(keyword), ensure_ascii=False, default=str)

@mcp.tool()
def list_documents() -> str:
    """列出知识库文档的真实ID、标题和片段数。询问有哪些文档或需要确定文档ID时使用。"""
    return json.dumps(repository.list_documents(), ensure_ascii=False, default=str)

if __name__ == "__main__":
    repository.initialize()
    mcp.run(transport="stdio")
