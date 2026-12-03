from __future__ import annotations

import re
from typing import Any, Mapping

import pandas as pd
import streamlit as st

from mock_data import collect_demo_metrics

from .models import AccountProfile
from .tool_registry import PROFILE_DISPLAY_LABELS, TOOL_REGISTRY


CATEGORY_ORDER = (
    "QUICK START",
    "DATABASE HEALTH",
    "SESSIONS & LOCKS",
    "SQL ANALYSIS",
    "PERFORMANCE & ETA",
    "STORAGE",
    "ALERTS & ERRORS",
    "SQL LAB",
    "OPERATOR ACTIONS",
    "SECURITY / LIMITATIONS",
)


def _demo_values(config: Mapping[str, Any]) -> dict[str, Any]:
    snapshot = collect_demo_metrics(dict(config))
    sessions = snapshot["metrics"]["session_details"]["data"]
    sql_rows = snapshot["metrics"]["sql_details"]["data"]
    eta_rows = snapshot["metrics"]["query_eta"]["data"]
    session = sessions[sessions["sid"] == 412].iloc[0].to_dict()
    eta = eta_rows.iloc[0].to_dict()
    sql_id = str(sql_rows.iloc[0]["sql_id"])
    return {
        "demo_sid": session["sid"],
        "demo_serial": session["serial_number"],
        "demo_instance": session["instance_id"],
        "demo_sql_id": sql_id,
        "demo_eta_sid": eta["sid"],
        "demo_eta_serial": eta["serial_number"],
        "demo_eta_instance": eta["instance_id"],
        "demo_sql": "SELECT order_id, status FROM synthetic_orders",
    }


def _profiles_text(definition) -> str:
    labels = [PROFILE_DISPLAY_LABELS[profile] for profile in AccountProfile if profile in definition.allowed_profiles]
    return " · ".join(labels) if labels else "No account profile allowed"


def _availability_text(definition, config: Mapping[str, Any]) -> tuple[str, str]:
    demo = "Yes · simulation only" if definition.available_in_demo else "No"
    real = "Yes" if definition.available_in_real else "No · prepare-only / unsupported"
    if definition.enabled_config_key and not bool(config.get(definition.enabled_config_key, False)):
        real = "Disabled by default in config.yaml"
    return demo, real


def get_help_commands(config: Mapping[str, Any], demo_mode: bool = False) -> list[dict[str, Any]]:
    replacements = _demo_values(config) if demo_mode else {
        "demo_sid": "412", "demo_serial": "19827", "demo_instance": "1",
        "demo_sql_id": "abc123", "demo_eta_sid": "412", "demo_eta_serial": "19827",
        "demo_eta_instance": "1", "demo_sql": "SELECT order_id FROM approved_schema.orders",
    }
    commands: list[dict[str, Any]] = []
    for tool_name, definition in TOOL_REGISTRY.items():
        if not definition.display_name or not definition.category:
            continue
        examples = tuple(example.format(**replacements) for example in definition.example_phrases)
        demo_available, real_available = _availability_text(definition, config)
        profile_text = _profiles_text(definition)
        primary_profile = next(
            (profile for profile in AccountProfile if profile in definition.allowed_profiles),
            None,
        )
        required_profile = PROFILE_DISPLAY_LABELS[primary_profile] if primary_profile else "None"
        if tool_name in {"get_database_health", "get_active_sessions", "get_blocking_sessions", "get_session_details", "get_sql_details", "get_display_cursor_plan", "get_query_eta", "get_tablespace_status", "get_recent_alerts"}:
            required_profile = PROFILE_DISPLAY_LABELS[AccountProfile.MONITORING]
            if AccountProfile.OPERATOR in definition.allowed_profiles:
                required_profile += " (Operator may read; Monitoring preferred)"
        if tool_name == "run_safe_select":
            required_profile = PROFILE_DISPLAY_LABELS[AccountProfile.SQL_LAB]
        if tool_name.startswith("execute_"):
            required_profile = PROFILE_DISPLAY_LABELS[AccountProfile.OPERATOR]
        if tool_name.startswith("prepare_"):
            required_profile = (
                f"{PROFILE_DISPLAY_LABELS[AccountProfile.MONITORING]} (prepare only) or "
                f"{PROFILE_DISPLAY_LABELS[AccountProfile.OPERATOR]}"
            )
        commands.append({
            "tool_name": tool_name,
            "display_name": definition.display_name,
            "description": definition.description,
            "category": definition.category,
            "examples": examples,
            "keywords": definition.keywords,
            "profiles": profile_text,
            "required_profile": required_profile,
            "risk": definition.risk_level.value + (" · ACTION" if not definition.read_only else " · READ ONLY"),
            "read_only": definition.read_only,
            "parameters": definition.required_parameters,
            "available_demo": demo_available,
            "available_real": real_available,
            "confirmation_required": definition.typed_confirmation_required,
            "preview_required": definition.preview_required,
            "demo_mode": demo_mode,
            "quick_start": definition.quick_start,
            "try_command": examples[0] if examples and not tool_name.startswith("execute_") else None,
        })
    return commands


