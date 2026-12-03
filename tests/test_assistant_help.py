import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from assistant.help import get_help_commands, search_help_commands
from assistant.intent_parser import parse_intent
from assistant.tool_registry import INTENT_TO_TOOL, TOOL_REGISTRY
from monitoring.database_monitor import load_config


class AssistantHelpTests(unittest.TestCase):
    def test_help_commands_are_generated_from_registered_tools(self):
        commands = get_help_commands(load_config()["assistant"], demo_mode=True)
        names = {command["tool_name"] for command in commands}
        self.assertEqual(names, {name for name, tool in TOOL_REGISTRY.items() if tool.display_name and tool.category})
        for command in commands:
            with self.subTest(tool=command["tool_name"]):
                self.assertTrue(command["display_name"])
                self.assertTrue(command["description"])
                self.assertTrue(command["category"])
                self.assertIn(command["risk"].split(" · ")[0], {"LOW", "MEDIUM", "HIGH"})
                self.assertIn("READ ONLY" in command["risk"] or "ACTION" in command["risk"], (True,))
                self.assertIsInstance(command["parameters"], tuple)
                self.assertIsInstance(command["available_demo"], str)
                self.assertIsInstance(command["available_real"], str)
                self.assertIsInstance(command["confirmation_required"], bool)

    def test_search_covers_command_purpose_keywords_profile_and_category(self):
        commands = get_help_commands(load_config()["assistant"], demo_mode=False)
        self.assertIn("get_blocking_sessions", {item["tool_name"] for item in search_help_commands(commands, "blocking")})
        self.assertIn("get_tablespace_status", {item["tool_name"] for item in search_help_commands(commands, "storage")})
        self.assertIn("run_safe_select", {item["tool_name"] for item in search_help_commands(commands, "SQL LAB")})
        self.assertIn("execute_kill_session", {item["tool_name"] for item in search_help_commands(commands, "OPERATOR")})
        self.assertIn("get_query_eta", {item["tool_name"] for item in search_help_commands(commands, "PERFORMANCE & ETA")})

    def test_demo_examples_use_real_synthetic_ids_and_match_parser(self):
        commands = get_help_commands(load_config()["assistant"], demo_mode=True)
        demo_sql_ids = {"demo8a1b2c3d", "democ8d9e0f1", "demo4e5f6a7b", "demo2a3b4c5d"}
        for command in commands:
            if command["tool_name"] == "get_sql_details":
                self.assertTrue(any(sql_id in example for sql_id in demo_sql_ids for example in command["examples"]))
            if command["tool_name"] in {"execute_kill_session", "execute_cancel_sql"}:
                continue
            for example in command["examples"]:
                with self.subTest(tool=command["tool_name"], example=example):
                    parsed = parse_intent(example)
                    self.assertEqual(INTENT_TO_TOOL.get(parsed.intent.value), command["tool_name"])

    def test_help_renders_in_real_and_demo_modes_without_oracle(self):
        source = "from assistant.help import render_assistant_help\nfrom monitoring.database_monitor import load_config\nrender_assistant_help(load_config()['assistant'], demo_mode=DEMO)"
        for demo in (False, True):
            script = source.replace("DEMO", repr(demo))
            app = AppTest.from_string(script).run(timeout=20)
            self.assertFalse(app.exception, [str(item.value) for item in app.exception])
            self.assertTrue(any("DBA Assistant Command Center" in str(item.value) for item in app.title))

    def test_try_stages_and_navigates_without_calling_assistant_tool(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
        with patch("assistant.ui._handle_request", side_effect=AssertionError("TRY executed a tool")) as handler:
            app.run(timeout=20)
            app.button(key="launch_demo_mode").click().run(timeout=20)
            app.radio(key="active_page").set_value("Assistant Help").run(timeout=20)
            app.button(key="try_assistant_command_quick_start_get_blocking_sessions").click().run(timeout=20)
        self.assertFalse(app.exception, [str(item.value) for item in app.exception])
        self.assertEqual(app.session_state["active_page"], "DBA Assistant")
        self.assertEqual(app.session_state["assistant_pending_command"], "Show blocking sessions")
        self.assertNotIn("assistant_action_preview", app.session_state)
        handler.assert_not_called()


if __name__ == "__main__":
    unittest.main()