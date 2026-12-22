
import re

from datetime import date, datetime, timezone
from urllib.parse import urlparse


OPEN_PATTERN = re.compile(
    r"\b(applications are open|"
    r"admissions are open|"
    r"applications are invited|"
    r"admissions open|"
    r"now accepting applications|"
    r"apply now)\b",
    re.IGNORECASE,
)


CLOSED_PATTERN = re.compile(
    r"\b(applications closed|"
    r"applications are closed|"
    r"admissions closed|"
    r"admissions are closed|"
    r"deadline has passed|"
    r"no longer accepting)\b",
    re.IGNORECASE,
)


def normalize_text(value):

    return " ".join(
        (value or "").split()
    ).casefold()


def verify_opportunity(record, document, item):

    result = record.copy()

    result["status"] = "pending"
    result["verified_at"] = None

    evidence = normalize_text(
        item.get("evidence")
    )

    content = normalize_text(
        document.get("content")
    )

    title = normalize_text(
        record.get("title")
    )

    if not evidence or evidence not in content:
        return result

    if not title or title not in evidence:
        return result

    if CLOSED_PATTERN.search(content):
        return result

    raw_deadline = record.get("deadline")

    if not raw_deadline:
        return result

    try:
        deadline = date.fromisoformat(
            raw_deadline
        )
    except (ValueError, TypeError):
        return result

    today = datetime.now(timezone.utc).date()

    if deadline < today:
        return result

    supported_dates = {
        deadline.isoformat(),
        deadline.strftime("%d %B %Y"),
        deadline.strftime("%d %b %Y"),
        deadline.strftime("%B %d, %Y"),
        deadline.strftime("%b %d, %Y"),
        f"{deadline.day} "
        f"{deadline.strftime('%B %Y')}",
        f"{deadline.strftime('%B')} "
        f"{deadline.day}, {deadline.year}",
    }

    if not any(
        normalize_text(value) in evidence
        for value in supported_dates
    ):
        return result

    if not OPEN_PATTERN.search(evidence):
        return result

    official_url = record.get("official_url")

    if official_url != document.get("url"):
        return result

    try:
        parsed = urlparse(official_url)

        if parsed.scheme != "https":
            return result

        if not parsed.hostname:
            return result

    except (ValueError, TypeError):
        return result

    # Unverified application links are not published.
    result["application_url"] = None

    # Avoid publishing unsupported AI-generated details.
    for field in (
        "institution",
        "country",
        "education_level",
        "funding_type",
        "description",
        "eligibility",
        "benefits",
    ):

        value = normalize_text(
            result.get(field)
        )

        if value and value not in evidence:
            result[field] = None

    result["status"] = "published"

    result["verified_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    print(
        f"[VERIFIED CANDIDATE] "
        f"{result['title']}"
    )

    return result