def search_help_commands(commands: list[dict[str, Any]], search: str) -> list[dict[str, Any]]:
    terms = [term for term in re.split(r"\s+", search.strip().lower()) if term]
    if not terms:
        return commands
    filtered: list[dict[str, Any]] = []
    for command in commands:
        haystack = " ".join([
            command["display_name"],
            command["description"],
            command["category"],
            command["required_profile"],
            command["profiles"],
            command["risk"],
            command["tool_name"],
            *command["examples"],
            *command["keywords"],
            *command["parameters"],
        ]).lower()
        if all(term in haystack for term in terms):
            filtered.append(command)
    return filtered


def queue_assistant_command(command: str) -> None:
    """Stage text only. The Assistant requires a separate explicit Send click."""
    st.session_state["assistant_pending_command"] = command
    st.session_state["assistant_review_command"] = command
    st.session_state["active_page"] = "DBA Assistant"
    st.rerun()


def render_assistant_help(config: Mapping[str, Any], demo_mode: bool = False) -> None:
    st.title("DBA Assistant Command Center")
    st.caption("Learn what you can ask the Oracle DBA Assistant and which account profile is required.")
    if demo_mode:
        st.info("DEMO MODE · examples use synthetic IDs and never connect to Oracle.")
    query = st.text_input("Search commands...", key="assistant_help_search", placeholder="blocking, tablespace, SQL, session, ETA, health, plan, kill, error")
    commands = get_help_commands(config, demo_mode)
    matches = search_help_commands(commands, query)

    quick = [command for command in matches if command["quick_start"] and command["examples"]]
    if quick:
        with st.expander("QUICK START", expanded=not bool(query)):
            _render_command_cards(quick, config, key_prefix="quick_start")

    categorized: dict[str, list[dict[str, Any]]] = {}
    for command in matches:
        categorized.setdefault(command["category"], []).append(command)
    for category in CATEGORY_ORDER[1:-1]:
        items = categorized.get(category, [])
        if not items:
            continue
        with st.expander(category, expanded=bool(query)):
            _render_command_cards(items, config, key_prefix=category.lower().replace(" ", "_").replace("&", "and"))

    if not matches:
        st.info("No registered commands match that search. Try a keyword such as blocking, session, SQL, ETA, plan, storage, or alert.")

    with st.expander("SECURITY / LIMITATIONS", expanded=bool(query and any(term in query.lower() for term in ("security", "limit", "operator", "permission")))):
        st.markdown(
            "- Commands are mapped locally to a fixed registry; prompts are not sent to an LLM or external service.\n"
            "- Monitoring uses predefined read-only queries. SQL Lab accepts restricted SELECT only through its separate account.\n"
            "- Operator actions are allowlisted, config-gated, previewed, assessed, confirmed, revalidated, and audited.\n"
            "- Demo Mode uses synthetic data; simulated actions never execute Oracle commands.\n"
            "- Unsupported DDL, DML, PL/SQL, shell, host, and administrative requests are blocked."
        )


def _render_command_cards(
    commands: list[dict[str, Any]],
    config: Mapping[str, Any],
    *,
    key_prefix: str,
) -> None:
    for command in commands:
        with st.container(border=True):
            heading, badge = st.columns([4, 1])
            heading.markdown(f"**{command['display_name'].upper()}**")
            profile = command["required_profile"]
            color = "green" if profile.startswith("MONITORING") else "blue" if profile.startswith("SQL LAB") else "orange"
            badge.badge(profile, color=color, width="stretch")
            st.write(command["description"])
            st.caption(f"Category: {command['category']} · Risk: {command['risk']}")
            st.caption("Tool type: " + ("READ ONLY" if command["read_only"] else "ACTION"))
            st.caption(f"Demo Mode: {command['available_demo']} · Real Mode: {command['available_real']}")
            if command["parameters"]:
                st.caption("Required parameters: " + ", ".join(command["parameters"]))
            st.caption(
                f"Preview required: {'Yes' if command['preview_required'] else 'No'} · "
                f"Typed confirmation required: {'Yes' if command['confirmation_required'] else 'No'}"
            )
            if command["examples"]:
                st.markdown("**Try:** " + "  \n".join(f"`{example}`" for example in command["examples"]))
            else:
                st.caption("This is a continuation of the existing action preview; it is not entered as a chat command.")
            if command["try_command"]:
                st.button(
                    "TRY THIS COMMAND",
                    key=f"try_assistant_command_{key_prefix}_{command['tool_name']}",
                    icon=":material/arrow_forward:",
                    on_click=queue_assistant_command,
                    args=(command["try_command"],),
                )
            if command["tool_name"].startswith(("prepare_", "execute_")):
                st.warning("This example prepares an action only. Execution requires the existing preview, risk assessment, typed confirmation, acknowledgement and revalidation workflow.")