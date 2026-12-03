SELECT plan_table_output
FROM TABLE(DBMS_XPLAN.DISPLAY_CURSOR(:sql_id, :child_number, 'TYPICAL'))