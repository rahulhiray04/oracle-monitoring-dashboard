-- REVIEW WITH AN AUTHORIZED ORACLE DBA BEFORE EXECUTION.
-- Read-only inspection template. Replace the username placeholder before use.
SELECT grantee, privilege, admin_option
FROM dba_sys_privs
WHERE grantee = UPPER('<ACCOUNT_NAME>')
ORDER BY privilege;

SELECT grantee, granted_role, admin_option, default_role
FROM dba_role_privs
WHERE grantee = UPPER('<ACCOUNT_NAME>')
ORDER BY granted_role;

SELECT grantee, owner, table_name, privilege, grantable
FROM dba_tab_privs
WHERE grantee = UPPER('<ACCOUNT_NAME>')
ORDER BY owner, table_name, privilege;

-- Review direct grants, inherited roles, PUBLIC grants, dangerous EXECUTE grants,
-- and effective privileges according to the target database version and policy.