import asyncio
import json
from pathlib import Path
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from app import config
from app.graph import build_graph
from app.rag import ingest

class FakeModel:
    def bind_tools(self, tools):
        return self
    async def ainvoke(self, messages):
        last = messages[-1]
        if isinstance(last, HumanMessage):
            return AIMessage(content='', tool_calls=[{'name':'echo','args':{'value':'ok'},'id':'call-test','type':'tool_call'}])
        return AIMessage(content='完成：' + str(last.content))

@tool
def echo(value: str) -> str:
    """Return the supplied value."""
    return value


def test_resume_cancel_then_continue(tmp_path):
    async def run():
        async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'checkpoints.db')) as cp:
            graph=build_graph([echo], cp, llm=FakeModel())
            cfg={'configurable':{'thread_id':'test'}, 'recursion_limit':40}
            payload={'messages':[HumanMessage(content='first')], 'evidence':[], 'tool_rounds':0}
            await graph.ainvoke(payload,cfg)
            snapshot=await graph.aget_state(cfg)
            assert snapshot.next == ('gate',)
            assert snapshot.tasks[0].interrupts[0].value['plan'][0]['tool']=='echo'
            cancelled=await graph.ainvoke(Command(resume='no'),cfg)
            calls=cancelled['messages'][1].tool_calls
            responses=[m.tool_call_id for m in cancelled['messages'] if m.type=='tool']
            assert all(c['id'] in responses for c in calls)
            await graph.ainvoke({'messages':[HumanMessage(content='again')], 'evidence':[], 'tool_rounds':0},cfg)
            # Reload the compiled graph using the same durable checkpoint backend.
            resumed_graph=build_graph([echo], cp, llm=FakeModel())
            answer=await resumed_graph.ainvoke(Command(resume='yes'),cfg)
            assert answer['messages'][-1].content=='完成：ok'
            assert not (await resumed_graph.aget_state(cfg)).next
            history=[s async for s in resumed_graph.aget_state_history(cfg)]
            assert len(history)>=5
    asyncio.run(run())


def test_markdown_fences_and_heading(tmp_path):
    source=tmp_path/'sample.md'
    source.write_text('# Root\nintro\n## Child\ntext\n\u0060\u0060\u0060python\n# code comment\n\u0060\u0060\u0060\n',encoding='utf8')
    parts=ingest.parse_markdown(source)
    assert len(parts)==2
    assert parts[1]['locator']=='heading=Root / Child'
    assert '# code comment' in parts[1]['text']
    assert '## Child' in parts[1]['text']


def test_reingest_removes_stale_vectors(tmp_path,monkeypatch):
    import chromadb
    collection=chromadb.PersistentClient(path=str(tmp_path/'chroma')).get_or_create_collection('test')
    class Embeddings:
        def embed_documents(self,texts):
            return [[1.0,0.0,0.0] for _ in texts]
    saves=[]
    monkeypatch.setattr(ingest,'get_collection',lambda:collection)
    monkeypatch.setattr(ingest,'get_embeddings',lambda:Embeddings())
    monkeypatch.setattr(ingest.repository,'save_document',lambda *args:saves.append(args))
    source=tmp_path/'sample.txt'
    source.write_text('a'*1500,encoding='utf8')
    first=ingest.ingest_file(source)
    assert collection.count()==first['chunks']>1
    source.write_text('short',encoding='utf8')
    second=ingest.ingest_file(source)
    assert second['doc_id']==first['doc_id']
    assert collection.count()==1
    assert len(saves)==2
