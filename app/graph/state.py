from typing import TypedDict, Annotated, Sequence, Optional

from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage


class GraphState(TypedDict, total=False):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    thread_id: str
    question: str
    category: Optional[str]
    retrieved_docs: list[dict]
    attempt_count: int
    answer: str
    citations: list[dict]
    status: str
    safety_categories: list[str]
