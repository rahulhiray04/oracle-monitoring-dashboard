from __future__ import annotations

import re
from dataclasses import dataclass


class SQLValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedSelect:
    sql: str
    row_limit: int
    text_length: int


_FORBIDDEN_WORDS = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|MERGE|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|"
    r"COMMIT|ROLLBACK|SAVEPOINT|LOCK|CALL|EXEC|EXECUTE|BEGIN|DECLARE|"
    r"SHUTDOWN|STARTUP|PURGE|RENAME|ANALYZE|ASSOCIATE|DISASSOCIATE)\b",
    re.IGNORECASE,
)
_DANGEROUS_PACKAGE = re.compile(
    r"\b(?:DBMS_[A-Z0-9_$]+|UTL_[A-Z0-9_$]+|JAVA_[A-Z0-9_$]+)\s*\.",
    re.IGNORECASE,
)
_EXTERNAL_ACCESS = re.compile(
    r"\b(?:BFILE|ORACLE_LOADER|ORACLE_DATAPUMP|EXTERNAL\s+TABLE|DIRECTORY\s+)\b",
    re.IGNORECASE,
)
_WITH_PLSQL = re.compile(r"\bWITH\s+(?:FUNCTION|PROCEDURE)\b", re.IGNORECASE)
_FUNCTION_CALL = re.compile(r"\b([A-Z][A-Z0-9_$#]*)\s*\(", re.IGNORECASE)
_QUALIFIED_FUNCTION_CALL = re.compile(
    r"\b[A-Z][A-Z0-9_$#]*\s*\.\s*[A-Z][A-Z0-9_$#]*\s*\(",
    re.IGNORECASE,
)
_SEQUENCE_ADVANCE = re.compile(r"\.\s*(?:NEXTVAL|CURRVAL)\b", re.IGNORECASE)
_SAFE_SQL_FUNCTIONS = frozenset({
    "ABS", "AS", "AVG", "CAST", "CEIL", "CEILING", "CHR", "COALESCE", "COUNT",
    "CURRENT_DATE", "CURRENT_TIMESTAMP", "DECODE", "DUMP", "EXISTS", "EXTRACT",
    "FLOOR", "GREATEST", "IN", "INSTR", "JSON_VALUE", "LEAST", "LENGTH",
    "LISTAGG", "LOWER", "LPAD", "LTRIM", "MAX", "MIN", "MOD", "MONTHS_BETWEEN",
    "NLS_INITCAP", "NLS_LOWER", "NLS_UPPER", "NLSSORT", "NVL", "NVL2", "OVER", "POWER",
    "REGEXP_COUNT", "REGEXP_INSTR", "REGEXP_LIKE", "REGEXP_REPLACE", "REGEXP_SUBSTR",
    "REPLACE", "ROUND", "ROW_NUMBER", "RPAD", "RTRIM", "SIGN", "SQRT", "SUBSTR",
    "SUM", "SYS_CONTEXT", "TO_CHAR", "TO_DATE", "TO_NUMBER", "TO_TIMESTAMP",
    "TRANSLATE", "TRIM", "TRUNC", "UPPER",
})


def _strip_comments_and_mask_literals(sql: str) -> tuple[str, str, list[str]]:
    output: list[str] = []
    visible: list[str] = []
    errors: list[str] = []
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        next_char = sql[index + 1] if index + 1 < length else ""
        if char == "-" and next_char == "-":
            output.extend("  ")
            visible.extend("  ")
            index += 2
            while index < length and sql[index] not in "\r\n":
                output.append(" ")
                visible.append(" ")
                index += 1
            continue
        if char == "/" and next_char == "*":
            output.extend("  ")
            visible.extend("  ")
            index += 2
            closed = False
            while index < length:
                if sql[index] == "*" and index + 1 < length and sql[index + 1] == "/":
                    output.extend("  ")
                    visible.extend("  ")
                    index += 2
                    closed = True
                    break
                whitespace = "\n" if sql[index] == "\n" else " "
                output.append(whitespace)
                visible.append(whitespace)
                index += 1
            if not closed:
                errors.append("Unterminated block comment.")
            continue
        if char in "qQ" and next_char == "'":
            errors.append("Oracle alternative-quoted literals are not accepted in SQL Lab.")
            break
        if char == "'":
            output.append(char)
            visible.append(" ")
            index += 1
            closed = False
            while index < length:
                if sql[index] == "'":
                    output.append("'")
                    index += 1
                    if index < length and sql[index] == "'":
                        output.append("'")
                        index += 1
                        continue
                    closed = True
                    break
                output.append(sql[index])
                index += 1
            if not closed:
                errors.append("Unterminated string literal.")
            visible.append(" ")
            continue
        output.append(char)
        visible.append(char)
        index += 1
    return "".join(output), "".join(visible), errors


