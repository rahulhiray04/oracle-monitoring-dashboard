import unittest

from assistant.models import AccountProfile
from assistant.tool_registry import TOOL_REGISTRY, get_tool_definition


class ToolRegistryTests(unittest.TestCase):
    def test_registry_is_immutable_and_has_no_generic_execution_tool(self):
        with self.assertRaises(TypeError):
            TOOL_REGISTRY["execute_sql"] = TOOL_REGISTRY["get_database_health"]
        self.assertIsNone(get_tool_definition("execute_sql"))
        self.assertIsNone(get_tool_definition("run_admin_sql"))
        self.assertIsNone(get_tool_definition("execute_ddl"))

    def test_sensitive_tools_declare_required_guards(self):
        definition = TOOL_REGISTRY["execute_kill_session"]
        self.assertEqual(definition.allowed_profiles, frozenset({AccountProfile.OPERATOR}))
        self.assertTrue(definition.preview_required)
        self.assertTrue(definition.typed_confirmation_required)
        self.assertTrue(definition.revalidation_required)
        self.assertTrue(definition.audit_required)
        self.assertEqual(definition.enabled_config_key, "enable_kill_session")


if __name__ == "__main__":
    unittest.main()