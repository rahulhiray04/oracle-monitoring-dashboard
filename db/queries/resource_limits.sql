SELECT
    inst_id AS instance_id,
    resource_name,
    current_utilization,
    max_utilization,
    initial_allocation,
    limit_value,
    CASE
        WHEN REGEXP_LIKE(limit_value, '^[0-9]+$') AND TO_NUMBER(limit_value) > 0
        THEN ROUND(100 * current_utilization / TO_NUMBER(limit_value), 2)
        ELSE NULL
    END AS utilization_percent
FROM gv$resource_limit
ORDER BY resource_name, inst_id