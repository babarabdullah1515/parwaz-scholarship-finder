
import os
import re
import time

from datetime import date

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
from verification import (
    verify_opportunity,
    OPEN_PATTERN,
    DEADLINE_PATTERN,
)


MAX_SOURCES = int(os.getenv("MAX_SOURCES", "6"))
MAX_AI_REQUESTS = int(os.getenv("MAX_AI_REQUESTS", "8"))

MAX_AI_PER_SOURCE = 2
AI_REQUEST_DELAY = 65


def relevant_document(document):

    content = document.get("content", "")[:18000]

    year = date.today().year

    year_pattern = (
        r"\b("
        + "|".join(str(y) for y in range(year, year + 3))
        + r")\b"
    )

    return bool(
        re.search(year_pattern, content)
        and OPEN_PATTERN.search(content)
        and DEADLINE_PATTERN.search(content)
    )


def document_priority(document):

    url = document.get("url", "").lower()

    keywords = (
        "notice",
        "announcement",
        "scholarship",
        "deadline",
        "apply",
        "advertisement",
    )

    return sum(word in url for word in keywords)


def run_automation():

    print("PARWAZ AI 2.0 - SMART AUTOMATION")
    print(f"Dry run: {DRY_RUN}")
    print(f"Publication enabled: {ENABLE_PUBLICATION}")

    sources = get_active_sources()

    sources.sort(
        key=lambda source: (
            source.get("last_checked_at") is not None,
            str(source.get("last_checked_at") or ""),
            source["id"],
        )
    )

    if DRY_RUN and os.getenv("SOURCE_IDS"):

        ids = {
            int(value.strip())
            for value in os.getenv("SOURCE_IDS").split(",")
            if value.strip()
        }

        sources = [
            source for source in sources
            if source["id"] in ids
        ]

    sources = sources[:MAX_SOURCES]

    crawler = OpportunityCrawler()
    extractor = AIExtractor()

    totals = {
        "sources": 0,
        "documents": 0,
        "irrelevant_documents": 0,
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

    last_ai_request = None
    seen = {}
    stop_run = False

    try:

        for source in sources:

            if stop_run:
                break

            if totals["ai_requests"] >= MAX_AI_REQUESTS:
                break

            source_id = source["id"]

            print(f"\n[SOURCE] {source['name']}")

            totals["sources"] += 1

            log_id = None

            stats = {
                "found": 0,
                "added": 0,
                "updated": 0,
                "duplicates": 0,
            }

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

                candidates = [
                    document for document in documents
                    if relevant_document(document)
                ]

                totals["irrelevant_documents"] += (
                    len(documents) - len(candidates)
                )

                candidates.sort(
                    key=document_priority,
                    reverse=True,
                )

                print(
                    f"[SCREENING] {len(candidates)} "
                    "documents eligible for AI"
                )

                partial = len(candidates) > MAX_AI_PER_SOURCE

                for document in candidates[:MAX_AI_PER_SOURCE]:

                    if totals["ai_requests"] >= MAX_AI_REQUESTS:
                        partial = True
                        break

                    if last_ai_request is not None:

                        remaining = AI_REQUEST_DELAY - (
                            time.monotonic() - last_ai_request
                        )

                        if remaining > 0:

                            print("[WAIT] Protecting free API quota")

                            time.sleep(remaining)

                    last_ai_request = time.monotonic()

                    totals["ai_requests"] += 1

                    try:

                        items = extractor.extract(document)

                    except RuntimeError as error:

                        if "Groq rate limit" in str(error):

                            totals["rate_limited"] += 1

                            stop_run = True
                            partial = True

                            print("[LIMIT] Automation paused")

                            break

                        raise

                    for item in items:

                        record = validate_opportunity(
                            item, document
                        )

                        if not record:
                            continue

                        stats["found"] += 1
                        totals["found"] += 1

                        record = verify_opportunity(
                            record, document, item
                        )

                        fingerprint = record["fingerprint"]
                        status = record["status"]

                        previous = seen.get(fingerprint)

                        if previous and (
                            previous == "published"
                            or status != "published"
                        ):

                            stats["duplicates"] += 1
                            totals["duplicates"] += 1

                            continue

                        if status == "published":
                            totals["verified"] += 1
                        else:
                            totals["pending"] += 1

                        result = save_opportunity(record)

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

                print(f"[ERROR] {type(error).__name__}")

                finish_log(
                    log_id,
                    "failed",
                    error_message=type(error).__name__,
                    **stats,
                )

            finally:

                update_source_checked(source_id)

    finally:

        crawler.close()

    print("\n" + "=" * 50)
    print("AUTOMATION SUMMARY")

    for key, value in totals.items():

        print(
            f"{key.replace('_', ' ').title()}: {value}"
        )

    print("=" * 50)


if __name__ == "__main__":
    run_automation()
