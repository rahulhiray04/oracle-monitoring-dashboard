# Oracle Account Review Templates

**REVIEW WITH AN AUTHORIZED ORACLE DBA BEFORE EXECUTION.** These files are documentation templates only. The application never runs them. Replace account and schema placeholders under approved change control; do not place passwords in these files.

- `monitoring_account_review.sql`: individually scoped monitoring view SELECT grants.
- `sql_lab_account_review.sql`: SELECT-only access to approved application objects.
- `operator_account_review.sql`: dedicated operator account guidance and the broad implications of `ALTER SYSTEM`.
- `revoke_accounts_review.sql`: review-only revocation examples.
- `validate_account_privileges.sql`: review current system, role, and object privileges.

The application's allowlist does not reduce the effective privileges of an Oracle account. Prefer separate accounts and Oracle auditing; do not grant DBA by default.