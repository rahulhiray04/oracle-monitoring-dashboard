import os
import oracledb


def get_connection(db_config, db_name):

    username = os.getenv(f"{db_name}_USER")
    password = os.getenv(f"{db_name}_PASSWORD")

    dsn = oracledb.makedsn(
        db_config["host"],
        db_config["port"],
        service_name=db_config["service_name"]
    )

    connection = oracledb.connect(
        user=username,
        password=password,
        dsn=dsn
    )

    return connection