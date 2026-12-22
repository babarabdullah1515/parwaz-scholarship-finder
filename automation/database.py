
import psycopg
from psycopg.rows import dict_row

from config import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
)


def get_database():
    if not DB_PASSWORD:
        raise RuntimeError("Database password is missing.")

    return psycopg.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        sslmode="require",
        connect_timeout=30,
        row_factory=dict_row,
    )


def get_active_sources():
    with get_database() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT *
                FROM public.scholarship_sources
                WHERE is_active = TRUE
                ORDER BY id
            """)

            return cursor.fetchall()
