# Oracle Monitoring Dashboard

A local, browser-based Oracle monitoring console built with Streamlit and `python-oracledb`. The dashboard runs read-only SQL snapshots against the Oracle database. It does not include Prometheus, Grafana, an exporter, or historical time-series storage.

## Architecture

Microsoft Edge (or another browser) connects to Streamlit on `127.0.0.1:8501`. Streamlit uses short-lived `python-oracledb` Thin-mode connections to query Oracle. Credentials entered on the connection page remain in that Streamlit browser session's server-side memory and are not written to files.

## Project structure

```text
app.py                         Streamlit connection page and dashboard
mock_data/                      Synthetic management-demonstration snapshots
components/                    Reusable database and optional host UI
config/config.yaml              Refresh, thresholds, and monitoring limits
db/connection.py               Thin-mode connections and sanitized errors
db/queries/                     Fixed, read-only Oracle SQL registry files
monitoring/database_monitor.py Query loading, config, execution, and results
monitoring/linux_monitor.py    Optional local dashboard-host measurements
tests/                          Oracle-free unittest suites
start_dashboard.ps1             Start app and open Microsoft Edge
stop_dashboard.ps1              Stop only this project's tracked process
check_dashboard.ps1             Show process and port status
```

## Prerequisites

- Windows PowerShell and Python 3.11 or later. This project was checked with Python 3.14.3 in its existing `.venv`; no virtual-environment files are changed by the PowerShell scripts.
- Network access from the dashboard host to the Oracle listener.
- An Oracle account with only the SELECT privileges needed for the metrics you choose to display.

Activate the existing environment in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

If setting up a separate environment is needed, install the pinned packages with:

```powershell
python -m pip install -r requirements.txt
```

## Start and open

From the project directory:

```powershell
.\start_dashboard.ps1
```

