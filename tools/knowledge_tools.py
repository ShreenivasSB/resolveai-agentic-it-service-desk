"""Level 1 read-only knowledge base retrieval tool wrapping Agentic RAG."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from rag.retrieval import retrieve_with_agentic_rag
from tools.base import ToolResult, execute_tool_with_audit


class KnowledgeSearchInput(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    category: Optional[str] = None
    top_k: int = Field(default=3, ge=1, le=8)


def search_knowledge_base(
    query: str,
    category: str | None = None,
    top_k: int = 3,
    *,
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "diagnostics",
    db_url: str | None = None,
    chroma_dir: str | None = None,
) -> ToolResult:
    """Search synthetic IT troubleshooting & policy docs via Agentic RAG."""
    inp = KnowledgeSearchInput(query=query, category=category, top_k=top_k)

    def _run():
        rag_result = retrieve_with_agentic_rag(
            inp.query,
            category=inp.category,
            top_k=inp.top_k,
            chroma_dir=chroma_dir,
        )
        return {
            **rag_result,
            "_tool_message": (
                f"Retrieved {len(rag_result['chunks'])} KB chunks "
                f"(sufficient_evidence={rag_result['sufficient_evidence']}, "
                f"retries={rag_result['rag_retries_used']})."
            ),
        }

    return execute_tool_with_audit(
        tool_name="search_knowledge_base",
        input_model=inp,
        handler=_run,
        incident_id=incident_id,
        workflow_id=workflow_id,
        node_name=node_name,
        db_url=db_url,
    )
