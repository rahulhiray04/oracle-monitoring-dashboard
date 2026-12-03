import unittest
from unittest.mock import Mock, patch

import pandas as pd

from monitoring.database_monitor import (
    QUERY_REGISTRY,
    collect_metrics,
    execute_query,
    fetch_metric,
    get_query_sql,
    load_config,
)


class DatabaseMonitorTests(unittest.TestCase):
    def test_registry_contains_only_nonempty_read_only_queries(self):
        self.assertEqual(len(QUERY_REGISTRY), 18)
        for name in QUERY_REGISTRY:
            with self.subTest(query=name):
                self.assertTrue(get_query_sql(name).lstrip().upper().startswith(("SELECT", "WITH")))

    def test_unknown_query_is_rejected_without_using_connection(self):
        connection = Mock()
        result = execute_query(connection, "browser_supplied_sql")
        self.assertFalse(result["ok"])
        connection.cursor.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Unknown"):
            get_query_sql("browser_supplied_sql")

    def test_query_result_is_a_dataframe_and_cursor_is_closed(self):
        connection = Mock()
        cursor = Mock()
        cursor.description = [("SID",), ("USERNAME",)]
        cursor.fetchall.return_value = [(7, "APP_USER")]
        connection.cursor.return_value = cursor
        result = execute_query(connection, "active_sessions")
        self.assertTrue(result["ok"])
        self.assertIsInstance(result["data"], pd.DataFrame)
        self.assertEqual(list(result["data"].columns), ["sid", "username"])
        cursor.close.assert_called_once()

    def test_permission_error_is_metric_scoped_and_sanitized(self):
        connection = Mock()
        cursor = Mock()
        cursor.execute.side_effect = Exception("ORA-00942: object secret is inaccessible")
        connection.cursor.return_value = cursor
        result = execute_query(connection, "active_sessions")
        self.assertFalse(result["ok"])
        self.assertTrue(result["permission_problem"])
        self.assertIn("ORA-00942", result["error"])
        self.assertNotIn("object secret", result["error"])
        self.assertEqual(result["expected_views"], ["GV$SESSION"])
        cursor.close.assert_called_once()

    def test_unknown_parameters_are_rejected(self):
        connection = Mock()
        result = execute_query(connection, "active_sessions", {"sql": "DROP TABLE x"})
        self.assertFalse(result["ok"])
        connection.cursor.assert_not_called()

    def test_fetch_metric_closes_its_connection(self):
        connection = Mock()
        cursor = Mock()
        cursor.description = [("SID",)]
        cursor.fetchall.return_value = [(10,)]
        connection.cursor.return_value = cursor
        details = {
            "host": "db.example.net",
            "port": 1521,
            "service_name": "ORCLPDB1",
            "username": "monitor",
            "password": "session-secret",
        }
        with patch("monitoring.database_monitor.create_connection", return_value=connection):
            result = fetch_metric(details, "active_sessions")
        self.assertTrue(result["ok"])
        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    def test_batch_continues_after_one_missing_privilege(self):
        connection = Mock()
        cursor = Mock()
        cursor.description = [("VALUE",)]
        cursor.fetchall.return_value = [(1,)]
        cursor.execute.side_effect = [Exception("ORA-01031: access denied")] + [None] * (len(QUERY_REGISTRY) - 1)
        connection.cursor.return_value = cursor
        details = {
            "host": "db.example.net",
            "port": 1521,
            "service_name": "ORCLPDB1",
            "username": "monitor",
            "password": "session-secret",
        }
        with patch("monitoring.database_monitor.create_connection", return_value=connection):
            batch = collect_metrics(details, load_config())
        self.assertTrue(batch["connection_ok"])
        self.assertFalse(batch["metrics"]["database_info"]["ok"])
        self.assertTrue(batch["metrics"]["overview_metrics"]["ok"])
        self.assertTrue(batch["metrics"]["active_sessions"]["ok"])
        self.assertTrue(batch["metrics"]["database_info"]["permission_problem"])
        self.assertEqual(cursor.close.call_count, len(QUERY_REGISTRY))
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()