
from config import DRY_RUN
from database import get_database


def expire_opportunities():

    with get_database() as conn:
        with conn.cursor() as cursor:

            if DRY_RUN:

                cursor.execute("""
                    SELECT COUNT(*) AS total
                    FROM public.opportunities
                    WHERE status = 'published'
                    AND deadline < CURRENT_DATE
                """)

                total = cursor.fetchone()["total"]

                print(
                    f"[DRY RUN] "
                    f"{total} opportunities eligible for expiry"
                )

                return total

            cursor.execute("""
                UPDATE public.opportunities
                SET
                    status = 'expired',
                    updated_at = NOW()
                WHERE status = 'published'
                AND deadline < CURRENT_DATE
                RETURNING id
            """)

            expired = cursor.fetchall()

            total = len(expired)

            print(
                f"[EXPIRY] "
                f"{total} opportunities marked expired"
            )

            return total


if __name__ == "__main__":
    expire_opportunities()
