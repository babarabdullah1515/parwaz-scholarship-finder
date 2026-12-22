
import os

from config import DRY_RUN
from database import (
    get_active_sources,
    save_opportunity,
    start_log,
    finish_log,
    update_source_checked,
    ENABLE_PUBLICATION,
)
from crawler import OpportunityCrawler
from ai_extractor import AIExtractor
from validator import validate_opportunity
from verification import verify_opportunity


MAX_SOURCES = max(
    1, min(50, int(os.getenv("MAX_SOURCES", "3")))
)

MAX_AI_REQUESTS = max(
    1, min(100, int(os.getenv("MAX_AI_REQUESTS", "10")))
)


def run_automation():

    print("=" * 50)
    print("PARWAZ AI 2.0 AUTOMATION ENGINE")
    print(f"Dry run: {DRY_RUN}")
    print(f"Publication enabled: {ENABLE_PUBLICATION}")
    print("=" * 50)

    sources = get_active_sources()

    # Check the least recently attempted sources first.
    sources.sort(
        key=lambda source: (
            source.get("last_checked_at") is not None,
            str(source.get("last_checked_at") or ""),
            source["id"],
        )
    )

    # Optional targeted testing without database writes.
    if DRY_RUN and os.getenv("SOURCE_IDS"):

        selected_ids = {
            int(value.strip())
            for value in os.getenv("SOURCE_IDS").split(",")
            if value.strip()
        }

        sources = [
            source for source in sources
            if source["id"] in selected_ids
        ]

    sources = sources[:MAX_SOURCES]

    crawler = OpportunityCrawler()
    extractor = AIExtractor()

    totals = {
        "sources": 0,
        "documents": 0,
        "found": 0,
        "added": 0,
        "updated": 0,
        "duplicates": 0,
        "verified": 0,
        "pending": 0,
        "failed": 0,
        "ai_requests": 0,
        "rate_limited": 0,
    }

    seen = {}
    stop_run = False

    try:

        for source in sources:

            if stop_run:
                break

            if totals["ai_requests"] >= MAX_AI_REQUESTS:
                print("[LIMIT] AI request budget reached")
                break

            source_id = source["id"]

            print(f"\n[SOURCE] {source['name']}")

            log_id = None

            stats = {
                "found": 0,
                "added": 0,
                "updated": 0,
                "duplicates": 0,
            }

            totals["sources"] += 1

            try:

                log_id = start_log(source_id)

                documents = crawler.crawl_source(source)

                totals["documents"] += len(documents)

                if not documents:

                    totals["failed"] += 1

                    finish_log(
                        log_id,
                        "failed",
                        error_message="No documents collected",
                    )

                    continue

                partial = False

                for document in documents:

                    if totals["ai_requests"] >= MAX_AI_REQUESTS:
                        partial = True
                        break

                    totals["ai_requests"] += 1

                    try:

                        items = extractor.extract(document)

                    except RuntimeError as error:

                        if "Groq rate limit" in str(error):

                            totals["rate_limited"] += 1
                            partial = True
                            stop_run = True

                            print(
                                "[LIMIT] Pausing automation "
                                "to protect API quota"
                            )

                            break

                        raise

                    for item in items:

                        record = validate_opportunity(
                            item,
                            document,
                        )

                        if not record:
                            continue

                        stats["found"] += 1
                        totals["found"] += 1

                        verified = verify_opportunity(
                            record,
                            document,
                            item,
                        )

                        fingerprint = verified["fingerprint"]
                        status = verified["status"]

                        previous_status = seen.get(fingerprint)

                        if previous_status and (
                            previous_status == "published"
                            or status != "published"
                        ):

                            stats["duplicates"] += 1
                            totals["duplicates"] += 1

                            continue

                        if status == "published":

                            totals["verified"] += 1

                        else:

                            totals["pending"] += 1

                        result = save_opportunity(verified)

                        seen[fingerprint] = status

                        if result == "added":

                            stats["added"] += 1
                            totals["added"] += 1

                        elif result == "updated":

                            stats["updated"] += 1
                            totals["updated"] += 1

                        elif result == "duplicate":

                            stats["duplicates"] += 1
                            totals["duplicates"] += 1

                finish_log(
                    log_id,
                    "partial" if partial else "success",
                    error_message=(
                        "Groq rate limit reached"
                        if stop_run else None
                    ),
                    **stats,
                )

            except Exception as error:

                totals["failed"] += 1

                error_name = type(error).__name__

                print(f"[SOURCE ERROR] {error_name}")

                finish_log(
                    log_id,
                    "failed",
                    error_message=error_name,
                    **stats,
                )

            finally:

                # Track attempted sources, including failures,
                # so unavailable websites do not block rotation.
                update_source_checked(source_id)

    finally:

        crawler.close()

    print("\n" + "=" * 50)
    print("AUTOMATION SUMMARY")
    print("=" * 50)

    for key, value in totals.items():

        label = key.replace("_", " ").title()

        print(f"{label}: {value}")

    print("=" * 50)


if __name__ == "__main__":
    run_automation()
