import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from db.connection import build_dsn, create_connection, sanitize_oracle_error, test_connection, validate_port


class ConnectionTests(unittest.TestCase):
    def test_build_dsn_uses_service_name(self):
        with patch("db.connection.oracledb.makedsn", return_value="dsn-value") as make_dsn:
            result = build_dsn(" db.example.net ", 1521, " ORCLPDB1 ")
        self.assertEqual(result, "dsn-value")
        make_dsn.assert_called_once_with("db.example.net", 1521, service_name="ORCLPDB1")

    def test_build_dsn_rejects_invalid_port(self):
        with self.assertRaisesRegex(ValueError, "Port"):
            build_dsn("db.example.net", 65536, "ORCLPDB1")

    def test_validate_port_rejects_fractional_and_boolean_values(self):
        for value in (1521.5, True, 0, 65536, "not-a-port"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Port"):
                validate_port(value)

    def test_create_connection_uses_thin_mode_and_timeout(self):
        with (
            patch("db.connection.oracledb.is_thin_mode", return_value=True),
            patch("db.connection.oracledb.makedsn", return_value="dsn-value"),
            patch("db.connection.oracledb.connect", return_value="connection") as connect,
        ):
            result = create_connection("db.example.net", 1521, "ORCLPDB1", "monitor", "session-secret")
        self.assertEqual(result, "connection")
        connect.assert_called_once_with(
            user="monitor",
            password="session-secret",
            dsn="dsn-value",
            tcp_connect_timeout=5,
            program="OracleMonitoringDashboard",
        )

    def test_successful_test_closes_cursor_and_connection(self):
        connection = Mock()
        cursor = Mock()
        cursor.fetchone.return_value = ("ORCL", "ORCLPDB1", "ORCL1")
        connection.cursor.return_value = cursor
        details = {
            "host": "db.example.net",
            "port": 1521,
            "service_name": "ORCLPDB1",
            "username": "monitor",
            "password": "session-secret",
        }
        with patch("db.connection.create_connection", return_value=connection):
            result = test_connection(details)
        self.assertEqual(result["database_name"], "ORCL")
        self.assertTrue(result["ok"])
        self.assertNotIn("password", result)
        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    def test_failed_connection_error_does_not_echo_password(self):
        secret = "NeverEcho-123"
        with patch("db.connection.create_connection", side_effect=Exception(f"ORA-01017: {secret}")):
            result = test_connection({
                "host": "db.example.net",
                "port": 1521,
                "service_name": "ORCLPDB1",
                "username": "monitor",
                "password": secret,
            })
        self.assertFalse(result["ok"])
        self.assertIn("ORA-01017", result["error"])
        self.assertNotIn(secret, str(result))

    def test_cursor_failure_still_closes_cursor_and_connection(self):
        connection = Mock()
        cursor = Mock()
        cursor.execute.side_effect = Exception("ORA-01031: access denied")
        connection.cursor.return_value = cursor
        details = {
            "host": "db.example.net",
            "port": 1521,
            "service_name": "ORCLPDB1",
            "username": "monitor",
            "password": "session-secret",
        }
        with patch("db.connection.create_connection", return_value=connection):
            result = test_connection(details)
        self.assertFalse(result["ok"])
        self.assertIn("privilege", result["error"])
        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    def test_sanitized_unknown_error_does_not_expose_driver_text(self):
        message = sanitize_oracle_error(Exception("socket details and NeverEcho-123"))
        self.assertNotIn("NeverEcho-123", message)
        self.assertNotIn("socket details", message)

    def test_numeric_driver_error_code_maps_to_specific_sanitized_message(self):
        error = Exception(SimpleNamespace(code=1031, message="ORA-01031: secret details"))
        message = sanitize_oracle_error(error)
        self.assertIn("ORA-01031", message)
        self.assertIn("privilege", message)
        self.assertNotIn("secret details", message)

    def test_requested_connection_error_categories_are_sanitized(self):
        cases = {
            "ORA-12154": "resolve the service identifier",
            "ORA-12514": "does not recognize this service name",
            "ORA-12541": "listener is unavailable",
            "DPY-6005": "could not establish a connection",
        }
        for code, expected in cases.items():
            with self.subTest(code=code):
                message = sanitize_oracle_error(Exception(f"{code}: secret.host NeverEcho-456"))
                self.assertIn(expected, message)
                self.assertNotIn("NeverEcho-456", message)
        timeout = sanitize_oracle_error(TimeoutError("connection timed out to secret.host"))
        self.assertIn("timed out", timeout)
        self.assertNotIn("secret.host", timeout)


if __name__ == "__main__":
    unittest.main()