The app binds only to localhost. Open [http://localhost:8501](http://localhost:8501). The script opens Microsoft Edge when it can find it; otherwise it prints the URL.

The existing Python launcher can also be started directly:

```powershell
python launcher.py
```

It uses `127.0.0.1:8501` by default. For local validation on a different port, set `ORACLE_MONITORING_PORT` before starting it, for example `$env:ORACLE_MONITORING_PORT = '8502'; python launcher.py`.

Example connection fields (placeholders only):

```text
Connection Name: Development DB
Host: dbserver.company.net
Port: 1521
Service Name: ORCLPDB1
Username: dashboard_monitor
Password: enter the account password in the masked browser field
```

## Demo mode

Select **Launch demo mode** below the real connection form to open the full dashboard without Oracle access. Demo mode uses only synthetic data and shows a persistent `DEMO MODE · SYNTHETIC DATA · NOT CONNECTED TO ORACLE` banner on every dashboard page. Its identity is deliberately fictional (`DEMO_ORCL`, `DEMOPDB1`, `DEMO_ORCL1`, `demo-db.local`). It does not call the Oracle connection or monitoring functions. Select **Exit demo mode** to return to the real connection form; any connection details and demo snapshot state are cleared.

Demo values are designed to demonstrate healthy, warning, critical, session, wait, SQL, scheduler, and alert views. They must not be used for operational decisions.

Do not use SYS or SYSTEM as the dashboard login. Use a dedicated, least-privilege monitoring account. The application does not persist credentials; disconnect and close the browser session when finished.

## Oracle views and access

Metrics use the following views. Access depends on Oracle version, configuration, and account grants; unavailable metrics are reported individually. Have a DBA review and adapt the minimum grants for the target database. The application never executes grants.

| Metric | Expected view(s) |
| --- | --- |
| Database and instance | `V$DATABASE`, `V$INSTANCE`, `GV$INSTANCE` |
| Overview counts and current Oracle-host CPU | `GV$SESSION`, `DBA_OBJECTS`, `DBA_SCHEDULER_JOB_RUN_DETAILS`, `GV$RESOURCE_LIMIT`, `GV$SYSMETRIC` |
| Active and blocking sessions | `GV$SESSION` |
| Long-running SQL | `GV$SESSION`, `GV$SQL` |
| Permanent tablespaces | `DBA_TABLESPACE_USAGE_METRICS`, `DBA_TABLESPACES`, `DBA_DATA_FILES` |
| TEMP | `V$TEMP_SPACE_HEADER`, `DBA_TABLESPACES` |
| UNDO | `DBA_UNDO_EXTENTS`, `DBA_DATA_FILES`, `DBA_TABLESPACES` |
| Resource limits | `GV$RESOURCE_LIMIT` |
| Wait events | `GV$SYSTEM_EVENT` |
| Top SQL | `GV$SQLSTATS` |
| Invalid objects | `DBA_OBJECTS` |
| Scheduler failures | `DBA_SCHEDULER_JOB_RUN_DETAILS` |
| Recent alerts | `V$DIAG_ALERT_EXT` |

Grant syntax for DBA review (grant only the views required by your installation):

```sql
GRANT SELECT ON SYS.V_$DATABASE TO dashboard_monitor;
GRANT SELECT ON SYS.V_$INSTANCE TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$INSTANCE TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$SESSION TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$SQL TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$SQLSTATS TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$RESOURCE_LIMIT TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$SYSMETRIC TO dashboard_monitor;
GRANT SELECT ON SYS.GV_$SYSTEM_EVENT TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_TABLESPACE_USAGE_METRICS TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_TABLESPACES TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_DATA_FILES TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_TEMP_FILES TO dashboard_monitor;
GRANT SELECT ON SYS.V_$TEMP_SPACE_HEADER TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_UNDO_EXTENTS TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_OBJECTS TO dashboard_monitor;
GRANT SELECT ON SYS.DBA_SCHEDULER_JOB_RUN_DETAILS TO dashboard_monitor;
GRANT SELECT ON SYS.V_$DIAG_ALERT_EXT TO dashboard_monitor;
```

Review security policies before granting access to diagnostic alert data or SQL statistics. The queries do not read bind values, execute DDL/DML, alter the database, or terminate sessions. SQL text is presented only as a scrubbed, truncated preview.

## Configuration

`config/config.yaml` controls the refresh interval and tablespace thresholds. The `monitoring` section sets the long-running SQL threshold, top-SQL/alert row limits, and Scheduler lookback. Missing or invalid settings fall back to safe defaults and produce a warning. Passwords must never be added to this file.

## Troubleshooting

- `ORA-01017`: Verify the username and password. Passwords are masked and are not repeated in errors.
- `ORA-12154`: Verify host, port, and service name; confirm the service identifier is correct.
- `ORA-12514`: The listener does not know the requested service; ask the DBA to confirm the registered service name.
- `ORA-12541`: The listener is unavailable at the host/port or blocked by network rules.
- `ORA-00942`: The account cannot see an expected object/view; review the minimum SELECT grant for that metric.
- `ORA-01031`: A required privilege is missing; review account grants with a DBA.
- `DPY-6005`: The driver could not establish the connection; verify listener reachability and connection fields.
- Timeout: Check VPN/firewall/routing and listener health; test again after network access is restored.
- Empty metrics: A query may return no matching activity, or its view may be unavailable. Check Diagnostics for per-query access results.

## Dashboard host metrics

`psutil` reports the computer running Streamlit, not the Oracle database server. That optional panel is hidden by default and labels these measurements accordingly. This version does not use SSH for remote OS metrics.

## Process controls

```powershell
.\check_dashboard.ps1
.\stop_dashboard.ps1
```

The PID marker is stored in the local temporary directory and is project-specific. The stop script verifies the executable and Streamlit command before stopping a process.

## Monitoring and future growth

Snapshots refresh at the selected interval, but are not historical trends. For retained time-series data, centralized scraping, OpenTelemetry export, or fleet-wide alerting, an exporter plus Prometheus/Grafana or an OpenTelemetry backend can be evaluated later. They are intentionally not part of this simple local dashboard.

## DBA Assistant

The **DBA Assistant** page is a deterministic, local rule engine. It does not use an LLM, Microsoft service, cloud API, or internet connection. User text is parsed into a fixed intent and an immutable allowlisted tool; chat text is never converted into executable administrative SQL. Session history is limited to this Streamlit session and stores only safe intent summaries, not SQL text, passwords, or result sets.

### Account profiles

| Profile | Purpose | Allowed tools |
| --- | --- | --- |
| `MONITORING • READ ONLY` | Health, sessions, locks, waits, storage, SQL statistics, diagnostics | Predefined read-only queries and action preparation only |
| `SQL LAB • RESTRICTED SELECT` | Controlled SELECT queries | SQL Lab validator and separate SQL Lab connection only |
| `OPERATOR • PRIVILEGED ACTIONS` | Reviewed, allowlisted operational actions | Registered read tools and guarded action tools only |

Permission summary:

| Tool class | Monitoring | SQL Lab | Operator |
| --- | --- | --- | --- |
| Health, sessions, blockers, SQL details, ETA, tablespaces, alerts | Allowed when granted | Denied | Allowed for reads; Monitoring is preferred where available |
| Existing cursor plan | Allowed when granted | Denied unless ownership can be established (not enabled here) | Allowed |
| User SELECT | Denied | Allowed through the separate restricted account | Denied by default |
| Prepare kill/cancel preview | Allowed, read-only | Denied | Allowed |
| Execute kill/cancel | Denied | Denied | Registry permits Operator only; config and safety gates still apply |

Profiles keep separate usernames, passwords, tested database identities, and connection contexts. Profile selection does not connect. `COPY CONNECTION ADDRESS` copies only host, port, and service name; it never copies credentials. Credentials remain in session memory and are cleared on disconnect. Never use SYS or SYSTEM. Operator credentials should belong to a dedicated audited account.

### SQL Lab

SQL Lab accepts a single `SELECT` or `WITH...SELECT`, applies a layered local validator, sets a driver call-timeout, and fetches at most the configured row count (default 100, maximum 1,000). The application does not claim that Oracle itself processed only that many rows. CSV export requires a separate click. Database grants remain the actual security boundary: use an account with SELECT only on specifically approved application objects, no `SELECT ANY TABLE`, DML, DDL, or dangerous package execution. The validator is defense in depth, not a replacement for least privilege.

### Plans and ETA

The existing cursor plan uses a fixed `DBMS_XPLAN.DISPLAY_CURSOR` call, omits bind values, and may not find cursors aged out of the shared pool. SQL Lab cursor-plan access is denied because this implementation does not prove that a shared-pool SQL ID belongs to that profile. It is not a SQL Lab explain-plan table workflow. ETA uses fresh `GV$SESSION_LONGOPS` progress only when a complete session identity and meaningful work counters are present; otherwise it explicitly reports ETA unavailable. Any plan observations are review suggestions, not automatic changes.

### Operator actions

The only implemented real action path is Kill Session, and it is **disabled by default** (`enable_kill_session: false`). Real Cancel SQL remains prepare-only until its Oracle-version-specific syntax is validated; it never falls back to Kill Session. Demo Mode supports kill/cancel simulations using typed confirmation, risk checks, revalidation, and an in-memory state update; it never opens Oracle connections or submits SQL.

An action requires a 60-second preview, full SID/SERIAL#/instance identity, risk assessment, exact typed confirmation (`KILL <SID>,<SERIAL#>,@<INSTANCE>` or `CANCEL SQL ...`), acknowledgement, Operator profile, and immediate revalidation. BLOCKED targets cannot execute. Kill SQL is rendered from validated numeric fields in a fixed server-side template. Real execution has not been validated against Oracle and must remain disabled until an authorized DBA approves a non-production test.

Supported deterministic requests include database health, active/blocking sessions, session details, SQL details, existing cursor plans, Oracle long-operation ETA, tablespaces above a percentage, recent alerts, controlled SELECT, and kill/cancel preparation. Real Cancel SQL remains blocked until its exact behavior is validated for the target Oracle release. Unsupported destructive or administrative requests receive an explanation and safe read-only alternative.

Unsupported administrative requests are blocked. The Assistant does not expose shutdown/startup, object or tablespace deletion, user/privilege changes, DDL, Data Pump, recovery, file/host/shell commands, arbitrary PL/SQL, or unrestricted administrative SQL.

### Audit and governance

Audit metadata is stored locally at `%LOCALAPPDATA%\OracleMonitoringTool\audit\assistant_audit.db` (or the user data directory on non-Windows systems), never in the PyInstaller extraction directory. The default retention setting is 180 days. Audit records omit passwords, raw chat, SQL result sets, full SQL text, and bind values. Audit history is view-only in the app; CSV export requires confirmation. Treat the local audit as application evidence, not a substitute for Oracle unified auditing or organizational change control.

Have an authorized DBA review the non-automatic templates in `docs/oracle_accounts/` before making grants. Real privileged actions are disabled in `config/config.yaml`; enabling one requires a deliberate file edit, governance approval, and application restart. The application allowlist does not reduce the effective database privileges of the configured Oracle account.

### PyInstaller

`OracleMonitoringTool.spec` includes the `assistant/` and `docs/` directories and Assistant hidden imports alongside the existing app assets. No executable rebuild was performed for this change. Mutable audit data is resolved under the per-user application-data directory at runtime.#   o r a c l e - m o n i t o r i n g - d a s h b o a r d  
 