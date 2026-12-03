from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Mapping

from .models import ToolResult


SUPPORTED_EXAMPLES = (
    "Show database health",
    "Show active sessions",
    "Show blocking sessions",
    "Show session 412",
    "Show SQL details for SQL ID abc123",
    "Show the execution plan for SQL ID abc123",
    "Estimate completion time for SID 412 serial 19827 instance 1",
    "Show tablespaces above 80 percent",
    "Show recent Oracle errors",
    "Prepare kill session for SID 412 serial 19827 instance 1",
)


def unsupported_operation_response(operation: str) -> str:
    requested = operation or "requested operation"
    return (
        f"Blocked. {requested} is not an approved DBA Assistant action. "
        "It may make irreversible database changes or interrupt business work. "
        "Review status through the existing read-only dashboard pages instead. "
        "Any future operational tool requires security and DBA governance review."
    )


def unknown_intent_response() -> str:
    examples = "\n".join(f"- {example}" for example in SUPPORTED_EXAMPLES)
    return "I could not safely map this request to an approved DBA tool.\n\nSupported examples:\n" + examples


def format_tool_result(result: ToolResult | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(result, ToolResult):
        formatted = result.as_dict()
    else:
        formatted = dict(result)
    formatted.setdefault("observed_at", datetime.now(timezone.utc).isoformat())
    formatted.setdefault("data_source", "LOCAL RULE-BASED")
    formatted.setdefault("rows_returned", 0)
    formatted.setdefault("duration_seconds", 0.0)
    formatted.setdefault("limitations", [])
    formatted.setdefault("safety_level", "READ ONLY")
    return formatted


def explain_execution_plan(plan: Any, sql_statistics: Mapping[str, Any] | None = None) -> list[str]:
    """Return deterministic review prompts, never automatic tuning instructions."""
    if hasattr(plan, "columns") and "plan_table_output" in plan.columns:
        text = "\n".join(str(value) for value in plan["plan_table_output"].dropna().tolist())
    elif isinstance(plan, str):
        text = plan
    elif isinstance(plan, (list, tuple)):
        text = "\n".join(str(value) for value in plan)
    else:
        text = str(plan or "")
    upper = text.upper()
    stats = sql_statistics or {}
    suggestions: list[str] = []
    if "TABLE ACCESS FULL" in upper or "FULL SCAN" in upper:
        suggestions.append("Full scan detected; review its cost and object size. A full scan may be expensive for a large object.")
    if "NESTED LOOPS" in upper:
        suggestions.append("Nested loops detected; review outer-row cardinality because repeated lookups can grow with the outer row source.")
    if "HASH JOIN" in upper:
        suggestions.append("Hash join detected; it may suit larger row sets but can require memory or TEMP.")
    if re.search(r"\b(?:SORT|HASH)\b", upper) or "TEMP" in upper:
        suggestions.append("Sort/hash/temp operation detected; review work-area and TEMP usage.")
    if "PX " in upper or "PARALLEL" in upper:
        suggestions.append("Parallel execution detected; review its CPU, I/O, and concurrency impact.")
    estimated = stats.get("estimated_rows")
    actual = stats.get("actual_rows")
    if isinstance(estimated, (int, float)) and isinstance(actual, (int, float)):
        if max(estimated, actual) > 10 * max(1, min(estimated, actual)):
            suggestions.append("Estimated and actual rows differ by more than 10x; review cardinality-estimation risk.")
    if "PREDICATE INFORMATION" in upper:
        suggestions.append("Review predicate placement and selectivity; this display does not infer a new index.")
    buffer_gets = stats.get("buffer_gets")
    if isinstance(buffer_gets, (int, float)) and buffer_gets > 1_000_000:
        suggestions.append("High buffer gets reported; review logical I/O in the workload context.")
    disk_reads = stats.get("disk_reads")
    if isinstance(disk_reads, (int, float)) and disk_reads > 100_000:
        suggestions.append("High disk reads reported; review physical I/O and cache behavior.")
    if not suggestions:
        suggestions.append("No deterministic review rule matched this plan sample; validate with workload and object metadata.")
    return [f"Review suggestion, not an automatic change: {item}" for item in suggestions]