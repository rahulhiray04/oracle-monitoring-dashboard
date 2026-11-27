SELECT
    d.name AS database_name,
    d.db_unique_name AS database_unique_name,
    d.database_role,
    d.open_mode,
    d.log_mode,
    d.platform_name,
    i.instance_name,
    i.instance_number,
    i.host_name AS hostname,
    i.version AS oracle_version,
    i.startup_time,
    ROUND((SYSDATE - i.startup_time) * 86400) AS uptime_seconds,
    (SELECT COUNT(*) FROM gv$instance) AS rac_instance_count,
    (SELECT LISTAGG(instance_name, ', ') WITHIN GROUP (ORDER BY inst_id) FROM gv$instance) AS rac_instances
FROM v$database d
CROSS JOIN v$instance i