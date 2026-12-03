import unittest

from assistant.tool_executor import revalidate_target


class ActionRevalidationTests(unittest.TestCase):
    def setUp(self):
        self.target = {"sid": 412, "serial_number": 19827, "instance_id": 1, "username": "APP_USER", "session_type": "USER", "program": "JDBC", "module": "orders", "sql_id": "abc123", "status": "ACTIVE"}
        self.database = {"database_name": "DB1", "database_unique_name": "DB1", "service_name": "PDB1"}
        self.preview = {"target": dict(self.target)}

    def test_same_target_and_database_are_accepted(self):
        self.assertTrue(revalidate_target(self.preview, self.target, self.database, self.database)[0])

    def test_reused_sid_changed_identifiers_database_or_missing_target_are_rejected(self):
        for key, value in (("serial_number", 2), ("instance_id", 2), ("username", "OTHER"), ("sql_id", "newid")):
            changed = dict(self.target, **{key: value})
            with self.subTest(key=key):
                self.assertFalse(revalidate_target(self.preview, changed, self.database, self.database)[0])
        other_db = dict(self.database, database_unique_name="OTHER")
        self.assertFalse(revalidate_target(self.preview, self.target, self.database, other_db)[0])
        self.assertFalse(revalidate_target(self.preview, None, self.database, self.database)[0])

    def test_own_connection_is_rejected(self):
        self.assertFalse(revalidate_target(self.preview, dict(self.target, is_own_connection=True), self.database, self.database)[0])


if __name__ == "__main__":
    unittest.main()