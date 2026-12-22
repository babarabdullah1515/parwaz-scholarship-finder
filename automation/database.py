
from supabase import create_client

from config import (
    SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY,
    SOURCES_TABLE,
)


def get_database():
    if not SUPABASE_URL:
        raise RuntimeError("SUPABASE_URL is missing.")

    if not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError(
            "SUPABASE_SERVICE_ROLE_KEY is missing."
        )

    return create_client(
        SUPABASE_URL,
        SUPABASE_SERVICE_ROLE_KEY
    )


def get_active_sources():
    db = get_database()

    response = (
        db.table(SOURCES_TABLE)
        .select("*")
        .eq("is_active", True)
        .order("id")
        .execute()
    )

    return response.data or []
