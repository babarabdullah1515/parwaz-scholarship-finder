
import os

from config import DRY_RUN
from database import (
    get_active_sources,
    save_opportunity,
    start_log,
    finish_log,
    update_source_checked,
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
    print("=" * 50)

    sources = get_active_sources()

    sources.sort(
        key=lambda source: (
            source.get("last_checked_at") is not None,
            str(source.get("last_checked_at") or ""),
            source["id"],
        )
    )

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
    }

    seen = set()

    try:

        for source in sources:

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

                    items = extractor.extract(document)

                    for item in items:

                        record = validate_opportunity(
                            item,
                            document,
                        )

                        if not record:
                            continue

                        stats["found"] += 1
                        totals["found"] += 1

                        fingerprint = record["fingerprint"]

                        if fingerprint in seen:

                            stats["duplicates"] += 1
                            totals["duplicates"] += 1

                            continue

                        verified = verify_opportunity(
                            record,
                            document,
                            item,
                        )

                        if verified["status"] == "published":

                            totals["verified"] += 1

                        else:

                            totals["pending"] += 1

                        # Publication remains disabled until
                        # final security and accuracy testing.
                        verified["status"] = "pending"
                        verified["verified_at"] = None

                        result = save_opportunity(verified)

                        seen.add(fingerprint)

                        if result == "added":

                            stats["added"] += 1
                            totals["added"] += 1

                        elif result == "updated":

                            stats["updated"] += 1
                            totals["updated"] += 1

                        elif result == "duplicate":

                            stats["duplicates"] += 1
                            totals["duplicates"] += 1

                if not partial:
                    update_source_checked(source_id)

                finish_log(
                    log_id,
                    "partial" if partial else "success",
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
