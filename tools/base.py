"""Shared Pydantic schemas, execution wrapper, timeout handling, and audit logging for tools."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any, Callable, TypeVar

from pydantic import BaseModel, Field

from core.config import get_settings
from core.evaluation_budget import active_budget
from core.logging_config import get_logger, sanitize_dict
from core.security import ALLOWED_DIAGNOSTIC_TOOLS, ALLOWED_REMEDIATION_TOOLS, is_tool_allowlisted
from database.connection import db_session
from database.models import AuditLog, ToolExecutionLog
from simulation.environment import get_fault_config

logger = get_logger("resolveai.tools")

TInput = TypeVar("TInput", bound=BaseModel)


class ToolResult(BaseModel):
    """Standard structured output returned by all ResolveAI tools."""

    tool_name: str
    status: str = Field(description="success | failed | blocked | timeout")
    data: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    duration_ms: float = 0.0
    error: str | None = None


def execute_tool_with_audit(
    *,
    tool_name: str,
    input_model: BaseModel,
    handler: Callable[[], dict[str, Any]],
    incident_id: int | None = None,
    workflow_id: str = "direct",
    node_name: str = "tool",
    actor_id: str = "ResolveAI-Agent",
    actor_role: str = "agent",
    is_write_operation: bool = False,
    db_url: str | None = None,
) -> ToolResult:
    """Execute an allowlisted tool with timeout, fault injection, sanitization, and DB audit."""
    start = time.perf_counter()
    sanitized_args = sanitize_dict(input_model.model_dump())

    if not is_tool_allowlisted(tool_name):
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        return ToolResult(
            tool_name=tool_name,
            status="blocked",
            message=f"Tool '{tool_name}' is not allowlisted.",
            duration_ms=duration_ms,
            error="TOOL_NOT_ALLOWLISTED",
        )

    faults = get_fault_config()
    cfg = get_settings()
    budget = active_budget.get()
    if (budget and tool_name in (ALLOWED_DIAGNOSTIC_TOOLS | ALLOWED_REMEDIATION_TOOLS)
            and not budget.admit("tools")):
        result = ToolResult(tool_name=tool_name, status="blocked", error="EVALUATION_BUDGET_EXHAUSTED",
                            message="Evaluation budget exhausted before running the tool.")
        _persist_tool_log(result, sanitized_args, incident_id, workflow_id, node_name, actor_id, actor_role,
                          is_write_operation, db_url)
        return result

    if tool_name in faults.timeout_tools:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        result = ToolResult(
            tool_name=tool_name,
            status="timeout",
            message=f"Simulated timeout in {tool_name} after {cfg.tool_timeout_seconds}s.",
            duration_ms=duration_ms,
            error="TOOL_TIMEOUT",
        )
        _persist_tool_log(
            result, sanitized_args, incident_id, workflow_id, node_name, actor_id, actor_role, is_write_operation, db_url
        )
        return result

    if tool_name in faults.fail_tools:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        result = ToolResult(
            tool_name=tool_name,
            status="failed",
            message=f"Simulated execution failure in {tool_name}.",
            duration_ms=duration_ms,
            error="SIMULATED_TOOL_FAILURE",
        )
        _persist_tool_log(
            result, sanitized_args, incident_id, workflow_id, node_name, actor_id, actor_role, is_write_operation, db_url
        )
        return result

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(handler)
            payload = future.result(timeout=cfg.tool_timeout_seconds)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        status = str(payload.pop("_tool_status", "success"))
        message = str(payload.pop("_tool_message", f"{tool_name} completed."))
        error = payload.pop("_tool_error", None)
        result = ToolResult(
            tool_name=tool_name,
            status=status,
            data=payload,
            message=message,
            duration_ms=duration_ms,
            error=error,
        )
    except FuturesTimeoutError:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        result = ToolResult(
            tool_name=tool_name,
            status="timeout",
            message=f"{tool_name} exceeded timeout of {cfg.tool_timeout_seconds}s.",
            duration_ms=duration_ms,
            error="TOOL_TIMEOUT",
        )
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        result = ToolResult(
            tool_name=tool_name,
            status="failed",
            message=f"{tool_name} raised error: {exc}",
            duration_ms=duration_ms,
            error=type(exc).__name__,
        )

    _persist_tool_log(
        result, sanitized_args, incident_id, workflow_id, node_name, actor_id, actor_role, is_write_operation, db_url
    )
    return result


def _persist_tool_log(
    result: ToolResult,
    sanitized_args: dict[str, Any],
    incident_id: int | None,
    workflow_id: str,
    node_name: str,
    actor_id: str,
    actor_role: str,
    is_write_operation: bool,
    db_url: str | None,
) -> None:
    logger.info(
        "Tool executed",
        extra={
            "structured": {
                "tool_name": result.tool_name,
                "status": result.status,
                "duration_ms": result.duration_ms,
                "incident_id": incident_id,
                "workflow_id": workflow_id,
            }
        },
    )
    if incident_id is None:
        return
    try:
        with db_session(db_url) as session:
            session.add(
                ToolExecutionLog(
                    incident_id=incident_id,
                    workflow_id=workflow_id,
                    node_name=node_name,
                    tool_name=result.tool_name,
                    sanitized_args_json=json.dumps(sanitized_args, default=str),
                    status=result.status,
                    output_json=json.dumps(sanitize_dict(result.data), default=str),
                    duration_ms=result.duration_ms,
                    error_message=result.error or (result.message if result.status != "success" else None),
                )
            )
            if is_write_operation:
                session.add(
                    AuditLog(
                        event_type="tool_write_execution",
                        actor_id=actor_id,
                        actor_role=actor_role,
                        incident_id=incident_id,
                        action=result.tool_name,
                        target=str(sanitized_args),
                        decision="allowed" if result.status == "success" else result.status,
                        details_json=json.dumps({"message": result.message, "error": result.error}),
                    )
                )
    except Exception as exc:
        logger.warning("Failed to persist tool log", extra={"structured": {"error": str(exc)}})
