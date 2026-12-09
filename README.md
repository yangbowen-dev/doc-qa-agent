# 知页 · 私有文档问答 Agent

基于 DeepSeek + LangGraph + MCP 的文档问答工作台。提供真实流式回答、工具执行前确认、来源片段、文档上传、会话恢复和检查点回看。

## 本机启动

已配置本地 .venv 和 .env 时：

~~~powershell
.\start.ps1
~~~

打开 http://127.0.0.1:8000 。默认本地 SQLite，无需启动 MySQL 或 Redis。前端完全本地提供，不依赖 Vue CDN。

新环境建议 Python 3.11–3.13：

~~~powershell
.\setup.ps1 -Python C:\path\to\python.exe
# 在 .env 中填写 DEEPSEEK_API_KEY
.\start.ps1
~~~

首次使用本地中文 Embedding 模型时，需要联网下载约 90 MB。下载文件在 data/models，后续向量计算在本机 CPU 运行，不调用 DashScope、不产生 Embedding API 费用。DeepSeek 对话使用你自己的账户计费。

## 使用

1. 打开「我的知识库」，上传 PDF / Markdown / TXT，或点击「重建目录索引」读取 docs 目录。
2. 提出文档问题，确认工具执行计划。
3. 右侧查看检索原文、标题/页码定位和相似度；「执行记录」可以查看检查点。
4. 左侧切换历史会话，刷新页面会恢复最近会话和待确认计划。

默认保留人工确认，每轮工具调用前都暂停；取消会补齐 ToolMessage，保证后续对话消息协议有效。

## 架构

用户 → FastAPI SSE → LangGraph agent → gate（interrupt）→ tools → agent → 回答

- 对话：DeepSeek deepseek-chat，通过 OpenAI 兼容接口和 Function Calling 驱动。
- 向量：FastEmbed / BAAI/bge-small-zh-v1.5 / ONNX CPU，512 维。
- 索引：Chroma cosine，每个 Embedding 模型使用独立 collection，避免旧 DashScope 1024 维向量冲突。
- 切块：PDF 按页；Markdown 按标题路径且保留标题；500 字符，50 字符重叠。Markdown 代码围栏内的 # 不当作标题。
- 进程内工具：kb_search。MCP stdio 工具：query_doc_meta、count_keyword、list_documents。
- 元数据与会话目录：SQLite 默认；可配置 MYSQL_URL。
- 检查点：AsyncSqliteSaver 默认；可选 REDIS_URL（额外安装 langgraph-checkpoint-redis，使用支持 JSON/Search 的 Redis）。
- 工具错误记录到日志，向用户返回可理解的错误；最多 4 个工具轮次后请求模型根据已有结果回答。

## 主要文件

- app/graph.py：ReAct 状态图、中断确认、工具白名单和预算。
- app/main.py：SSE、上传、会话与历史接口。
- app/repository.py：文档元数据、关键词片段统计和会话目录。
- app/llm.py：DeepSeek 与本地中文向量模型。
- app/rag/ingest.py：导入与旧块清理。
- app/tools/mcp_client.py、app/mcp_server.py：明确生命周期的 MCP 会话。
- web/：无构建步骤的响应式前端，安全的基础 Markdown 展示。

## 验证

~~~powershell
.\.venv\Scripts\python.exe -m pytest tests -q
~~~

浏览器实测覆盖真实 DeepSeek 回答、检索确认、来源展示、刷新恢复、检查点和手机布局。测试会使用临时 SQLite / Chroma，不污染正式数据。

## 简历表述须同步

现在是 DeepSeek + 本地中文 BGE；默认持久化为 SQLite，Redis/MySQL 是可选配置，不应描述成本机已经运行它们。evidence 用于来源展示，模型通过 ToolMessage 读取检索结果；关键词统计是「命中片段数」，并非出现次数。来源与提示约束用于降低幻觉，不能保证绝对正确。

边界：面向本机个人使用；无登录与多人权限管理。会话消息暂未裁剪，长会话需后续加入上下文预算。Chroma 与元数据更新不属于跨库原子事务，失败会反馈并可重建。扫描 PDF 需先做 OCR。历史检查点展示为摘要，浏览器执行记录是本次打开期间的 UI 事件。
