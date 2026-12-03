from __future__ import annotations

import re

from .models import AssistantIntent, IntentRequest


_SID = re.compile(r"\b(?:sid|session(?:\s+id)?)\s*(?:=|:)?\s*(\d+)\b", re.IGNORECASE)
_SERIAL = re.compile(r"\bserial(?:\s*(?:number|no\.?))?\s*(?:#|=|:)?\s*(\d+)\b", re.IGNORECASE)
_INSTANCE = re.compile(r"\b(?:instance|inst(?:_id)?)\s*(?:=|:|#)?\s*(\d+)\b|,@(\d+)\b", re.IGNORECASE)
_SQL_ID = re.compile(r"\bsql\s*id\s*(?:=|:)?\s*([a-z0-9]{1,13})\b", re.IGNORECASE)
_TABLESPACE_THRESHOLD = re.compile(r"\b(?:above|over|greater than|more than)\s+(\d{1,3})(?:\s*%)?", re.IGNORECASE)
_UNSUPPORTED = re.compile(
    r"\b(drop\s+tablespace|drop\s+user|drop\s+table|shutdown|startup|truncate|"
    r"create\s+user|alter\s+user|grant\s+|revoke\s+|alter\s+system|flush\s+shared\s+pool)\b",
    re.IGNORECASE,
)


def _parameters(text: str) -> dict[str, int | str]:
    parameters: dict[str, int | str] = {}
    sid = _SID.search(text)
    serial = _SERIAL.search(text)
    instance = _INSTANCE.search(text)
    sql_id = _SQL_ID.search(text)
    if sid:
        parameters["sid"] = int(sid.group(1))
    if serial:
        parameters["serial_number"] = int(serial.group(1))
    if instance:
        parameters["instance_id"] = int(instance.group(1) or instance.group(2))
    if sql_id:
        parameters["sql_id"] = sql_id.group(1).lower()
    return parameters


def parse_intent(text: str) -> IntentRequest:
    normalized = str(text or "").strip()
    lowered = normalized.lower()
    if not normalized:
        return IntentRequest(AssistantIntent.UNKNOWN)

    unsupported = _UNSUPPORTED.search(normalized)
    if unsupported:
        return IntentRequest(AssistantIntent.UNKNOWN, unsupported_operation=unsupported.group(1).upper())

    parameters = _parameters(normalized)
    intent: AssistantIntent
    if re.match(r"\s*(?:select|with)\b", normalized, re.IGNORECASE):
        intent = AssistantIntent.RUN_SAFE_SELECT
        parameters["sql"] = normalized
    elif re.search(r"\b(?:confirm|execute)\s+(?:the\s+)?kill\b", lowered):
        intent = AssistantIntent.EXECUTE_KILL_SESSION
    elif re.search(r"\b(?:confirm|execute)\s+(?:the\s+)?cancel\s+sql\b", lowered):
        intent = AssistantIntent.EXECUTE_CANCEL_SQL
    elif re.search(r"\b(?:prepare|preview|kill|terminate|disconnect)\b.*\b(?:session|sid)\b", lowered):
        intent = AssistantIntent.PREPARE_KILL_SESSION
    elif re.search(r"\b(?:prepare|preview|cancel)\b.*\bsql\b", lowered) and parameters.get("sid") is not None:
        intent = AssistantIntent.PREPARE_CANCEL_SQL
    elif re.search(r"\b(?:cancel|interrupt)\s+(?:the\s+)?sql\b", lowered) and parameters.get("sid") is not None:
        intent = AssistantIntent.PREPARE_CANCEL_SQL
    elif re.search(r"\b(?:eta|completion time|time remaining|how long left|estimate.*finish)\b", lowered):
        intent = AssistantIntent.QUERY_ETA
    elif re.search(r"\b(?:execution plan|cursor plan|explain.*plan|plan.*sql)\b", lowered):
        intent = AssistantIntent.DISPLAY_CURSOR_PLAN
    elif parameters.get("sql_id") is not None and re.search(r"\b(?:details|statistics|information|show|explain)\b", lowered):
        intent = AssistantIntent.SQL_DETAILS
    elif re.search(r"\b(?:blocking sessions|blockers|blocking chain|who is blocking|show blockers)\b", lowered):
        intent = AssistantIntent.BLOCKING_SESSIONS
    elif re.search(r"\b(?:tablespaces?|storage)\b", lowered):
        intent = AssistantIntent.TABLESPACE_STATUS
        threshold = _TABLESPACE_THRESHOLD.search(normalized)
        if threshold:
            percent = int(threshold.group(1))
            if 0 <= percent <= 100:
                parameters["minimum_percent"] = percent
    elif re.search(r"\b(?:recent errors|recent alerts|oracle errors|alert log|show alerts)\b", lowered):
        intent = AssistantIntent.RECENT_ALERTS
    elif re.search(r"\b(?:active sessions|show sessions|session list|list sessions)\b", lowered):
        intent = AssistantIntent.ACTIVE_SESSIONS
    elif re.search(r"\b(?:session details|show session|inspect session)\b", lowered) and parameters.get("sid") is not None:
        intent = AssistantIntent.SESSION_DETAILS
    elif re.search(r"\b(?:health|database status|database health|show database|show health)\b", lowered):
        intent = AssistantIntent.DATABASE_HEALTH
    elif re.search(r"\b(?:run|execute)\s+(?:a\s+)?(?:controlled\s+)?select\b", lowered):
        intent = AssistantIntent.RUN_SAFE_SELECT
    else:
        return IntentRequest(AssistantIntent.UNKNOWN, parameters)

    missing: tuple[str, ...] = ()
    if intent in {AssistantIntent.PREPARE_KILL_SESSION, AssistantIntent.PREPARE_CANCEL_SQL,
                  AssistantIntent.EXECUTE_KILL_SESSION, AssistantIntent.EXECUTE_CANCEL_SQL}:
        missing = tuple(key for key in ("sid", "serial_number", "instance_id") if key not in parameters)
    elif intent in {AssistantIntent.SQL_DETAILS, AssistantIntent.DISPLAY_CURSOR_PLAN} and "sql_id" not in parameters:
        missing = ("sql_id",)
    elif intent is AssistantIntent.SESSION_DETAILS and "sid" not in parameters:
        missing = ("sid",)
    elif intent is AssistantIntent.QUERY_ETA:
        missing = tuple(key for key in ("sid", "serial_number", "instance_id") if key not in parameters)

    return IntentRequest(intent, parameters, missing)