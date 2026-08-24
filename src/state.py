from typing import TypedDict, Optional, Any, Dict, List

class AgentState(TypedDict):
    question: str
    schema: str
    query: Optional[str]
    result: Optional[Any]
    error: Optional[str]
    attempts: int
    answer: Optional[str]
