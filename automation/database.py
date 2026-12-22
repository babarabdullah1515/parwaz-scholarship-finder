
import psycopg

from psycopg.rows import dict_row
from datetime import datetime, timezone

from config import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
    DRY_RUN,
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


def save_opportunity(record):

    if DRY_RUN:
        print(f"[DRY RUN] {record['title']}")
        return "dry_run"

    with get_database() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                INSERT INTO public.opportunities (
                    source_id,
                    title,
                    opportunity_type,
                    institution,
                    country,
                    education_level,
                    funding_type,
                    description,
                    eligibility,
                    benefits,
                    deadline,
                    official_url,
                    application_url,
                    fingerprint,
                    status,
                    last_checked_at,
                    updated_at
                )
                VALUES (
                    %(source_id)s,
                    %(title)s,
                    %(opportunity_type)s,
                    %(institution)s,
                    %(country)s,
                    %(education_level)s,
                    %(funding_type)s,
                    %(description)s,
                    %(eligibility)s,
                    %(benefits)s,
                    %(deadline)s,
                    %(official_url)s,
                    %(application_url)s,
                    %(fingerprint)s,
                    'pending',
                    NOW(),
                    NOW()
                )
                ON CONFLICT (fingerprint)
                DO NOTHING
                RETURNING id
            """, record)

            inserted = cursor.fetchone()

            if inserted:
                print(f"[ADDED] {record['title']}")
                return "added"

            cursor.execute("""
                UPDATE public.opportunities
                SET
                    description = COALESCE(
                        %(description)s, description
                    ),
                    eligibility = COALESCE(
                        %(eligibility)s, eligibility
                    ),
                    benefits = COALESCE(
                        %(benefits)s, benefits
                    ),
                    funding_type = COALESCE(
                        %(funding_type)s, funding_type
                    ),
                    deadline = COALESCE(
                        %(deadline)s, deadline
                    ),
                    application_url = COALESCE(
                        %(application_url)s, application_url
                    ),
                    last_checked_at = NOW(),
                    updated_at = NOW()
                WHERE fingerprint = %(fingerprint)s
                AND status = 'pending'
                AND source_id = %(source_id)s
                RETURNING id
            """, record)

            updated = cursor.fetchone()

            if updated:
                print(f"[UPDATED] {record['title']}")
                return "updated"

            print(f"[DUPLICATE] {record['title']}")
            return "duplicate"


def start_log(source_id):

    if DRY_RUN:
        return None

    with get_database() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                INSERT INTO public.automation_logs (
                    source_id,
                    status
                )
                VALUES (%s, 'running')
                RETURNING id
            """, (source_id,))

            return cursor.fetchone()["id"]


def finish_log(
    log_id,
    status,
    found=0,
    added=0,
    updated=0,
    duplicates=0,
    error_message=None,
):

    if DRY_RUN or log_id is None:
        return

    with get_database() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                UPDATE public.automation_logs
                SET
                    status = %s,
                    records_found = %s,
                    records_added = %s,
                    records_updated = %s,
                    duplicates_skipped = %s,
                    error_message = %s,
                    completed_at = NOW()
                WHERE id = %s
            """, (
                status,
                found,
                added,
                updated,
                duplicates,
                error_message,
                log_id,
            ))


def update_source_checked(source_id):

    if DRY_RUN:
        return

    with get_database() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                UPDATE public.scholarship_sources
                SET last_checked_at = %s
                WHERE id = %s
            """, (
                datetime.now(timezone.utc),
                source_id,
            ))
