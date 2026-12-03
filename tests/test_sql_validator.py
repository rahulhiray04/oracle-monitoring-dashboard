import unittest
from unittest.mock import Mock, patch

from assistant.models import AccountProfile, ExecutionContext
from assistant.oracle_tools import _run_safe_select
from assistant.sql_validator import SQLValidationError, validate_select


class SQLValidatorTests(unittest.TestCase):
    def rejected(self, sql, **kwargs):
        with self.assertRaises(SQLValidationError, msg=sql):
            validate_select(sql, **kwargs)

    def test_select_and_with_select_are_allowed(self):
        self.assertTrue(validate_select("SELECT 1 FROM dual").sql.startswith("SELECT"))
        self.assertTrue(validate_select("WITH q AS (SELECT 1 x FROM dual) SELECT x FROM q").sql.startswith("WITH"))

    def test_comments_are_removed_without_breaking_string_literals(self):
        result = validate_select("SELECT 'delete; -- not a comment' note FROM dual /* safe comment */")
        self.assertIn("'delete; -- not a comment'", result.sql)
        self.assertNotIn("safe comment", result.sql)
        self.rejected("SELECT 1 FROM dual -- comment\n DROP TABLE t")
        self.rejected("SELECT 1 /* unterminated")

    def test_multiple_statements_and_semicolon_chaining_are_blocked(self):
        self.rejected("SELECT 1 FROM dual; SELECT 2 FROM dual")
        self.rejected("SELECT 1 FROM dual;")

    def test_dml_ddl_plsql_transactions_and_locking_are_blocked(self):
        for sql in (
            "INSERT INTO t VALUES (1)", "UPDATE t SET x=1", "DELETE FROM t", "MERGE INTO t USING x ON (1=1) WHEN MATCHED THEN UPDATE SET x=1",
            "CREATE TABLE t(x NUMBER)", "ALTER SYSTEM SET x=1", "DROP TABLE t", "TRUNCATE TABLE t", "GRANT DBA TO u",
            "COMMIT", "ROLLBACK", "SAVEPOINT x", "LOCK TABLE t IN EXCLUSIVE MODE", "BEGIN NULL; END;",
            "SELECT * FROM t FOR UPDATE",
        ):
            with self.subTest(sql=sql):
                self.rejected(sql)

    def test_dangerous_packages_dynamic_sql_files_and_links_are_blocked(self):
        for sql in (
            "SELECT DBMS_LOCK.SLEEP(1) FROM dual", "SELECT UTL_HTTP.REQUEST('x') FROM dual",
            "SELECT DBMS_SQL.OPEN_CURSOR FROM dual", "SELECT UTL_FILE.FOPEN('d','f','r') FROM dual",
            "SELECT * FROM t@remote", "SELECT * FROM EXTERNAL TABLE t",
            "SELECT EXECUTE IMMEDIATE 'DELETE FROM t' FROM dual",
            "SELECT APP_SCHEMA.DO_SIDE_EFFECT(x) FROM approved_view",
            "SELECT custom_function(x) FROM approved_view",
            "SELECT sequence_name.NEXTVAL FROM dual",
        ):
            with self.subTest(sql=sql):
                self.rejected(sql)
        self.assertTrue(validate_select("SELECT * FROM t@remote", allow_database_links=True))

    def test_known_sql_builtins_and_subqueries_are_allowed(self):
        self.assertTrue(validate_select("SELECT NVL(amount, 0), SUM(amount) FROM approved_view"))
        self.assertTrue(validate_select("SELECT id FROM approved_view WHERE EXISTS (SELECT 1 FROM allowed_view)"))

    def test_sql_text_and_row_limit_bounds_are_enforced(self):
        self.rejected("SELECT " + "x" * 100, maximum_text_length=32)
        self.rejected("SELECT 1 FROM dual", row_limit=0)
        self.rejected("SELECT 1 FROM dual", row_limit=1001)

    def test_sql_lab_fetches_no_more_than_the_configured_limit(self):
        connection = Mock()
        cursor = Mock()
        cursor.description = [("ID",)]
        cursor.fetchmany.return_value = [(1,), (2,)]
        connection.cursor.return_value = cursor
        details = {
            "host": "db.example.invalid",
            "port": 1521,
            "service_name": "PDB1",
            "username": "sql_lab",
            "password": "session-only-test-secret",
            "database_identity": {"database_name": "DB1", "service_name": "PDB1"},
        }
        context = ExecutionContext(
            AccountProfile.SQL_LAB, True, False,
            details["database_identity"], details["database_identity"], 1, 9999999999,
        )
        with patch("assistant.oracle_tools.create_profile_connection", return_value=connection):
            result = _run_safe_select(
                AccountProfile.SQL_LAB,
                {"sql": "SELECT id FROM approved_view", "row_limit": 2},
                context,
                {"SQL_LAB": details},
                {"sql_lab_default_row_limit": 2, "sql_lab_max_row_limit": 10, "sql_lab_timeout_seconds": 30},
            )
        self.assertTrue(result.ok)
        cursor.fetchmany.assert_called_once_with(2)
        cursor.close.assert_called_once()
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()