from typing import Annotated, Optional, TypedDict
from langgraph.graph.message import add_messages

class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    evidence: list
    plan: Optional[list]
    approved: Optional[str]
    tool_rounds: int
