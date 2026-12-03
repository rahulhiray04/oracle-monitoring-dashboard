# Security Notes

## Least Privilege

Use a dedicated account for each profile. The Monitoring profile should receive only `CREATE SESSION` and individually approved SELECT grants for monitoring views. SQL Lab should receive only `CREATE SESSION` and SELECT on explicitly approved application objects. Do not grant `SELECT ANY TABLE` by default. Never use SYS or SYSTEM as an application account.

## Separate Credentials

Monitoring, SQL Lab, and Operator credentials are independently entered and tested. The deliberate connection-address copy control copies only host, port, and service. Passwords are masked and remain only in Streamlit session state for this version; they are not saved to YAML, URLs, audit, chat history, logs, or Git. Disconnect clears profile credentials. No credential persistence is implemented.

## Application Allowlisting

The Assistant uses a local deterministic intent parser and immutable tool registry. It does not call an LLM or external AI service. It blocks unregistered tools and enforces profile/tool permissions. SQL Lab uses comment-aware validation, statement-count checks, blocked-operation/package checks, database-link policy, text limits, row-fetch limits, and a call timeout. This is defense in depth; only the Oracle account's effective privileges are the database security boundary.

## Privileged Operations

Real Kill Session is disabled by default. Enabling it requires a deliberate configuration change, review, restart, and approved non-production validation. The feature requires a preview, complete session identity, risk assessment, typed confirmation, explicit acknowledgement, and immediate database/session revalidation. Oracle may continue rollback after a kill request. Real Cancel SQL remains prepare-only until target-version syntax and behavior are verified. No automatic fallback to Kill Session is allowed.

Oracle `ALTER SYSTEM` is powerful and is not exposed as general-purpose SQL. Oracle does not offer a universally fine-grained privilege that restricts `ALTER SYSTEM` to only the application's exact fixed action in every supported configuration. Review the privilege's full implications and apply organizational change control, auditing, and account separation. The application allowlist reduces application exposure but cannot reduce privileges granted to the Oracle account.

## Audit Limitations

Assistant action metadata is stored in a local SQLite database under `%LOCALAPPDATA%\OracleMonitoringTool\audit\assistant_audit.db`. Passwords, full SQL text, bind values, complete result sets, and raw chat are excluded. Protect the workstation and audit file with operating-system access controls and backups. This application audit is not tamper-proof and does not replace Oracle auditing, SIEM ingestion, or approved change records. CSV export requires explicit confirmation; the regular UI does not edit or delete audit entries. The configured retention default is 180 days.

## Corporate Deployment

Review dependency provenance, sign the packaged executable, and obtain corporate application-control review before distribution. Keep mutable files out of PyInstaller's temporary extraction directory. Review each account script in `docs/oracle_accounts/` with an authorized DBA before execution; the application never runs those scripts.

## External AI

No external LLM, cloud API, Microsoft service, or internet call is used in this implementation. Any future AI integration requires separate privacy, security, data-retention, and governance review; user prompts, SQL, query data, credentials, and audit data must not be sent externally without explicit approval.