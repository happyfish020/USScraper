"""MySQL connection config. Override via env vars: MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE."""

import os

MYSQL_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "us_opr"),
    "password": os.getenv("MYSQL_PASSWORD", "sec@Bobo123"),
    "database": os.getenv("MYSQL_DATABASE", "us_market"),
    "charset": "utf8mb4",
}