def validate_select(
    sql: str,
    *,
    row_limit: int = 100,
    maximum_row_limit: int = 1000,
    maximum_text_length: int = 10000,
    allow_database_links: bool = False,
) -> ValidatedSelect:
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("Enter one SELECT statement.")
    if len(sql) > maximum_text_length:
        raise SQLValidationError(f"Query exceeds the {maximum_text_length}-character limit.")
    if not 1 <= row_limit <= maximum_row_limit <= 1000:
        raise SQLValidationError("The result row limit must be between 1 and 1,000.")

    cleaned, visible, scan_errors = _strip_comments_and_mask_literals(sql)
    if scan_errors:
        raise SQLValidationError(scan_errors[0])
    if ";" in visible:
        raise SQLValidationError("Semicolons and multiple SQL statements are not accepted.")
    statement = cleaned.strip()
    visible_statement = visible.strip()
    if not re.match(r"^(?:SELECT|WITH)\b", visible_statement, re.IGNORECASE):
        raise SQLValidationError("Only one SELECT or WITH...SELECT statement is accepted.")
    if _WITH_PLSQL.search(visible_statement):
        raise SQLValidationError("PL/SQL declarations in WITH clauses are not accepted.")
    if _FORBIDDEN_WORDS.search(visible_statement) or re.search(r"\bFOR\s+UPDATE\b", visible_statement, re.IGNORECASE):
        raise SQLValidationError("The query contains a blocked write, administrative, transaction, or locking operation.")
    if _DANGEROUS_PACKAGE.search(visible_statement):
        raise SQLValidationError("Package calls are not accepted in SQL Lab.")
    if _QUALIFIED_FUNCTION_CALL.search(visible_statement):
        raise SQLValidationError("Schema-qualified stored-function calls are not accepted in SQL Lab.")
    unknown_functions = {
        match.group(1).upper()
        for match in _FUNCTION_CALL.finditer(visible_statement)
        if match.group(1).upper() not in _SAFE_SQL_FUNCTIONS
    }
    if unknown_functions:
        raise SQLValidationError("Only allowlisted SQL built-in functions are accepted in SQL Lab.")
    if _SEQUENCE_ADVANCE.search(visible_statement):
        raise SQLValidationError("Sequence state access is not accepted in SQL Lab.")
    if _EXTERNAL_ACCESS.search(visible_statement):
        raise SQLValidationError("External file and external-table access patterns are not accepted.")
    if not allow_database_links and re.search(r"@[A-Z0-9_$#.-]+", visible_statement, re.IGNORECASE):
        raise SQLValidationError("Database links are disabled for SQL Lab.")
    if re.search(r"\b(?:EXECUTE\s+IMMEDIATE|DBMS_SQL|OPEN\s+FOR)\b", visible_statement, re.IGNORECASE):
        raise SQLValidationError("Dynamic SQL is not accepted in SQL Lab.")
    if re.search(r"\bWITH\b", visible_statement, re.IGNORECASE) and not re.search(r"\bSELECT\b", visible_statement, re.IGNORECASE):
        raise SQLValidationError("A WITH clause must resolve to a SELECT query.")
    return ValidatedSelect(statement, row_limit, len(statement))