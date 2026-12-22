
import re

from datetime import date, datetime, timezone
from urllib.parse import urlparse


OPEN_PATTERN = re.compile(
    r"\b(applications are open|"
    r"admissions are open|"
    r"applications are invited|"
    r"admissions open|"
    r"now accepting applications|"
    r"applications invited)\b",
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

DEADLINE_PATTERN = re.compile(
    r"\b(deadline|last date|closing date|"
    r"apply by|applications close|"
    r"submit by|submission date|"
    r"last day to apply)\b",
    re.IGNORECASE,
)


def normalize_text(value):

    if not isinstance(value, str):
        return ""

    return " ".join(value.split()).casefold()


def verify_opportunity(record, document, item):

    result = record.copy()

    result["status"] = "pending"
    result["verified_at"] = None
    result["published_at"] = None
    result["verification_evidence"] = None

    raw_evidence = item.get("evidence")

    evidence = normalize_text(raw_evidence)
    content = normalize_text(document.get("content"))
    title = normalize_text(record.get("title"))

    def pending(reason):
        print(f"[PENDING] {reason}")
        return result

    if not evidence or evidence not in content:
        return pending("Evidence not confirmed")

    result["verification_evidence"] = raw_evidence

    if not title or title not in evidence:
        return pending("Title not confirmed")

    if CLOSED_PATTERN.search(content):
        return pending("Possible closed announcement")

    try:
        deadline = date.fromisoformat(
            record.get("deadline", "")
        )
    except (ValueError, TypeError):
        return pending("Invalid deadline")

    if deadline < date.today():
        return pending("Deadline passed")

    supported_dates = {
        deadline.isoformat(),
        deadline.strftime("%d %B %Y"),
        deadline.strftime("%d %b %Y"),
        deadline.strftime("%B %d, %Y"),
        f"{deadline.day} {deadline.strftime('%B %Y')}",
        f"{deadline.day} {deadline.strftime('%b %Y')}",
        f"{deadline.strftime('%B')} {deadline.day}, {deadline.year}",
    }

    deadline_confirmed = False

    for value in supported_dates:

        pattern = (
            r"(?<!\d)"
            + re.escape(normalize_text(value))
            + r"(?!\d)"
        )

        for match in re.finditer(pattern, evidence):

            nearby = evidence[
                max(0, match.start() - 100):
                min(len(evidence), match.end() + 50)
            ]

            if DEADLINE_PATTERN.search(nearby):
                deadline_confirmed = True
                break

        if deadline_confirmed:
            break

    if not deadline_confirmed:
        return pending("Deadline evidence insufficient")

    if not OPEN_PATTERN.search(evidence):
        return pending("Open applications not confirmed")

    official_url = record.get("official_url")

    if official_url != document.get("url"):
        return pending("Source URL mismatch")

    try:
        parsed = urlparse(official_url)

        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return pending("Invalid source URL")

    except (ValueError, TypeError):
        return pending("Invalid source URL")

    # Do not publish unverified application links.
    result["application_url"] = None

    # Remove details not supported by the evidence.
    for field in (
        "institution",
        "country",
        "education_level",
        "funding_type",
        "description",
        "eligibility",
        "benefits",
    ):

        value = normalize_text(result.get(field))

        if value and value not in evidence:
            result[field] = None

    result["status"] = "published"

    result["verified_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    print(f"[VERIFIED CANDIDATE] {result['title']}")

    return result
