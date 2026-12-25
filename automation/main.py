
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


ADMISSION_PATTERN = re.compile(
    r"admissions?\s+(?:are\s+)?open"
    r"|admissions?[\s_-]+notice"
    r"|applications?\s+(?:are\s+)?invited"
    r"|call\s+for\s+applications?"
    r"|apply\s+(?:now|online)"
    r"|scholarship\s+applications?"
    r"|admissions?[\s_-]+open"
    r"|date\s+extended"
    r"|deadline\s+extended",
    re.IGNORECASE,
)

OPPORTUNITY_PATTERN = re.compile(
    r"\badmissions?\b"
    r"|\bscholarships?\b"
    r"|\bfellowships?\b"
    r"|\bstudentships?\b",
    re.IGNORECASE,
)

IRRELEVANT_TITLE_PATTERN = re.compile(
    r"merit[\s_-]+lists?"
    r"|selected[\s_-]+candidates"
    r"|test[\s_-]+results?"
    r"|research[\s_-]+topics?"
    r"|organizational[\s_-]+chart"
    r"|history[\s_-]+book"
    r"|date[\s_-]+sheet",
    re.IGNORECASE,
)


def document_signals(document):

    content = document.get("content") or ""

    title = document.get("title") or ""
    url = document.get("url") or ""

    identity = title + " " + url

    text = (
        identity + "\n" + content[:30000]
    )

    year = date.today().year

    year_pattern = (
        r"\b("
        + "|".join(
            str(y) for y in range(year, year + 3)
        )
        + r")\b"
    )

    return {
        "has_content": bool(content.strip()),
        "current_year": bool(
            re.search(year_pattern, text)
        ),
        "open_signal": bool(
            OPEN_PATTERN.search(text)
        ),
        "deadline_signal": bool(
            DEADLINE_PATTERN.search(text)
        ),
        "announcement_signal": bool(
            ADMISSION_PATTERN.search(text)
        ),
        "opportunity_signal": bool(
            OPPORTUNITY_PATTERN.search(text)
        ),
        "irrelevant_title": bool(
            IRRELEVANT_TITLE_PATTERN.search(identity)
        ),
    }


def relevant_document(document):

    signals = document_signals(document)

    url = document.get("url") or ""

    if not signals["has_content"]:

        print(f"[SCREEN REJECT] Empty content | {url}")

        return False

    if signals["irrelevant_title"]:

        print(f"[SCREEN REJECT] Irrelevant title | {url}")

        return False

    eligible = (
        signals["opportunity_signal"]
        and (
            (
                signals["current_year"]
                and (
                    signals["open_signal"]
                    or signals["announcement_signal"]
                    or signals["deadline_signal"]
                )
            )
            or (
                signals["announcement_signal"]
                and signals["deadline_signal"]
            )
        )
    )

    if eligible:

        print(f"[SCREEN ACCEPT] {url}")

    else:

        missing = [
            key
            for key in (
                "current_year",
                "open_signal",
                "deadline_signal",
                "announcement_signal",
                "opportunity_signal",
            )
            if not signals[key]
        ]

        print(
            f"[SCREEN REJECT] "
            f"{', '.join(missing)} | {url}"
        )

    return eligible


def document_priority(document):

    signals = document_signals(document)

    title = document.get("title") or ""
    url = document.get("url") or ""

    identity = (title + " " + url).lower()

    score = 0

    if document.get("_is_root"):
        score += 100

    if signals["announcement_signal"]:
        score += 40

    if signals["open_signal"]:
        score += 30

    if signals["deadline_signal"]:
        score += 30

    if signals["current_year"]:
        score += 20

    keywords = (
        "notice",
        "announcement",
        "scholarship",
        "admission",
        "deadline",
        "apply",
        "advertisement",
        "spring",
        "fall",
        "date extended",
    )

    for word in keywords:

        if word in identity:
            score += 10

    if document.get("content_type") == "pdf":
        score += 5

    if signals["irrelevant_title"]:
        score -= 200

    return score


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

    if os.getenv("SOURCE_IDS"):

        ids = {
            int(value.strip())
            for value in os.getenv("SOURCE_IDS").split(",")
            if value.strip()
        }

        sources = [
            source for source in sources
            if source["id"] in ids
        ]

        print(f"[TARGETED SOURCES] {sorted(ids)}")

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

                registered_url = (
                    source.get("url")
                    or source.get("source_url")
                    or source.get("website_url")
                    or ""
                )

                for document in documents:

                    document["_is_root"] = bool(
                        registered_url
                        and (
                            document.get("url") or ""
                        ).rstrip("/")
                        == registered_url.rstrip("/")
                    )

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

                for document in candidates:

                    print(
                        f"[PRIORITY] "
                        f"{document_priority(document)} | "
                        f"{document.get('url')}"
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

                            print(
                                "[WAIT] Protecting free API quota"
                            )

                            time.sleep(remaining)

                    print(
                        f"[AI PROCESSING] "
                        f"{document.get('url')}"
                    )

                    print(
                        f"[AI DOCUMENT TITLE] "
                        f"{document.get('title')}"
                    )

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

                            print(
                                "[VALIDATION REJECT] "
                                "Candidate failed validation"
                            )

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

                        print(
                            f"[VERIFICATION] Status: {status}"
                        )

                        result = save_opportunity(record)

                        seen[fingerprint] = status

                        print(f"[DATABASE RESULT] {result}")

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

                if log_id is not None:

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
