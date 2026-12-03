from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


class AccountProfile(str, Enum):
    MONITORING = "MONITORING"
    SQL_LAB = "SQL_LAB"
    OPERATOR = "OPERATOR"


class AssistantIntent(str, Enum):
    DATABASE_HEALTH = "DATABASE_HEALTH"
    ACTIVE_SESSIONS = "ACTIVE_SESSIONS"
    BLOCKING_SESSIONS = "BLOCKING_SESSIONS"
    SESSION_DETAILS = "SESSION_DETAILS"
    SQL_DETAILS = "SQL_DETAILS"
    DISPLAY_CURSOR_PLAN = "DISPLAY_CURSOR_PLAN"
    QUERY_ETA = "QUERY_ETA"
    TABLESPACE_STATUS = "TABLESPACE_STATUS"
    RECENT_ALERTS = "RECENT_ALERTS"
    RUN_SAFE_SELECT = "RUN_SAFE_SELECT"
    PREPARE_KILL_SESSION = "PREPARE_KILL_SESSION"
    EXECUTE_KILL_SESSION = "EXECUTE_KILL_SESSION"
    PREPARE_CANCEL_SQL = "PREPARE_CANCEL_SQL"
    EXECUTE_CANCEL_SQL = "EXECUTE_CANCEL_SQL"
    UNKNOWN = "UNKNOWN"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class IntentRequest:
    intent: AssistantIntent
    parameters: Mapping[str, Any] = field(default_factory=dict)
    missing_parameters: tuple[str, ...] = ()
    unsupported_operation: str | None = None

    @property
    def summary(self) -> str:
        if self.intent is AssistantIntent.UNKNOWN:
            return "Unmapped request; request text omitted from history."
        identifiers = ", ".join(f"{key}={value}" for key, value in self.parameters.items())
        return f"{self.intent.value}" + (f" ({identifiers})" if identifiers else "")


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    allowed_profiles: frozenset[AccountProfile]
    read_only: bool
    risk_level: RiskLevel
    required_parameters: tuple[str, ...] = ()
    preview_required: bool = False
    typed_confirmation_required: bool = False
    revalidation_required: bool = False
    audit_required: bool = False
    demo_behavior: str = "synthetic read-only result"
    timeout_seconds: int = 15
    maximum_rows: int = 500
    enabled_config_key: str | None = None
    display_name: str = ""
    category: str = ""
    example_phrases: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    quick_start: bool = False
    available_in_demo: bool = True
    available_in_real: bool = True


@dataclass(frozen=True)
class ExecutionContext:
    selected_profile: AccountProfile
    profile_connected: bool
    demo_mode: bool
    profile_database_identity: Mapping[str, Any] | None
    active_database_identity: Mapping[str, Any] | None
    request_timestamp: float
    request_expires_at: float
    required_fields_present: bool = True


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    message: str
    data: Any = None
    warning: str | None = None
    data_source: str = "LOCAL RULE-BASED"
    database: str | None = None
    instance_scope: str | None = None
    observed_at: str | None = None
    rows_returned: int = 0
    duration_seconds: float = 0.0
    limitations: tuple[str, ...] = ()
    missing_privilege: str | None = None
    safety_level: str = "READ ONLY"

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "data": self.data,
            "warning": self.warning,
            "data_source": self.data_source,
            "database": self.database,
            "instance_scope": self.instance_scope,
            "observed_at": self.observed_at,
            "rows_returned": self.rows_returned,
            "duration_seconds": self.duration_seconds,
            "limitations": list(self.limitations),
            "missing_privilege": self.missing_privilege,
            "safety_level": self.safety_level,
        }